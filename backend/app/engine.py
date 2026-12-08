"""Analytics engine: plain code, no AI.

* team-season stats, style tags and table tiers
* season-phase splits
* time-weighted Poisson goals model
* pattern finder (style vs tier, season phase)
* market probabilities and insight cards
"""
from __future__ import annotations

import math
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from .form import REST_LABEL, SeasonState, rest_bucket, rest_info
from .pipeline import CURRENT_SEASON, season_label
from .teams import team_meta

PHASES = [
    ("early", "Early season (Aug-Oct)", {8, 9, 10}),
    ("winter", "Winter congestion (Nov-Jan)", {11, 12, 1}),
    ("spring", "Spring (Feb-Mar)", {2, 3}),
    ("runin", "Run-in (Apr-May)", {4, 5, 6, 7}),
]
TIERS = {"top": "Top 6", "mid": "Mid table", "bottom": "Bottom 6"}
# style names that mean "no shot data to profile this side"
NO_STYLE = {"Unknown (promoted)", "No style data"}

STYLE_INFO = {
    "Dominant attacking": "Takes lots of shots and allows few. Controls games and camps in the opposition half.",
    "High press": "Plays on the front foot with a high foul and card count, winning the ball back early.",
    "Counter-attacking": "Takes fewer shots than average but turns chances into goals efficiently, usually on the break.",
    "Low block": "Sits deep, concedes territory and shots, and creates little. Relies on keeping games tight.",
    "Open, end-to-end": "Creates and concedes plenty. Matches tend to be stretched with chances at both ends.",
    "Balanced": "No extreme in volume or style. Adapts to the opponent.",
    "Unknown (promoted)": "No Premier League data yet. Profile is based on early-season goals only.",
}


def _build_pred() -> dict:
    p = {
        "1x2": {"home": lambda i, j: i > j, "draw": lambda i, j: i == j, "away": lambda i, j: i < j},
        "double_chance": {"home_draw": lambda i, j: i >= j, "draw_away": lambda i, j: i <= j,
                          "home_away": lambda i, j: i != j},
        "btts": {"yes": lambda i, j: i > 0 and j > 0, "no": lambda i, j: i == 0 or j == 0},
    }
    for line in (0.5, 1.5, 2.5, 3.5, 4.5):
        p[f"total_{line}"] = {"over": lambda i, j, l=line: i + j > l, "under": lambda i, j, l=line: i + j < l}
    for line in (0.5, 1.5, 2.5):
        p[f"home_goals_{line}"] = {"over": lambda i, j, l=line: i > l, "under": lambda i, j, l=line: i < l}
        p[f"away_goals_{line}"] = {"over": lambda i, j, l=line: j > l, "under": lambda i, j, l=line: j < l}
    p["clean_sheet"] = {"home": lambda i, j: j == 0, "away": lambda i, j: i == 0}
    p["win_to_nil"] = {"home": lambda i, j: i > 0 and j == 0, "away": lambda i, j: j > 0 and i == 0}
    return p


# every market is a predicate on the final score (home goals i, away goals j)
PRED = _build_pred()


def phase_of(d: str) -> str:
    m = int(d[5:7])
    for key, _, months in PHASES:
        if m in months:
            return key
    return "early"


def _z(v: float, mean: float, sd: float) -> float:
    return 0.0 if sd == 0 else (v - mean) / sd


def poisson_pmf(k: int, lam: float) -> float:
    return math.exp(-lam) * lam**k / math.factorial(k)


