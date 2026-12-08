"""Season-to-date team state: records, table, form weighed by opposition,
similar-opponent records, rest days.

Everything here uses only the current season's games before a given date
("this season's stats only"), so the same code drives both the live checks and
the point-in-time backtest of the betting rules.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date

from . import comp as comp_mod

BANDS = [("top", "top six", 1, 6), ("mid", "mid table", 7, 14), ("bottom", "bottom six", 15, 20)]
# Champions League league phase (36 teams): top 8 straight through, 9-24 play-offs, 25-36 out
UCL_BANDS = [("top", "top eight", 1, 8), ("mid", "play-off places", 9, 24), ("bottom", "bottom twelve", 25, 36)]


def bands() -> list:
    return BANDS if comp_mod.is_pl() else UCL_BANDS


def poisson(k: int, lam: float) -> float:
    return math.exp(-lam) * lam ** k / math.factorial(k)


def exp_points(lf: float, la: float, n: int = 9) -> float:
    pf = [poisson(i, lf) for i in range(n)]
    pa = [poisson(j, la) for j in range(n)]
    win = sum(pf[i] * pa[j] for i in range(n) for j in range(n) if i > j)
    draw = sum(pf[i] * pa[i] for i in range(n))
    return 3 * win + draw


class SeasonState:
    """Running record of one season. Feed matches in date order with add()."""

    def __init__(self, season: int):
        self.season = season
        self.games: dict[str, list[dict]] = defaultdict(list)
        self.hg = self.ag = self.n = 0
        self._table = None

    # ------------------------------------------------------------------ building
    def add(self, m: dict) -> None:
        self.games[m["home"]].append({"date": m["date"], "venue": "H", "opp": m["away"], "gf": m["hg"], "ga": m["ag"]})
        self.games[m["away"]].append({"date": m["date"], "venue": "A", "opp": m["home"], "gf": m["ag"], "ga": m["hg"]})
        self.hg += m["hg"]
        self.ag += m["ag"]
        self.n += 1
        self._table = None

    @classmethod
    def from_matches(cls, matches: list[dict], season: int, before: str | None = None) -> "SeasonState":
        st = cls(season)
        for m in matches:
            if m["season"] == season and (before is None or m["date"] < before):
                st.add(m)
        return st

    # ------------------------------------------------------------------ league
    @property
    def home_avg(self) -> float:
        return (self.hg + 1.5 * 10) / (self.n + 10)  # light prior early in the season

    @property
    def away_avg(self) -> float:
        return (self.ag + 1.2 * 10) / (self.n + 10)

    @property
    def team_avg(self) -> float:
        return (self.home_avg + self.away_avg) / 2

    def played(self, t: str) -> int:
        return len(self.games.get(t, []))

    # ------------------------------------------------------------------ records
    def rec(self, t: str, venue: str | None = None, last: int | None = None, vs: set | None = None) -> dict:
        gs = [g for g in self.games.get(t, []) if (venue is None or g["venue"] == venue) and (vs is None or g["opp"] in vs)]
        if last:
            gs = gs[-last:]
        n = len(gs)
        w = sum(g["gf"] > g["ga"] for g in gs)
        d = sum(g["gf"] == g["ga"] for g in gs)
        gf, ga = sum(g["gf"] for g in gs), sum(g["ga"] for g in gs)
        return {
            "p": n, "w": w, "d": d, "l": n - w - d, "gf": gf, "ga": ga, "pts": 3 * w + d,
            "ppg": round((3 * w + d) / n, 2) if n else None,
            "gfpg": round(gf / n, 2) if n else None, "gapg": round(ga / n, 2) if n else None,
            "avg_total": round((gf + ga) / n, 2) if n else None,
            "btts": round(sum(g["gf"] > 0 and g["ga"] > 0 for g in gs) / n, 2) if n else None,
            "over25": round(sum(g["gf"] + g["ga"] > 2 for g in gs) / n, 2) if n else None,
            "under45": round(sum(g["gf"] + g["ga"] < 5 for g in gs) / n, 2) if n else None,
            "results": "".join("W" if g["gf"] > g["ga"] else "D" if g["gf"] == g["ga"] else "L" for g in gs),
        }

    def table(self) -> list[dict]:
        if self._table is None:
            rows = []
            for t in self.games:
                r = self.rec(t)
                rows.append({"team": t, "p": r["p"], "pts": r["pts"], "gd": r["gf"] - r["ga"], "gf": r["gf"]})
            rows.sort(key=lambda r: (-r["pts"], -r["gd"], -r["gf"], r["team"]))
            for i, r in enumerate(rows, 1):
                r["pos"] = i
            self._table = rows
        return self._table

    def pos(self, t: str) -> int | None:
        return next((r["pos"] for r in self.table() if r["team"] == t), None)

    def pts_at(self, pos: int) -> int | None:
        tb = self.table()
        return tb[pos - 1]["pts"] if 0 < pos <= len(tb) else None

    def band(self, t: str) -> tuple[str, str]:
        p = self.pos(t) or (10 if comp_mod.is_pl() else 16)
        for key, label, lo, hi in bands():
            if lo <= p <= hi:
                return key, label
        return "mid", "mid table"

    def band_teams(self, key: str) -> set:
        lo, hi = next((lo, hi) for k, _, lo, hi in bands() if k == key)
        return {r["team"] for r in self.table() if lo <= r["pos"] <= hi}

    # ------------------------------------------------------------------ strength
    def att(self, t: str) -> float:
        """Goals scored per game vs the league average (1.0 = average), lightly shrunk."""
        r = self.rec(t)
        return ((r["gf"] + 3 * self.team_avg) / (r["p"] + 3)) / self.team_avg

    def dfn(self, t: str) -> float:
        """Goals conceded per game vs the league average (above 1 = leakier)."""
        r = self.rec(t)
        return ((r["ga"] + 3 * self.team_avg) / (r["p"] + 3)) / self.team_avg

    def exp_goals(self, t: str, opp: str, venue: str) -> float:
        base = self.home_avg if venue == "H" else self.away_avg
        return base * self.att(t) * self.dfn(opp)

    # ------------------------------------------------------------------ checks
    def form_vs_par(self, t: str, n: int = 6) -> dict:
        """Last n games scored against how good those opponents are (rule 3)."""
        rows, tot = [], {"pts": 0, "exp_pts": 0.0, "gf": 0, "exp_gf": 0.0, "ga": 0, "exp_ga": 0.0}
        for g in self.games.get(t, [])[-n:]:
            ef = self.exp_goals(t, g["opp"], g["venue"])
            ea = self.exp_goals(g["opp"], t, "A" if g["venue"] == "H" else "H")
            ep = exp_points(ef, ea)
            pts = 3 if g["gf"] > g["ga"] else 1 if g["gf"] == g["ga"] else 0
            rows.append({**g, "pts": pts, "exp_pts": round(ep, 2), "opp_pos": self.pos(g["opp"])})
            tot["pts"] += pts
            tot["exp_pts"] += ep
            tot["gf"] += g["gf"]
            tot["exp_gf"] += ef
            tot["ga"] += g["ga"]
            tot["exp_ga"] += ea
        tot = {k: round(v, 2) for k, v in tot.items()}
        tot["n"] = len(rows)
        tot["pts_diff"] = round(tot["pts"] - tot["exp_pts"], 2)
        tot["gf_diff"] = round(tot["gf"] - tot["exp_gf"], 2)
        tot["ga_diff"] = round(tot["ga"] - tot["exp_ga"], 2)
        avg_opp = [r["opp_pos"] for r in rows if r["opp_pos"]]
        tot["avg_opp_pos"] = round(sum(avg_opp) / len(avg_opp), 1) if avg_opp else None
        return {"games": rows, "total": tot}

    def similar(self, t: str, opp: str) -> dict:
        """How t has done this season against teams in the same table band as opp (main method)."""
        key, label = self.band(opp)
        teams = self.band_teams(key) - {opp, t}
        return {"band": label, "teams": sorted(teams), **self.rec(t, vs=teams)}

    def last_date(self, t: str, before: str) -> str | None:
        ds = [g["date"] for g in self.games.get(t, []) if g["date"] < before]
        return ds[-1] if ds else None


def rest_info(state: SeasonState, t: str, d: str, extra: list[dict] | None = None) -> dict:
    """Days since the last game (league plus any cup/European games we know of)."""
    dates = [(g["date"], comp_mod.cfg()["name"]) for g in state.games.get(t, []) if g["date"] < d]
    dates += [(x["date"], x["comp"]) for x in (extra or []) if x["date"] < d]
    upcoming = sorted((x["date"], x["comp"]) for x in (extra or []) if x["date"] > d)
    if not dates:
        return {"days": None, "last_comp": None, "games_8d": 0, "next_extra": upcoming[0] if upcoming else None}
    dates.sort()
    last, comp = dates[-1]
    days = (date.fromisoformat(d) - date.fromisoformat(last)).days
    g8 = sum(1 for x, _ in dates if (date.fromisoformat(d) - date.fromisoformat(x)).days <= 8)
    nxt = upcoming[0] if upcoming else None
    return {"days": days, "last_comp": comp, "last_date": last, "games_8d": g8,
            "next_extra": {"date": nxt[0], "comp": nxt[1],
                           "days": (date.fromisoformat(nxt[0]) - date.fromisoformat(d)).days} if nxt else None}


def rest_bucket(days: int | None) -> str | None:
    if days is None or days > 30:
        return None
    return "short" if days <= 3 else "normal" if days <= 5 else "long"


REST_LABEL = {"short": "3 days or fewer", "normal": "4-5 days", "long": "6+ days"}
