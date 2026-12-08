"""Champions League engine: the Premier League model and rules, fed with Champions League games.

What is different from the Premier League, and why:

* Team strength comes from data/ucl/strength.json: the same time-weighted Poisson fit as the PL model, run on
  every Champions League, Europa League and Conference League game plus the domestic leagues we have results
  for. European games link the leagues, so Real Madrid are rated against Arsenal, not against a promoted side.
* The baseline goal rates (home and away goals per game) come from Champions League games only.
* There are no shot, corner or card stats for these games, so there are no style tags: style patterns and
  style-based rules simply don't fire. Tiers are by strength rating (top 8 / middle / bottom 12).
* Scores are 90-minute scores: extra time and penalties are stripped when the data is built.
* No bookmaker prices (free Odds API plan): picks show the model's fair price only.
"""
from __future__ import annotations

import json
import os
import statistics
import threading
import time
from datetime import date

from . import comp as comp_mod
from . import rules as rules_mod
from . import ucl_data
from .engine import Engine
from .form import SeasonState
from .pipeline import CURRENT_SEASON

UCL_DIR = ucl_data.UCL
REFRESH_AGE = 6 * 3600   # re-pull ESPN at most every 6 hours
THIN_DATA = 10.0         # weighted games below this: the rating leans on the cautious prior

UCL_TIERS = {"top": "Top 8 (strength)", "mid": "Middle (strength)", "bottom": "Bottom 12 (strength)"}


def _read(name: str):
    return json.loads((UCL_DIR / name).read_text(encoding="utf-8"))


class CompEngine(Engine):
    """Engine for the Champions League. Everything not overridden here works exactly like the PL engine."""

    tiers = UCL_TIERS
    TOP_POS, BOTTOM_POS = 8, 25

    def __init__(self, matches, fixtures, today=None, strength=None):
        self.strength = strength or {"teams": {}}
        super().__init__(matches, fixtures, today)
        # the table and form: this season's Champions League games (league phase and any knockouts)
        self.state = SeasonState.from_matches(matches, CURRENT_SEASON)
        self._rank = self._strength_rank()

    # ------------------------------------------------------------------ model
    def participants(self) -> set[str]:
        teams = {t for m in self.matches if m["season"] == CURRENT_SEASON for t in (m["home"], m["away"])}
        return teams | {t for f in self.fixtures for t in (f["home"], f["away"])}

    def _fit_model(self, half_life_days: float = 180.0, iters: int = 40) -> None:
        # baseline home/away goal rates from Champions League games (same time weighting as the PL)
        rows = []
        for m in self.matches:
            age = (self.today - date.fromisoformat(m["date"])).days
            if age >= 0:
                rows.append((m["hg"], m["ag"], 0.5 ** (age / half_life_days)))
        sw = sum(r[2] for r in rows) or 1.0
        mu_h = sum(r[0] * r[2] for r in rows) / sw if rows else 1.6
        mu_a = sum(r[1] * r[2] for r in rows) / sw if rows else 1.25
        # team ratings from the cross-league fit, rescaled so the average Champions League side is 1.0
        st = self.strength.get("teams", {})
        teams = set(self.participants()) | {t for m in self.matches for t in (m["home"], m["away"])}
        raw = {t: (st[t]["att"], st[t]["def"]) if t in st else (0.78, 1.25) for t in teams}
        part = [t for t in self.participants()] or list(teams)
        ma = statistics.mean(raw[t][0] for t in part)
        md = statistics.mean(raw[t][1] for t in part)
        self.mu_h, self.mu_a = mu_h, mu_a
        self.att = {t: raw[t][0] / ma for t in teams}
        self.dfn = {t: raw[t][1] / md for t in teams}

    def _league_averages(self) -> dict:
        hist = self.matches  # no shot stats for these games, so every game counts
        n = max(len(hist), 1)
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

    # ------------------------------------------------------------------ tiers and styles
    def _strength_rank(self) -> dict[str, int]:
        part = sorted(self.participants(), key=lambda t: -(self.att.get(t, 0.8) / self.dfn.get(t, 1.2)))
        return {t: i for i, t in enumerate(part, 1)}

    def current_tier(self, team: str) -> str:
        r = self._rank.get(team)
        if r is None:
            return "bottom"
        return "top" if r <= self.TOP_POS else ("bottom" if r >= self.BOTTOM_POS else "mid")

    def current_style(self, team: str):
        return "No style data", [], None

    def rating_rank(self, team: str) -> int | None:
        return self._rank.get(team)

    def comp_cautions(self, home: str, away: str, f: dict | None = None) -> list[str]:
        out = ["Champions League numbers come from goals only (no shot data) and a cross-league strength rating, "
               "and there are no bookmaker prices to check them against: treat them as rougher than Premier League ones."]
        st = self.strength.get("teams", {})
        for t in (home, away):
            s = st.get(t)
            if not s or s.get("seen", 0) < THIN_DATA:
                out.append(f"{t} have little data we can use (no domestic league results in our feed), "
                           f"so their rating leans on a cautious prior.")
        if f and f.get("stage") and f["stage"] not in ("league-phase", "group-stage"):
            out.append("Knockout leg priced as a single 90-minute match: the first-leg score and the tie situation "
                       "are not taken into account, and extra time and penalties don't count.")
        return out