@dataclass
class TeamSeason:
    team: str
    season: int
    played: int = 0
    w: int = 0
    d: int = 0
    l: int = 0
    gf: int = 0
    ga: int = 0
    stat_games: int = 0
    shots_for: int = 0
    shots_against: int = 0
    sot_for: int = 0
    sot_against: int = 0
    fouls: int = 0
    cards: int = 0
    corners: int = 0
    position: int = 0
    tier: str = "mid"
    style: str = "Balanced"
    traits: list = field(default_factory=list)
    z: dict = field(default_factory=dict)

    @property
    def pts(self) -> int:
        return 3 * self.w + self.d

    def per_game(self) -> dict:
        g, sg = max(self.played, 1), max(self.stat_games, 1)
        out = {
            "goals_for": round(self.gf / g, 2),
            "goals_against": round(self.ga / g, 2),
            "points": round(self.pts / g, 2),
        }
        if self.stat_games:
            out.update({
                "shots_for": round(self.shots_for / sg, 1),
                "shots_against": round(self.shots_against / sg, 1),
                "shots_on_target_for": round(self.sot_for / sg, 1),
                "shots_on_target_against": round(self.sot_against / sg, 1),
                "conversion_pct": round(100 * self.gf / max(self.sot_for, 1), 1),
                "fouls": round(self.fouls / sg, 1),
                "cards": round(self.cards / sg, 2),
                "corners": round(self.corners / sg, 1),
            })
        return out


class Engine:
    tiers = TIERS          # tier labels (the Champions League engine has its own)
    TOP_POS, BOTTOM_POS = 6, 15  # table places that count as top / bottom tier

    def __init__(self, matches: list[dict], fixtures: list[dict], today: date | None = None):
        self.today = today or date.today()
        self.matches = matches
        self.fixtures = fixtures
        self.ts: dict[tuple[str, int], TeamSeason] = {}
        self._build_team_seasons()
        self._tag_styles()
        self._fit_model()
        self.league_avg = self._league_averages()
        self.state = SeasonState.from_matches(matches, CURRENT_SEASON)
        self.effects: dict | None = None   # set from the rules backtest (rest and momentum effects)
        self.extra: dict[str, list[dict]] = {}  # cup / European games per team, when known

    # ------------------------------------------------------------------ seasons
    def _build_team_seasons(self) -> None:
        for m in self.matches:
            for side in ("home", "away"):
                key = (m[side], m["season"])
                t = self.ts.setdefault(key, TeamSeason(m[side], m["season"]))
                gf, ga = (m["hg"], m["ag"]) if side == "home" else (m["ag"], m["hg"])
                t.played += 1
                t.gf += gf
                t.ga += ga
                t.w += gf > ga
                t.d += gf == ga
                t.l += gf < ga
                if m.get("has_stats") and m.get("hs") is not None:
                    h = side == "home"
                    t.stat_games += 1
                    t.shots_for += m["hs"] if h else m["as"]
                    t.shots_against += m["as"] if h else m["hs"]
                    t.sot_for += m["hst"] if h else m["ast"]
                    t.sot_against += m["ast"] if h else m["hst"]
                    t.fouls += m["hf"] if h else m["af"]
                    t.cards += (m["hy"] + 2 * m["hr"]) if h else (m["ay"] + 2 * m["ar"])
                    t.corners += m["hc"] if h else m["ac"]
        for season in self.seasons():
            table = self.table(season)
            for pos, t in enumerate(table, 1):
                t.position = pos
                t.tier = "top" if pos <= self.TOP_POS else ("bottom" if pos >= self.BOTTOM_POS else "mid")

    def seasons(self) -> list[int]:
        return sorted({s for _, s in self.ts})

    def table(self, season: int) -> list[TeamSeason]:
        rows = [t for (_, s), t in self.ts.items() if s == season]
        return sorted(rows, key=lambda t: (-t.pts, -(t.gf - t.ga), -t.gf, t.team))

    def teams_in(self, season: int) -> list[str]:
        teams = {t.team for (_, s), t in self.ts.items() if s == season}
        if season == CURRENT_SEASON:
            for f in self.fixtures:
                teams |= {f["home"], f["away"]}
        return sorted(teams)

    # ------------------------------------------------------------------ styles
    def _tag_styles(self) -> None:
        metrics = {
            "shots_for": lambda t: t.shots_for / t.stat_games,
            "shots_against": lambda t: t.shots_against / t.stat_games,
            "conversion": lambda t: t.gf / max(t.sot_for, 1),
            "accuracy": lambda t: t.sot_for / max(t.shots_for, 1),
            "aggression": lambda t: (t.fouls + 3 * t.cards) / t.stat_games,
            "corners": lambda t: t.corners / t.stat_games,
            "goals_against": lambda t: t.ga / t.played,
        }
        for season in self.seasons():
            rows = [t for (_, s), t in self.ts.items() if s == season and t.stat_games >= 10]
            if not rows:
                continue
            for name, fn in metrics.items():
                vals = [fn(t) for t in rows]
                mu, sd = statistics.mean(vals), statistics.pstdev(vals)
                for t in rows:
                    t.z[name] = round(_z(fn(t), mu, sd), 2)
            for t in rows:
                t.style, t.traits = self._classify(t.z)

    @staticmethod
    def _classify(z: dict) -> tuple[str, list[str]]:
        sf, sa, conv, agg = z["shots_for"], z["shots_against"], z["conversion"], z["aggression"]
        if sf > 0.7 and sa < -0.3:
            style = "Dominant attacking"
        elif agg > 0.8 and sf > -0.2:
            style = "High press"
        elif sf < -0.6 and sa > 0.4:
            style = "Low block"
        elif sf < 0.1 and conv > 0.4:
            style = "Counter-attacking"
        elif sf > 0.2 and sa > 0.2:
            style = "Open, end-to-end"
        else:
            style = "Balanced"
        traits = []
        if z["corners"] > 0.8:
            traits.append("Set-piece volume")
        if conv > 0.8:
            traits.append("Clinical finishing")
        if conv < -0.8:
            traits.append("Wasteful in front of goal")
        if agg > 0.8:
            traits.append("Physical, card-prone")
        if z["goals_against"] > 0.8:
            traits.append("Leaky defence")
        if z["goals_against"] < -0.8:
            traits.append("Tight defence")
        return style, traits

    def profile_season(self, team: str) -> int | None:
        """Most recent season with full stats for this team (used for current style)."""
        seasons = [s for (t, s), ts in self.ts.items() if t == team and ts.stat_games >= 10]
        return max(seasons) if seasons else None

    def current_style(self, team: str) -> tuple[str, list[str], int | None]:
        s = self.profile_season(team)
        if s is None:
            return "Unknown (promoted)", [], None
        t = self.ts[(team, s)]
        return t.style, t.traits, s

    def current_tier(self, team: str) -> str:
        prev = self.ts.get((team, CURRENT_SEASON - 1))
        if prev is None:
            return "bottom"  # promoted
        return prev.tier

    # ------------------------------------------------------------------ model
    def _fit_model(self, half_life_days: float = 180.0, iters: int = 40) -> None:
        today = self.today
        rows = []
        for m in self.matches:
            age = (today - date.fromisoformat(m["date"])).days
            if age < 0:
                continue
            rows.append((m["home"], m["away"], m["hg"], m["ag"], 0.5 ** (age / half_life_days)))
        teams = {r[0] for r in rows} | {r[1] for r in rows}
        for f in self.fixtures:
            teams |= {f["home"], f["away"]}
        sw = sum(r[4] for r in rows)
        mu_h = sum(r[2] * r[4] for r in rows) / sw
        mu_a = sum(r[3] * r[4] for r in rows) / sw
        att = {t: 1.0 for t in teams}
        dfn = {t: 1.0 for t in teams}
        # promoted / unseen teams are pulled towards a weak prior
        seen = defaultdict(float)
        for h, a, _, _, w in rows:
            seen[h] += w
            seen[a] += w
        k = 4.0
        prior_att = {t: (1.0 if seen[t] > 8 else 0.78) for t in teams}
        prior_def = {t: (1.0 if seen[t] > 8 else 1.25) for t in teams}
        kk = {t: (k if seen[t] > 8 else 2 * k) for t in teams}
        for _ in range(iters):
            num, den = defaultdict(float), defaultdict(float)
            for h, a, hg, ag, w in rows:
                num[h] += w * hg
                den[h] += w * mu_h * dfn[a]
                num[a] += w * ag
                den[a] += w * mu_a * dfn[h]
            att = {t: (num[t] + kk[t] * prior_att[t]) / (den[t] + kk[t]) for t in teams}
            num, den = defaultdict(float), defaultdict(float)
            for h, a, hg, ag, w in rows:
                num[a] += w * hg
                den[a] += w * mu_h * att[h]
                num[h] += w * ag
                den[h] += w * mu_a * att[a]
            dfn = {t: (num[t] + kk[t] * prior_def[t]) / (den[t] + kk[t]) for t in teams}
            ma = statistics.mean(att.values())
            att = {t: v / ma for t, v in att.items()}
        self.mu_h, self.mu_a, self.att, self.dfn = mu_h, mu_a, att, dfn

    def _season_goal_rate(self, season: int) -> float:
        if not hasattr(self, "_sgr"):
            self._sgr = {}
        if season not in self._sgr:
            rows = [t for (_, s), t in self.ts.items() if s == season]
            self._sgr[season] = sum(t.gf for t in rows) / max(sum(t.played for t in rows), 1)
        return self._sgr[season]

    def _league_averages(self) -> dict:
        hist = [m for m in self.matches if m.get("has_stats")]
        n = len(hist)
        return {
            "home_win": sum(m["hg"] > m["ag"] for m in hist) / n,
            "draw": sum(m["hg"] == m["ag"] for m in hist) / n,
            "away_win": sum(m["hg"] < m["ag"] for m in hist) / n,
            "btts": sum(m["hg"] > 0 and m["ag"] > 0 for m in hist) / n,
            "over25": sum(m["hg"] + m["ag"] > 2 for m in hist) / n,
            "goals": sum(m["hg"] + m["ag"] for m in hist) / n,
            "home_goals": sum(m["hg"] for m in hist) / n,
            "away_goals": sum(m["ag"] for m in hist) / n,
        }

    # ------------------------------------------------------------------ patterns
    def _bucket_stats(self, ms: list[dict]) -> dict:
        n = len(ms)
        if not n:
            return {"n": 0}
        return {
            "n": n,
            "home_win": round(sum(m["hg"] > m["ag"] for m in ms) / n, 3),
            "draw": round(sum(m["hg"] == m["ag"] for m in ms) / n, 3),
            "away_win": round(sum(m["hg"] < m["ag"] for m in ms) / n, 3),
            "btts": round(sum(m["hg"] > 0 and m["ag"] > 0 for m in ms) / n, 3),
            "over25": round(sum(m["hg"] + m["ag"] > 2 for m in ms) / n, 3),
            "avg_goals": round(sum(m["hg"] + m["ag"] for m in ms) / n, 2),
            "home_goals": round(sum(m["hg"] for m in ms) / n, 2),
            "away_goals": round(sum(m["ag"] for m in ms) / n, 2),
        }

    def _tagged(self) -> list[tuple]:
        """Every past match with both sides' style and tier: the same for every fixture, so built once."""
        if getattr(self, "_tagged_cache", None) is None:
            def style_tier(m):
                h = self.ts[(m["home"], m["season"])]
                a = self.ts[(m["away"], m["season"])]
                return h.style, h.tier, a.style, a.tier
            self._tagged_cache = [(m, *style_tier(m)) for m in self.matches if m.get("has_stats")]
        return self._tagged_cache

    def matchup_patterns(self, home: str, away: str, d: str) -> dict:
        hs, _, _ = self.current_style(home)
        as_, _, _ = self.current_style(away)
        ht, at = self.current_tier(home), self.current_tier(away)
        tagged = self._tagged()
        b_home = [m for m, s1, _, _, t2 in tagged if s1 == hs and t2 == at]
        b_away = [m for m, _, t1, s2, _ in tagged if s2 == as_ and t1 == ht]
        b_both = [m for m, s1, _, s2, _ in tagged if s1 == hs and s2 == as_]

        out = {
            "home_style": hs, "away_style": as_,
            "home_tier": self.tiers[ht], "away_tier": self.tiers[at],
            "league": {k: round(v, 3) for k, v in self.league_avg.items()},
            "patterns": [],
        }
        if hs not in NO_STYLE:
            out["patterns"].append({
                "id": "home_style_vs_away_tier",
                "title": f"{hs} sides at home vs {self.tiers[at].lower()} opposition",
                **self._bucket_stats(b_home),
            })
        if as_ not in NO_STYLE:
            out["patterns"].append({
                "id": "away_style_vs_home_tier",
                "title": f"{as_} sides away at {self.tiers[ht].lower()} opposition",
                **self._bucket_stats(b_away),
            })
            if hs not in NO_STYLE:
                out["patterns"].append({
                    "id": "style_vs_style",
                    "title": f"{hs} (home) vs {as_} (away)",
                    **self._bucket_stats(b_both),
                })

        # expected-goal nudges: how much these buckets beat (or fell short of) what
        # each side's season-long strength predicted, shrunk by sample size, so the
        # pattern is not double counting team quality
        def nudge(bucket, side):
            if not bucket:
                return 1.0
            actual = expected = 0.0
            for m in bucket:
                h, a = self.ts[(m["home"], m["season"])], self.ts[(m["away"], m["season"])]
                lg = self._season_goal_rate(m["season"])
                if side == "home":
                    actual += m["hg"]
                    expected += self.league_avg["home_goals"] * (h.gf / h.played / lg) * (a.ga / a.played / lg)
                else:
                    actual += m["ag"]
                    expected += self.league_avg["away_goals"] * (a.gf / a.played / lg) * (h.ga / h.played / lg)
            ratio = actual / expected if expected else 1.0
            w = len(bucket) / (len(bucket) + 80)
            return max(0.88, min(1.12, 1 + w * (ratio - 1)))

        out["adj_home"] = round(nudge(b_home, "home"), 3)
        out["adj_away"] = round(nudge(b_away, "away"), 3)
        out["patterns_note"] = ("A nudge above 1 means sides like this scored more than their season form "
                                "predicted in this matchup type; below 1, fewer.")

        # season phase
        ph = phase_of(d)
        out["phase"] = {"key": ph, "label": next(l for k, l, _ in PHASES if k == ph)}
        out["phase_home"] = self.phase_split(home, ph)
        out["phase_away"] = self.phase_split(away, ph)
        return out

    def phase_split(self, team: str, phase: str, seasons_back: int = 3) -> dict:
        min_s = CURRENT_SEASON - seasons_back
        ms = [m for m in self.matches if m["season"] >= min_s and team in (m["home"], m["away"])]
        if not ms:
            return {"n": 0, "att": 1.0, "def": 1.0}

        def gfga(lst):
            gf = sum(m["hg"] if m["home"] == team else m["ag"] for m in lst)
            ga = sum(m["ag"] if m["home"] == team else m["hg"] for m in lst)
            pts = sum(3 if (m["hg"] > m["ag"]) == (m["home"] == team) and m["hg"] != m["ag"] else (1 if m["hg"] == m["ag"] else 0) for m in lst)
            return gf / len(lst), ga / len(lst), pts / len(lst)

        in_phase = [m for m in ms if phase_of(m["date"]) == phase]
        gf_all, ga_all, pts_all = gfga(ms)
        if not in_phase:
            return {"n": 0, "att": 1.0, "def": 1.0}
        gf, ga, pts = gfga(in_phase)
        n = len(in_phase)
        w = n / (n + 30)
        att = max(0.9, min(1.1, 1 + w * ((gf / gf_all if gf_all else 1) - 1)))
        dfn = max(0.9, min(1.1, 1 + w * ((ga / ga_all if ga_all else 1) - 1)))
        return {
            "n": n, "goals_for": round(gf, 2), "goals_against": round(ga, 2), "points": round(pts, 2),
            "season_goals_for": round(gf_all, 2), "season_goals_against": round(ga_all, 2), "season_points": round(pts_all, 2),
            "att": round(att, 3), "def": round(dfn, 3),
        }

    # ------------------------------------------------------------------ probabilities
    def expected_goals(self, home: str, away: str, d: str) -> tuple[float, float, dict]:
        lam_h = self.mu_h * self.att.get(home, 0.8) * self.dfn.get(away, 1.2)
        lam_a = self.mu_a * self.att.get(away, 0.8) * self.dfn.get(home, 1.2)
        pat = self.matchup_patterns(home, away, d)
        ph, pa = pat["phase_home"], pat["phase_away"]
        lam_h *= pat["adj_home"] * ph["att"] * pa["def"]
        lam_a *= pat["adj_away"] * pa["att"] * ph["def"]
        fa = self.form_adjust(home, away, d, lam_h, lam_a)
        pat["form"] = fa
        lam_h *= fa["home"]["mult"]
        lam_a *= fa["away"]["mult"]
        return lam_h, lam_a, pat

    def form_adjust(self, home: str, away: str, d: str, lam_h: float, lam_a: float) -> dict:
        """Rest days and momentum (form weighed by opposition), with sizes taken from the backtest.

        Both effects turned out small in past seasons, so the nudges are small too.
        """
        eff = self.effects or {}
        out = {}
        sides = {"home": (home, away, lam_h), "away": (away, home, lam_a)}
        info = {}
        for side, (t, opp, _) in sides.items():
            info[side] = {
                "rest": rest_info(self.state, t, d, self.extra.get(t)),
                "form": self.state.form_vs_par(t, 6)["total"] if self.state.played(t) else None,
            }
        for side, (t, opp, lam) in sides.items():
            o = "away" if side == "home" else "home"
            mult, notes = 1.0, []
            # momentum: own scoring run and the opponent's defensive run
            mom = eff.get("momentum")
            f, fo = info[side]["form"], info[o]["form"]
            if mom and f and f["n"] >= 3:
                delta = mom["att"] * f["gf_diff"] / f["n"]
                if fo and fo["n"] >= 3:
                    delta += mom["def"] * fo["ga_diff"] / fo["n"]
                m = max(0.94, min(1.06, 1 + delta / max(lam, 0.2)))
                mult *= m
                if abs(m - 1) >= 0.01:
                    notes.append(f"momentum {round(100 * (m - 1)):+d}%")
            # rest: own rest changes own scoring; opponent's rest changes what we concede to them
            rest = eff.get("rest", {})
            b, bo = rest_bucket(info[side]["rest"]["days"]), rest_bucket(info[o]["rest"]["days"])
            r = 1.0
            if b and b in rest:
                w = rest[b]["n"] / (rest[b]["n"] + 2000)
                r *= 1 + w * (rest[b]["att"] - 1)
            if bo and bo in rest:
                w = rest[bo]["n"] / (rest[bo]["n"] + 2000)
                r *= 1 + w * (rest[bo]["def"] - 1)
            r = max(0.97, min(1.03, r))
            mult *= r
            if abs(r - 1) >= 0.01:
                notes.append(f"rest {round(100 * (r - 1)):+d}%")
            out[side] = {"team": t, **info[side], "mult": round(mult, 3), "notes": notes,
                         "rest_bucket": REST_LABEL.get(b) if b else None}
        return out

    @staticmethod
    def grid(lam_h: float, lam_a: float, n: int = 11) -> list[list[float]]:
        g = [[poisson_pmf(i, lam_h) * poisson_pmf(j, lam_a) for j in range(n)] for i in range(n)]
        # small Dixon-Coles style boost to low draws, which plain Poisson underrates
        rho = -0.06
        g[0][0] *= 1 - lam_h * lam_a * rho
        g[0][1] *= 1 + lam_h * rho
        g[1][0] *= 1 + lam_a * rho
        g[1][1] *= 1 - rho
        tot = sum(map(sum, g))
        return [[p / tot for p in r] for r in g]

    @staticmethod
    def joint(grid: list[list[float]], preds: list) -> float:
        """Probability that every predicate holds in the same match (exact correlation)."""
        n = len(grid)
        return sum(grid[i][j] for i in range(n) for j in range(n) if all(f(i, j) for f in preds))

    @classmethod
    def markets(cls, lam_h: float, lam_a: float) -> dict:
        g = cls.grid(lam_h, lam_a)
        out = {mk: {sel: cls.joint(g, [f]) for sel, f in sels.items()} for mk, sels in PRED.items()}
        scores = sorted(((g[i][j], f"{i}-{j}") for i in range(6) for j in range(6)), reverse=True)[:6]
        out["correct_score"] = {sc: pr for pr, sc in scores}
        return {k: {kk: round(vv, 4) for kk, vv in v.items()} for k, v in out.items()}

    # ------------------------------------------------------------------ team views
    def recent(self, team: str, n: int = 15) -> list[dict]:
        ms = [m for m in self.matches if team in (m["home"], m["away"])][-n:]
        out = []
        for m in ms:
            home = m["home"] == team
            gf, ga = (m["hg"], m["ag"]) if home else (m["ag"], m["hg"])
            row = {
                "date": m["date"], "season": season_label(m["season"]),
                "opponent": m["away"] if home else m["home"], "venue": "H" if home else "A",
                "gf": gf, "ga": ga, "total": gf + ga,
                "result": "W" if gf > ga else ("D" if gf == ga else "L"),
            }
            if m.get("has_stats"):
                row.update({
                    "shots": m["hs"] if home else m["as"],
                    "sot": m["hst"] if home else m["ast"],
                    "corners": m["hc"] if home else m["ac"],
                    "cards": (m["hy"] + m["hr"]) if home else (m["ay"] + m["ar"]),
                    "match_corners": m["hc"] + m["ac"],
                    "match_cards": m["hy"] + m["ay"] + m["hr"] + m["ar"],
                })
            out.append(row)
        return out

    def h2h(self, a: str, b: str, n: int = 8) -> list[dict]:
        ms = [m for m in self.matches if {m["home"], m["away"]} == {a, b}][-n:]
        return [{"date": m["date"], "home": m["home"], "away": m["away"], "hg": m["hg"], "ag": m["ag"]} for m in ms]

    def style_record(self, team: str) -> list[dict]:
        """How this team's latest profiled style has done against each tier, last season."""
        s = self.profile_season(team)
        if s is None:
            return []
        rows = []
        for tier, label in self.tiers.items():
            ms = [m for m in self.matches if m["season"] == s and team in (m["home"], m["away"])
                  and self.ts[(m["away"] if m["home"] == team else m["home"], s)].tier == tier]
            if not ms:
                continue
            w = sum((m["hg"] > m["ag"]) if m["home"] == team else (m["ag"] > m["hg"]) for m in ms)
            d = sum(m["hg"] == m["ag"] for m in ms)
            gf = sum(m["hg"] if m["home"] == team else m["ag"] for m in ms)
            ga = sum(m["ag"] if m["home"] == team else m["hg"] for m in ms)
            rows.append({"tier": label, "played": len(ms), "w": w, "d": d, "l": len(ms) - w - d, "gf": gf, "ga": ga,
                         "season": season_label(s)})
        return rows

    def team_profile(self, team: str) -> dict:
        style, traits, s = self.current_style(team)
        history = []
        for season in self.seasons():
            t = self.ts.get((team, season))
            if not t:
                continue
            history.append({
                "season": season_label(season), "position": t.position, "played": t.played,
                "points": t.pts, "style": t.style if t.stat_games >= 10 else None,
                "traits": t.traits, "per_game": t.per_game(), "z": t.z,
            })
        phases = []
        for key, label, _ in PHASES:
            ps = self.phase_split(team, key)
            if ps["n"]:
                phases.append({"key": key, "label": label, **ps})
        cur = self.ts.get((team, CURRENT_SEASON))
        return {
            **team_meta(team),
            "style": style, "style_description": STYLE_INFO.get(style, ""), "traits": traits,
            "style_season": season_label(s) if s else None,
            "tier": self.tiers[self.current_tier(team)],
            "rating": {"attack": round(self.att.get(team, 0.8), 3), "defence": round(self.dfn.get(team, 1.2), 3)},
            "current": ({"played": cur.played, "w": cur.w, "d": cur.d, "l": cur.l, "gf": cur.gf, "ga": cur.ga, "points": cur.pts}
                        if cur else None),
            "history": history, "phases": phases, "style_record": self.style_record(team),
            "recent": self.recent(team, 10),
        }

    # ------------------------------------------------------------------ insights
    def insights(self, team: str, opponent: str | None = None, venue: str | None = None) -> list[dict]:
        rec = self.recent(team, 10)
        cards: list[tuple[float, str]] = []
        poss = f"{team}'" if team.endswith("s") else f"{team}'s"
        if not rec:
            return []
        n = len(rec)

        def add(score, text):
            cards.append((score, text))

        # streaks counted back from the latest match
        def streak(pred):
            c = 0
            for r in reversed(rec):
                if pred(r):
                    c += 1
                else:
                    break
            return c

        no_cs = streak(lambda r: r["ga"] > 0)
        if no_cs >= 4:
            add(no_cs, f"{team} haven't kept a clean sheet in their last {no_cs} matches")
        scored = streak(lambda r: r["gf"] > 0)
        if scored >= 5:
            add(scored, f"{team} have scored in each of their last {scored} matches")
        blank = streak(lambda r: r["gf"] == 0)
        if blank >= 2:
            add(blank + 2, f"{team} have failed to score in their last {blank} matches")
        unbeaten = streak(lambda r: r["result"] != "L")
        if unbeaten >= 4:
            add(unbeaten, f"{team} are unbeaten in {unbeaten} matches")
        winless = streak(lambda r: r["result"] != "W")
        if winless >= 4:
            add(winless, f"{team} are without a win in {winless} matches")
        wins = streak(lambda r: r["result"] == "W")
        if wins >= 3:
            add(wins + 1, f"{team} have won {wins} in a row")

        btts = sum(r["gf"] > 0 and r["ga"] > 0 for r in rec)
        if btts >= 7 or btts <= 2:
            add(abs(btts - 5) + 1, f"Both teams scored in {btts} of {poss} last {n} matches")
        o25 = sum(r["total"] > 2 for r in rec)
        if o25 >= 7 or o25 <= 2:
            add(abs(o25 - 5) + 1, f"{o25} of {poss} last {n} matches went over 2.5 goals")
        avg = sum(r["total"] for r in rec) / n
        if avg >= 3.2 or avg <= 2.0:
            add(abs(avg - 2.7) * 3, f"{poss} last {n} matches averaged {avg:.1f} goals")

        if venue:
            vr = [r for r in self.recent(team, 30) if r["venue"] == venue][-8:]
            if len(vr) >= 5:
                w = sum(r["result"] == "W" for r in vr)
                where = "home" if venue == "H" else "away"
                if w >= 6 or w <= 1:
                    add(abs(w - 4), f"{team} have won {w} of their last {len(vr)} {where} games")

        stat_rec = [r for r in self.recent(team, 30) if "match_corners" in r][-10:]
        if len(stat_rec) >= 6:
            corners = sum(r["match_corners"] for r in stat_rec) / len(stat_rec)
            if corners >= 11.5 or corners <= 8.5:
                add(abs(corners - 10) * 1.5, f"{poss} matches averaged {corners:.1f} corners over their last {len(stat_rec)} with stats")
            cards_ = sum(r["match_cards"] for r in stat_rec) / len(stat_rec)
            if cards_ >= 5 or cards_ <= 3:
                add(abs(cards_ - 4) * 2, f"{poss} matches averaged {cards_:.1f} cards over their last {len(stat_rec)} with stats")

        if opponent:
            h = self.h2h(team, opponent, 6)
            if len(h) >= 3:
                tw = sum((m["hg"] > m["ag"]) if m["home"] == team else (m["ag"] > m["hg"]) for m in h)
                tl = sum((m["hg"] < m["ag"]) if m["home"] == team else (m["ag"] < m["hg"]) for m in h)
                if tw >= len(h) - 1:
                    add(5, f"{team} have won {tw} of the last {len(h)} meetings with {opponent}")
                elif tw == 0:
                    add(4, f"{team} have failed to beat {opponent} in the last {len(h)} meetings ({tl} defeats)")
                hb = sum(m["hg"] > 0 and m["ag"] > 0 for m in h)
                if hb == len(h) or hb == 0:
                    add(4, f"Both teams {'scored' if hb else 'did not both score'} in all of the last {len(h)} meetings with {opponent}")

            for r in self.style_record(team):
                if r["played"] >= 4 and opponent and r["tier"] == self.tiers[self.current_tier(opponent)]:
                    rate = r["w"] / r["played"]
                    if rate >= 0.6 or rate <= 0.15:
                        add(3 + abs(rate - 0.4) * 5,
                            f"In {r['season']} {team} won {r['w']} of {r['played']} against {r['tier'].lower()} sides ({r['gf']}-{r['ga']} on goals)")

        cards.sort(key=lambda x: -x[0])
        seen, out = set(), []
        for score, text in cards:
            if text not in seen:
                seen.add(text)
                out.append({"team": team, "text": text, "strength": round(score, 1)})
        return out[:5]