# ---------------------------------------------------------------- loading
def _merge_live(matches: list[dict], today: date) -> list[dict]:
    """Add finished games recorded by the live feed since the data was built."""
    from . import live
    with comp_mod.use("UCL"):
        rows = live.load_results()
    have = {(m["date"], m["home"], m["away"]) for m in matches}
    add = []
    for r in rows:
        if (r["date"], r["home"], r["away"]) in have or r["date"] >= today.isoformat():
            continue
        add.append({"date": r["date"], "season": ucl_data.season_of(r["date"]), "home": r["home"], "away": r["away"],
                    "has_stats": False, "hg": r["hg"], "ag": r["ag"], "stage": "live"})
    return sorted(matches + add, key=lambda m: m["date"]) if add else matches


def build_engine(today: date) -> tuple[CompEngine, list[dict]]:
    matches = _merge_live(_read("matches.json"), today)
    matches = [m for m in matches if m["date"] < today.isoformat()]
    fixtures = [f for f in _read("fixtures.json") if f["date"] >= today.isoformat()]
    done = {(m["date"], m["home"], m["away"]) for m in matches}
    fixtures = [f for f in fixtures if (f["date"], f["home"], f["away"]) not in done]
    e = CompEngine(matches, fixtures, today, _read("strength.json"))
    return e, fixtures


def load_into(state, today: date, pl_engine=None) -> None:
    """Fill the Champions League state (engine, fixtures, caches)."""
    e, fixtures = build_engine(today)
    with comp_mod.use("UCL"):
        bt = backtest_cached(e.matches)
    pl_eff = (pl_engine.effects or {}) if pl_engine else {}
    # rule records from Champions League seasons; the small rest and momentum nudges reuse the PL estimates
    # (far more games behind them)
    e.effects = {**bt, "momentum": pl_eff.get("momentum", bt.get("momentum")), "rest": pl_eff.get("rest", bt.get("rest"))}
    extra = _read("extra.json")
    if pl_engine is not None:  # English clubs: FA Cup and League Cup games too
        for t, games in (pl_engine.extra or {}).items():
            more = [g for g in games if g.get("comp") not in ("Champions League", "Europa League", "Conference League")]
            if more and t in extra:
                extra[t] = sorted(extra[t] + more, key=lambda x: x["date"])
    e.extra = extra
    state["engine"] = e
    state["fixtures"] = {f["id"]: f for f in fixtures}
    state["detail"] = {}


def backtest_matches(matches: list[dict]) -> list[dict]:
    """Seasons with a 36-team league phase (2024/25 on): the old 4-team groups don't make a usable table."""
    return [m for m in matches if m["season"] >= 2024]


def backtest_cached(matches: list[dict]) -> dict:
    path = UCL_DIR / "rules_backtest.json"
    ms = backtest_matches(matches)
    key = (f"{len(ms)}:{ms[-1]['date'] if ms else ''}:{json.dumps(rules_mod.thresholds(), sort_keys=True)}"
           f":{json.dumps(rules_mod.PICKS, sort_keys=True)}:{json.dumps({r['id']: r['tier'] for r in rules_mod.RULES})}")
    if path.exists():
        try:
            c = json.loads(path.read_text(encoding="utf-8"))
            if c.get("key") == key:
                return c["data"]
        except ValueError:
            pass
    data = rules_mod.backtest(ms) if ms else {"rules": {}, "rest": {}, "baseline": {}, "momentum": {}, "seasons": ""}
    try:
        path.write_text(json.dumps({"key": key, "data": data}), encoding="utf-8")
    except OSError:
        pass
    return data


# ---------------------------------------------------------------- refreshing from ESPN
_refresh_lock = threading.Lock()


def stale() -> bool:
    p = UCL_DIR / "matches.json"
    return not p.exists() or time.time() - p.stat().st_mtime > REFRESH_AGE


def refresh(today: date, force: bool = False) -> bool:
    """Re-pull recent Champions League, European and domestic games and rebuild the data. True when rebuilt."""
    if os.environ.get("ESPN_LIVE", "1") == "0":
        return False
    if not force and not stale():
        return False
    if not _refresh_lock.acquire(blocking=False):
        return False
    try:
        ucl_data.fetch_recent(today)
        ucl_data.build(today)
        return True
    finally:
        _refresh_lock.release()
