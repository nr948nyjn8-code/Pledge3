"""FastAPI server for the Premier League betting helper.

Run:  uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, timedelta

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .pipeline import DATA as _DATA


def _load_env() -> None:
    """Read backend/.env (KEY=value lines) so keys don't need exporting by hand."""
    env = _DATA.parent / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                k, v = (x.strip().strip('"').strip("'") for x in line.split("=", 1))
                if v and k not in os.environ:
                    os.environ[k] = v


_load_env()

from . import agents, context as ctx_mod, live, news as news_mod, odds as odds_mod, rules as rules_mod  # noqa: E402
from . import comp as comp_mod  # noqa: E402
from .catalog import FAMILIES, GROUPS, label, option_label, relevant_sides, team_hits, valid  # noqa: E402
from .engine import Engine, PRED, STYLE_INFO, TIERS  # noqa: E402
from .explain import explain  # noqa: E402
from .pipeline import CURRENT_SEASON, DATA, rebuild as rebuild_data, run as run_pipeline  # noqa: E402
from .teams import team_meta  # noqa: E402


@asynccontextmanager
async def _lifespan(_app):
    # Start loading the model and warming the feeds in the background as soon as the server boots,
    # so the first screen doesn't have to wait for it (and the port opens straight away for Render).
    threading.Thread(target=_startup_sync, daemon=True).start()
    yield


app = FastAPI(title="PL Edge", lifespan=_lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ---------------------------------------------------------------- password (when hosted online)
# Set APP_PASSWORD on the host and the browser asks for it once (any username works).
@app.middleware("http")
async def _password(request, call_next):
    pw = os.environ.get("APP_PASSWORD", "")
    if pw and request.url.path != "/healthz" and request.method != "OPTIONS":
        import base64
        import secrets
        given = ""
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("basic "):
            try:
                given = base64.b64decode(auth[6:]).decode("utf-8").split(":", 1)[-1]
            except Exception:  # noqa: BLE001
                given = ""
        if not secrets.compare_digest(given.encode(), pw.encode()):
            from fastapi.responses import Response
            return Response("Password needed", status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="PL Edge"'})
    return await call_next(request)


class _CompetitionMiddleware:
    """Switch the request to the Champions League when it says ?comp=UCL (or names a UCL- fixture).

    Everything else, including every request the app made before, stays on the Premier League."""

    def __init__(self, app_):
        self.app = app_

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        c = "PL"
        qs = scope.get("query_string", b"").decode("latin-1")
        if "comp=" in qs:
            from urllib.parse import parse_qs
            c = comp_mod.normalise((parse_qs(qs).get("comp") or [""])[0])
        if "/UCL-" in scope.get("path", ""):
            c = "UCL"
        token = comp_mod.set_current(c)
        try:
            await self.app(scope, receive, send)
        finally:
            comp_mod._cur.reset(token)


app.add_middleware(_CompetitionMiddleware)

# Compress responses over 1 KB: the bet-card feed drops from about 340 KB to about 31 KB, the web app's
# JavaScript from 1.1 MB to under 300 KB. Phones and browsers unpack it automatically.
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)


@app.get("/healthz")
def healthz():
    return {"ok": True}

VALUE_EDGE = 3.0  # percentage points
CORE_TTL = 1800  # rebuild a match's numbers after 30 minutes so fresh team news gets in
DETAIL_MARKETS = ["1x2", "double_chance", "btts", "total_1.5", "total_2.5", "total_3.5",
                  "home_goals_0.5", "home_goals_1.5", "away_goals_0.5", "away_goals_1.5", "clean_sheet", "win_to_nil"]

class _CompState(dict):
    """The loaded model and caches for the competition this request is about (one set per competition)."""

    def _d(self) -> dict:
        return _states.setdefault(comp_mod.current(), {})

    def __getitem__(self, k):
        return self._d()[k]

    def __setitem__(self, k, v):
        self._d()[k] = v

    def __delitem__(self, k):
        del self._d()[k]

    def __contains__(self, k):
        return k in self._d()

    def get(self, k, default=None):
        return self._d().get(k, default)

    def pop(self, k, *default):
        return self._d().pop(k, *default)

    def setdefault(self, k, default=None):
        return self._d().setdefault(k, default)


_states: dict[str, dict] = {"PL": {}}
_state = _CompState()
SYN_PATH = DATA / "synopses.json"


_load_lock = threading.Lock()
_ucl_load_lock = threading.Lock()
_core_locks: dict[str, threading.Lock] = {}
_core_locks_guard = threading.Lock()


# ---------------------------------------------------------------- state
def engine() -> Engine:
    if "engine" not in _state:
        with (_load_lock if comp_mod.is_pl() else _ucl_load_lock):  # start-up thread and first request: build once
            if "engine" not in _state:
                load()
    return _state["engine"]


def load() -> None:
    if not comp_mod.is_pl():
        return load_ucl()
    if not (DATA / "matches.json").exists():
        run_pipeline()
    matches = json.loads((DATA / "matches.json").read_text(encoding="utf-8"))
    fixtures = json.loads((DATA / "fixtures.json").read_text(encoding="utf-8"))
    today = date.fromisoformat(os.environ["TODAY"]) if os.environ.get("TODAY") else date.today()
    fixtures = [f for f in fixtures if f["date"] >= today.isoformat()]
    e = Engine(matches, fixtures, today)
    e.effects = backtest_cached(matches)
    e.extra = live.load_other_comps()
    _state["engine"] = e
    _state["fixtures"] = {f["id"]: f for f in fixtures}
    _state["detail"] = {}


def load_ucl() -> None:
    """Champions League model from data/ucl (built from ESPN, committed to the repo so a fresh server has it)."""
    from . import ucl
    with comp_mod.use("PL"):
        pl = engine()
    today = date.fromisoformat(os.environ["TODAY"]) if os.environ.get("TODAY") else date.today()
    with comp_mod.use("UCL"):
        ucl.load_into(_state, today, pl)


def backtest_cached(matches: list[dict]) -> dict:
    """Rule records and schedule/momentum effects; recomputed only when the results change."""
    path = DATA / "rules_backtest.json"
    key = (f"{len(matches)}:{matches[-1]['date'] if matches else ''}:{json.dumps(rules_mod.THRESHOLDS, sort_keys=True)}"
           f":{json.dumps(rules_mod.PICKS, sort_keys=True)}:{json.dumps({r['id']: r['tier'] for r in rules_mod.RULES})}")
    if path.exists():
        try:
            c = json.loads(path.read_text(encoding="utf-8"))
            if c.get("key") == key:
                return c["data"]
        except ValueError:
            pass
    data = rules_mod.backtest(matches)
    path.write_text(json.dumps({"key": key, "data": data}), encoding="utf-8")
    return data


def fixture(fid: str) -> dict:
    with comp_mod.use(comp_mod.of_fixture(fid)):
        engine()
        f = _state["fixtures"].get(fid)
    if not f:
        raise HTTPException(404, "Fixture not found")
    return f


def upcoming(days: int) -> list[dict]:
    e = engine()
    until = (e.today + timedelta(days=days)).isoformat()
    return [f for f in _state["fixtures"].values() if f["date"] <= until]


def match_core(fid: str, extras: bool = False) -> dict:
    """Model, patterns, explanation and odds for one fixture (cached).

    extras=True also pulls the per-match live markets (BTTS, double chance, team
    goals), which cost Odds API quota, so it's only used for matches being viewed.
    """
    with _core_locks_guard:
        lock = _core_locks.setdefault(fid, threading.Lock())
    with lock, comp_mod.use(comp_mod.of_fixture(fid)):  # two screens, same match: build once, both reuse it
        return _match_core(fid, extras)


def _match_core(fid: str, extras: bool = False) -> dict:
    core = _state["detail"].get(fid)
    ttl = 300 if core and core["fixture"]["date"] <= engine().today.isoformat() else CORE_TTL  # matchday: line-ups
    if core and time.time() - core.get("t", 0) > ttl:
        core = None
    if core and extras and core["news"].get("enabled") and not core["news"]["sources"].get("headlines"):
        core = None  # the match page wants headlines too
    if core:
        if extras and odds_mod.api_key() and not core["odds"].get("extras"):
            core["odds"] = odds_mod.get_odds(core["fixture"], core["probs"], extras=True)
        return core
    e, f = engine(), fixture(fid)
    lh0, la0, pat = e.expected_goals(f["home"], f["away"], f["date"])
    probs_stats = e.markets(lh0, la0)
    # real-life context: team news nudges expected goals a little (never the rules)
    form = pat.get("form", {})
    # matchday: official line-ups and the referee (ESPN), about an hour before kick-off
    pm = None
    if f["date"] == e.today.isoformat() and news_mod.enabled():
        g = game_for_fixture(fid)
        if g and g.get("source") == "espn" and g.get("state") in ("pre", "in", "ht"):
            pm = ctx_mod.prematch(live._espn_get, g["source_id"])
    mn = news_mod.match_news(f, {s: (form.get(s) or {}).get("rest") for s in ("home", "away")}, with_headlines=extras,
                             extra={"home": e.extra.get(f["home"]), "away": e.extra.get(f["away"])},
                             xi=(pm or {}).get("lineups"))
    adj = mn["adjust"]
    lh, la = (lh0 * adj["home"], la0 * adj["away"]) if adj["applied"] else (lh0, la0)
    cx = {"weather": None, "referee": None, "motivation": []}
    if mn.get("enabled"):
        cx["weather"] = ctx_mod.weather(f, fetch=extras)
        if cx["weather"] and news_mod.adjust_enabled():
            lh, la = lh * cx["weather"]["goals_mult"], la * cx["weather"]["goals_mult"]
        cx["referee"] = ctx_mod.referee_view((pm or {}).get("referee"))
        if "derbies" not in _state:
            _state["derbies"] = ctx_mod.derby_records(e.matches)
        cx["motivation"] = ctx_mod.motivation(e.state, f["home"], f["away"], rules_mod._need,
                                              mn.get("headlines") or {}, _state["derbies"])
        mn["flags"] += cx["motivation"]
        w = cx["weather"]
        if w and w["notes"]:
            mn["flags"].append({"side": None, "kind": "weather", "level": "medium" if w["goals_mult"] < 1 else "small",
                                "text": f"Weather at kick-off: {w['sky']}, {w['temp']}°C. " + "; ".join(w["notes"]).capitalize() + "."})
        r = cx["referee"]
        if r and r.get("known") and r.get("style") in ("card-happy", "lenient"):
            mn["flags"].append({"side": None, "kind": "referee", "level": "small",
                                "text": f"Referee {r['name']} is {r['style']}: {r['cards']} cards a game vs "
                                        f"{r['league']['cards']} average ({r['n']} games since 2019)."})
    mn["context"] = cx
    probs = e.markets(lh, la) if (lh, la) != (lh0, la0) else probs_stats
    core = {
        "fixture": f, "lam": (lh, la), "xg": {"home": round(lh, 2), "away": round(la, 2)},
        "xg_stats": {"home": round(lh0, 2), "away": round(la0, 2)},
        "probs": probs, "probs_stats": probs_stats, "patterns": pat, "explain": explain(e, f, lh, la, pat, probs),
        "recent": {"home": e.recent(f["home"], 10), "away": e.recent(f["away"], 10)},
        "news": mn, "t": time.time(),
    }
    big = [x for x in mn.get("flags", []) if x["level"] in ("big", "medium")]
    if big:
        moved = (f" Expected goals move from {lh0:.2f}-{la0:.2f} to {lh:.2f}-{la:.2f}." if adj["applied"] and
                 (round(lh, 2), round(la, 2)) != (round(lh0, 2), round(la0, 2)) else "")
        hurt = {"home": adj["home"], "away": adj["away"]}
        lean = "neutral" if abs(hurt["home"] - hurt["away"]) < 0.03 else ("home" if hurt["home"] > hurt["away"] else "away")
        core["explain"]["factors"].append({"label": "Team news", "text": " ".join(x["text"] for x in big[:3]) + moved,
                                           "lean": lean})
    core["odds"] = odds_mod.get_odds(f, probs, extras=extras)
    if mn.get("enabled"):
        mm = ctx_mod.market_moves(f, core["odds"])
        cx["market"] = mm
        for mv in mm["moves"]:
            mname, slabel = label(mv["market"], mv["selection"], f["home"], f["away"])
            way = "shortened" if mv["move_pts"] > 0 else "drifted"
            mn["flags"].append({"side": None, "kind": "market", "level": "medium",
                                "text": f"Market move: {slabel} {way} from {mv['from_odds']} to {mv['to_odds']} "
                                        f"({mv['from_pct']}% to {mv['to_pct']}%). "
                                        + ("Money is coming in for it." if mv["move_pts"] > 0 else "Money is going against it.")})
    # Andre's rules are judged on the stats alone; news only adds notes and fires his "weigh/watch" items
    core["rules"] = rules_mod.evaluate(e.state, f["home"], f["away"], {
        "probs": probs_stats, "patterns": pat, "best": core["odds"]["best"].get("1x2")})
    have = {r["id"] for r in core["rules"]}
    core["rules"] += [r for r in news_mod.rule_fires(mn, f) if r["id"] not in have]
    core["rule_news"] = {r["id"]: news_mod.rule_notes(r, mn, f) for r in core["rules"]}
    w = cx.get("weather")
    if w and w["goals_mult"] < 1:
        for r in core["rules"]:
            if r["id"] in news_mod.GOALS_UNDER:
                core["rule_news"][r["id"]].append({"tone": "supports", "text": "Strong wind forecast: goals a little harder to come by."})
            elif r["id"] in news_mod.GOALS_OVER:
                core["rule_news"][r["id"]].append({"tone": "against", "text": "Strong wind forecast: goals a little harder to come by."})
    _state["detail"][fid] = core
    return core


def fixture_meta(f: dict) -> dict:
    e = engine()
    return {
        "id": f["id"], "date": f["date"], "time": f["time"], "round": f["round"],
        "home": {**team_meta(f["home"]), "style": e.current_style(f["home"])[0], "tier": e.tiers[e.current_tier(f["home"])]},
        "away": {**team_meta(f["away"]), "style": e.current_style(f["away"])[0], "tier": e.tiers[e.current_tier(f["away"])]},
    }


PRICE_EDGE = 1.0  # PROPOSAL: "value" = best price at least 1 point better than the bookmakers' own fair chance


def _fair_by_book(sels: dict, names: tuple) -> dict:
    """{book: {selection: fair chance}} for books quoting every selection, margin removed."""
    books = set.intersection(*(set(sels.get(n, {})) for n in names)) if all(n in sels for n in names) else set()
    out = {}
    for b in books:
        inv = {n: 1 / sels[n][b] for n in names if (sels[n][b] or 0) > 1}
        if len(inv) == len(names):
            tot = sum(inv.values())
            out[b] = {n: v / tot for n, v in inv.items()}
    return out


DC_PARTS = {"home_draw": ("home", "draw"), "draw_away": ("draw", "away"), "home_away": ("home", "away")}


def market_fair_prob(odds: dict, market: str, sel: str) -> float | None:
    """The bookmakers' average chance for a selection with their margin taken out (live odds only)."""
    if odds.get("source") != "live":
        return None
    mk = odds["markets"]
    if market in ("1x2", "double_chance"):
        fair = _fair_by_book(mk.get("1x2") or {}, ("home", "draw", "away"))
        parts = DC_PARTS.get(sel, ()) if market == "double_chance" else (sel,)
        vals = [sum(f[x] for x in parts) for f in fair.values()] if parts else []
    else:
        sels = mk.get(market) or {}
        names = ("yes", "no") if market == "btts" else ("over", "under")
        vals = [f[sel] for f in _fair_by_book(sels, names).values() if sel in f]
    return sum(vals) / len(vals) if vals else None


def selection_info(core: dict, market: str, sel: str) -> dict:
    """Everything a bet card or slip leg needs for one selection."""
    f = core["fixture"]
    p = core["probs"][market][sel]
    best = core["odds"]["best"].get(market, {}).get(sel)
    prices = core["odds"]["markets"].get(market, {}).get(sel, {})
    mname, slabel = label(market, sel, f["home"], f["away"])
    use_h, use_a = relevant_sides(market, sel)
    hits_h = team_hits(core["recent"]["home"], market, sel, True) if use_h else []
    hits_a = team_hits(core["recent"]["away"], market, sel, False) if use_a else []
    n = len(hits_h) + len(hits_a)
    out = {
        "fixture_id": f["id"], "market": market, "selection": sel, "market_name": mname, "label": slabel,
        "model_prob": p, "fair_odds": round(1 / p, 2) if p > 0.005 else None,
        "best": best, "prices": prices,
        "last5": {"home": hits_h[-5:], "away": hits_a[-5:]},
        "hit_rate": round((sum(hits_h) + sum(hits_a)) / n, 3) if n else None, "hit_n": n,
        "why": core["explain"]["why"].get(market, {}).get(sel, ""),
        "rules": [{**t, "news_against": any(n["tone"] == "against" for n in core.get("rule_news", {}).get(t["id"], []))}
                  for t in rules_mod.annotate(core.get("rules", []), market, sel)],
    }
    ps = core.get("probs_stats", core["probs"])[market][sel]
    if abs(p - ps) >= 0.005:
        out["stats_prob"] = ps
        out["news_shift"] = round(100 * (p - ps), 1)
    if best:
        implied = 1 / best["price"]
        out.update({"implied_prob": round(implied, 4), "edge_pct": round(100 * (p - implied), 1),
                    "value": 100 * (p - implied) >= VALUE_EDGE})
        # PROPOSAL (changes the value flag): with real odds, judge value against the market, not the model.
        # Backtest: the model-vs-price flag lost 8.5% (2023-26, 1,575 bets); "best price 1+ point over the fair
        # Bet365 chance" made +16% on 48 bets (+53% on 66 in 2020-22). Small samples: track before trusting.
        mp = market_fair_prob(core["odds"], market, sel)
        if mp is not None:
            out["market_prob"] = round(mp, 4)
            out["price_edge_pts"] = round(100 * (mp - implied), 1)
            out["value"] = out["price_edge_pts"] >= PRICE_EDGE
    out["confidence"] = confidence(core, market, sel, out)
    # an average that suits the market
    rh, ra = core["recent"]["home"], core["recent"]["away"]
    if market.startswith("total_") or market == "btts":
        rows = rh + ra
        out["avg"] = {"value": round(sum(r["total"] for r in rows) / max(len(rows), 1), 1), "label": "Avg goals"}
    elif market.startswith("home_goals_"):
        out["avg"] = {"value": round(sum(r["gf"] for r in rh) / max(len(rh), 1), 1), "label": "Avg scored"}
    elif market.startswith("away_goals_"):
        out["avg"] = {"value": round(sum(r["gf"] for r in ra) / max(len(ra), 1), 1), "label": "Avg scored"}
    else:
        out["avg"] = {"value": f"{core['xg']['home']:.1f}-{core['xg']['away']:.1f}", "label": "xG"}
    return out


def confidence(core: dict, market: str, sel: str, info: dict) -> dict:
    """How many independent signals agree with this pick: a simple meter, not a probability."""
    fs = []

    def add(label_: str, tone: str):
        fs.append({"label": label_, "tone": tone})

    p = info["model_prob"]
    if p >= 0.65:
        add("Model makes it likely", "for")
    elif p <= 0.35:
        add("Model makes it unlikely", "against")
    if info.get("price_edge_pts") is not None and info["price_edge_pts"] >= PRICE_EDGE:
        add("Best price beats the market's own fair price", "for")
    if core["odds"].get("source") == "live" and info.get("edge_pct") is not None:
        if info["edge_pct"] >= VALUE_EDGE:
            add("Better price than the model's", "for")
        elif info["edge_pct"] <= -VALUE_EDGE:
            add("Price shorter than the model's", "against")
    if info.get("hit_rate") is not None and info.get("hit_n", 0) >= 6:
        if info["hit_rate"] >= 0.6:
            add("Landed in most recent games", "for")
        elif info["hit_rate"] <= 0.4:
            add("Missed in most recent games", "against")
    tags = info.get("rules") or []
    if any(not t["against"] for t in tags):
        add("Your rules back it", "for")
    if any(t["against"] for t in tags):
        add("Your rules say leave it off", "against")
    if any(t.get("news_against") for t in tags):
        add("This week's news goes against the rule", "against")
    if (info.get("news_shift") or 0) >= 1:
        add("Team news helps it", "for")
    elif (info.get("news_shift") or 0) <= -1:
        add("Team news hurts it", "against")
    for mv in ((core["news"].get("context") or {}).get("market") or {}).get("moves", []):
        if mv["market"] == market and mv["selection"] == sel:
            add("Money coming in for it" if mv["move_pts"] > 0 else "Money going against it",
                "for" if mv["move_pts"] > 0 else "against")
    w = (core["news"].get("context") or {}).get("weather")
    if w and w["goals_mult"] < 1 and market.startswith("total_"):
        add("Strong wind", "for" if sel == "under" else "against")
    n_for = sum(f["tone"] == "for" for f in fs)
    n_against = sum(f["tone"] == "against" for f in fs)
    level = "strong" if n_for >= 3 and n_against == 0 else "weak" if n_against > n_for else "mixed"
    return {"for": n_for, "against": n_against, "level": level, "factors": fs}


def _ref_price(core: dict, info: dict) -> float | None:
    """The price a pick is judged on: the best bookmaker price, or the model's fair price when the competition
    has no odds at all (Champions League on the free plan)."""
    if info.get("best"):
        return info["best"]["price"]
    if core["odds"].get("source") == "none":
        return info.get("fair_odds")
    return None


# ---------------------------------------------------------------- status
@app.get("/api/status")
def status():
    if not comp_mod.is_pl():
        return ucl_status()
    e = engine()
    cur = [m for m in e.matches if m["season"] == CURRENT_SEASON]
    return {
        "today": e.today.isoformat(),
        "seasons": [f"{s}/{(s + 1) % 100:02d}" for s in e.seasons()],
        "matches": len(e.matches),
        "upcoming": len(_state["fixtures"]),
        "last_result": cur[-1]["date"] if cur else None,
        "live_odds": bool(odds_mod.api_key()),
        "odds_quota": odds_mod.quota,
        "ai": agents.enabled(),
        "ai_model": agents.MODEL if agents.enabled() else None,
        "player_bets": False,
        "europe": (_maybe_refresh_europe(), europe_status())[1],
        "news": {"enabled": news_mod.enabled(), "adjust": news_mod.adjust_enabled(),
                 "injuries": news_mod.health.get("fpl"), "injuries_error": news_mod.health.get("fpl_error"),
                 "headlines_error": news_mod.health.get("headlines_error"), "ai_reader": agents.enabled()},
        "live_scores": {"source": live.health.get("source"), "error": live.health.get("error"),
                        "espn": live.espn_enabled(), "backup": bool(live.fd_key())},
    }


def ucl_status() -> dict:
    e = engine()
    cur = [m for m in e.matches if m["season"] == CURRENT_SEASON]
    return {
        "comp": "UCL", "today": e.today.isoformat(),
        "seasons": [f"{s}/{(s + 1) % 100:02d}" for s in e.seasons()],
        "matches": len(e.matches), "upcoming": len(_state["fixtures"]),
        "last_result": cur[-1]["date"] if cur else None,
        "live_odds": False, "odds_note": odds_mod.NO_ODDS_NOTE, "odds_quota": odds_mod.quota,
        "ai": agents.enabled(), "ai_model": agents.MODEL if agents.enabled() else None, "player_bets": False,
        "news": {"enabled": news_mod.enabled(), "adjust": news_mod.adjust_enabled(),
                 "injuries": news_mod.health.get("fpl"), "injuries_error": news_mod.health.get("fpl_error"),
                 "headlines_error": news_mod.health.get("headlines_error"), "ai_reader": agents.enabled()},
        "live_scores": {"source": live.health.get("source"), "error": live.health.get("error"),
                        "espn": live.espn_enabled(), "backup": bool(live.fd_key())},
        "strength": {"built": e.strength.get("today"), "teams": len(e.strength.get("teams", {})),
                     "games": e.strength.get("games")},
    }


@app.get("/api/competitions")
def competitions():
    return [{"id": c["id"], "name": c["name"], "short": c["short"], "odds": c["odds"]} for c in comp_mod.COMPS.values()]


_europe_busy = {"on": False, "last": 0.0}
EUROPE_RETRY = 1800  # when the feed fails or has no games, try again after 30 minutes, not on every Home visit


def _maybe_refresh_europe() -> None:
    """Re-pull cup/European games in the background when the copy is over 2 hours old."""
    p = live.OTHER_PATH
    if _europe_busy["on"] or (p.exists() and time.time() - p.stat().st_mtime < live.OTHER_MAX_AGE):
        return
    if time.time() - _europe_busy["last"] < EUROPE_RETRY:
        return
    _europe_busy["on"] = True
    _europe_busy["last"] = time.time()

    def run():
        try:
            if live.sync_other_comps(engine().today):
                load()
        except Exception as ex:  # noqa: BLE001
            print("cup/European sync failed:", ex)
        finally:
            _europe_busy["on"] = False
    threading.Thread(target=run, daemon=True).start()


def europe_status() -> dict:
    """What the app knows about Champions League, Europa, Conference and cup games (for the Home screen)."""
    e = engine()
    pl = {t for f in _state["fixtures"].values() for t in (f["home"], f["away"])}
    teams = sorted(t for t in pl if e.extra.get(t))
    today = e.today.isoformat()
    recent = sorted(((x["date"], t, x["comp"], x.get("opp"), x.get("score")) for t in teams for x in e.extra[t]
                     if x["date"] <= today), reverse=True)[:6]
    return {"teams": teams, "games": sum(len(e.extra.get(t, [])) for t in pl), "health": live.other_health,
            "recent": [{"date": d, "team": t, "comp": c, "opp": o, "score": s} for d, t, c, o, s in recent]}


@app.post("/api/europe/refresh")
def refresh_europe():
    """Pull Champions League, Europa, Conference and cup games again now."""
    live.sync_other_comps(engine().today, force=True)
    load()
    return europe_status()


@app.post("/api/refresh")
def refresh():
    if not comp_mod.is_pl():
        from . import ucl
        try:
            ucl.refresh(engine().today, force=True)
        except Exception as e:  # noqa: BLE001
            print("Champions League refresh failed:", e)
        load()
        return status()
    run_pipeline()
    try:
        live.sync_other_comps(engine().today, force=True)
    except Exception as e:  # noqa: BLE001
        print("cup/European sync failed:", e)
    try:
        if live.sync_results(date(CURRENT_SEASON, 8, 1), engine().today, force=True):
            rebuild_data()
    except Exception as e:  # noqa: BLE001
        print("results sync failed:", e)
    load()
    return status()


def _startup_sync() -> None:
    """Pull this season's results from the live feed (at most every 6 hours) and reload the model."""
    try:
        today = engine().today
        try:  # build the next 10 days' matches now, so Home and Games open instantly
            for f in upcoming(10):
                match_core(f["id"])
        except Exception as ex:  # noqa: BLE001
            print("warm-up failed:", ex)
        try:
            n = live.sync_results(date(CURRENT_SEASON, 8, 1), today)
        except Exception as ex:  # noqa: BLE001
            print("results sync failed:", ex)
            n = None
        try:
            k = live.sync_other_comps(today)
        except Exception as ex:  # noqa: BLE001
            print("cup/European sync failed:", ex)
            k = None
        if n:
            rebuild_data()
        if n or k:
            load()
            print(f"live feed: {n or 0} results this season, {k or 0} cup/European games; model reloaded")
        if news_mod.enabled():
            from . import fatigue
            teams = {t for f in _state["fixtures"].values() for t in (f["home"], f["away"])}
            if fatigue.warm(engine().extra, teams, today):
                _state["detail"] = {}
            news_mod.warm_headlines(sorted(teams))
    except Exception as e:  # noqa: BLE001
        print("results sync failed:", e)
    _startup_ucl()


def _startup_ucl() -> None:
    """After the Premier League is ready: load the Champions League, refresh it from ESPN when the copy is
    over 6 hours old, and build the next 10 days' matches."""
    from . import ucl
    with comp_mod.use("UCL"):
        try:
            e = engine()
            if ucl.refresh(e.today):
                load()
                print("Champions League data refreshed from ESPN")
            for f in upcoming(10):
                match_core(f["id"])
        except Exception as ex:  # noqa: BLE001
            print("Champions League start-up failed:", ex)


@app.post("/api/odds/refresh")
def refresh_odds():
    """Drop cached prices so the next request pulls fresh odds (costs API quota)."""
    odds_mod.clear_cache()
    engine()
    _state["detail"] = {}
    return status()


# ---------------------------------------------------------------- fixtures and matches
@app.get("/api/fixtures")
def fixtures(days: int = 21):
    out = []
    for f in upcoming(days):
        core = match_core(f["id"])
        best = core["odds"]["best"].get("1x2", {})
        out.append({
            **fixture_meta(f),
            "probs": core["probs"]["1x2"], "xg": core["xg"],
            "best_odds": {k: v["price"] for k, v in best.items()},
            "odds_source": core["odds"]["source"],
            "summary": core["explain"]["summary"],
        })
    return JSONResponse(out)


@app.get("/api/matches/{fid}")
def match(fid: str):
    e = engine()
    core = match_core(fid, extras=True)
    f = core["fixture"]
    markets = []
    for mk in DETAIL_MARKETS:
        sels = [selection_info(core, mk, s) for s in PRED[mk]]
        markets.append({"key": mk, "name": sels[0]["market_name"], "selections": sels})
    keep = ("name", "short", "colour", "style", "style_description", "traits", "tier", "rating", "current", "style_record")
    home_p, away_p = e.team_profile(f["home"]), e.team_profile(f["away"])
    return JSONResponse({
        "fixture": fixture_meta(f),
        "home": {k: home_p[k] for k in keep}, "away": {k: away_p[k] for k in keep},
        "xg": core["xg"], "markets": markets, "correct_score": core["probs"]["correct_score"],
        "explain": {k: core["explain"][k] for k in ("summary", "factors", "cautions")},
        "patterns": core["patterns"],
        "insights": {"home": e.insights(f["home"], f["away"], "H"), "away": e.insights(f["away"], f["home"], "A")},
        "recent": {"home": e.recent(f["home"], 15), "away": e.recent(f["away"], 15)},
        "h2h": e.h2h(f["home"], f["away"]),
        "odds": odds_view(core),
        "rules": rules_view(core),
        "checks": checks_view(core),
        "news": news_view(core),
    })


def news_view(core: dict) -> dict:
    """Team news for the match page: who's missing, headlines, flags, and what it did to the numbers."""
    mn, f = core["news"], core["fixture"]
    if not mn.get("enabled"):
        return {"enabled": False}
    ps, p = core["probs_stats"], core["probs"]
    moved = []
    for mk, sel in (("1x2", "home"), ("1x2", "draw"), ("1x2", "away"), ("total_2.5", "over"), ("btts", "yes")):
        if abs(p[mk][sel] - ps[mk][sel]) >= 0.005:
            mname, slabel = label(mk, sel, f["home"], f["away"])
            moved.append({"market": mk, "selection": sel, "label": slabel, "market_name": mname,
                          "stats": ps[mk][sel], "with_news": p[mk][sel]})
    return {
        "enabled": True, "flags": mn["flags"], "availability": mn["availability"], "headlines": mn["headlines"],
        "adjust": {**mn["adjust"], "xg_stats": core["xg_stats"], "xg": core["xg"]}, "moved": moved,
        "fatigue": mn.get("fatigue"), "context": mn.get("context"),
        "sources": mn["sources"], "ai": news_mod.ai_cached(f["id"]), "ai_available": agents.enabled(),
        "thresholds": news_mod.NEWS_T,
    }


@app.get("/api/matches/{fid}/news")
def match_news(fid: str):
    return news_view(match_core(fid, extras=True))


@app.post("/api/matches/{fid}/news/ai")
def match_news_ai(fid: str, force: bool = False):
    """Claude reads this week's news for the match (web search, cached 3 hours). Needs ANTHROPIC_API_KEY."""
    core = match_core(fid, extras=True)
    try:
        ai = news_mod.ai_read(core["fixture"], core["news"], core["rules"], force=force)
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from e
    return {**news_view(core), "ai": ai}


def rules_view(core: dict) -> list[dict]:
    """Fired rules with the suggested bets priced, and both records."""
    e = engine()
    bt = (e.effects or {}).get("rules", {})
    base = (e.effects or {}).get("baseline", {})
    out = []
    order = {"banker": 0, "star": 1, "rule": 2, "watch": 3, "warn": 4, "weigh": 5}
    for r in core["rules"]:
        meta = rules_mod.RULE_BY_ID[r["id"]]
        rec = bt.get(r["id"], {})
        def leg(mk, sel, kind):
            info = selection_info(core, mk, sel)
            k = f"{mk}|{sel}"
            hist = rec.get("picks" if kind == "pick" else "avoid", {}).get(k)
            return {"market": mk, "selection": sel, "label": info["label"], "market_name": info["market_name"],
                    "model_prob": info["model_prob"], "best": info.get("best"),
                    "backtest": hist, "baseline": base.get(k)}
        out.append({
            **{k: r[k] for k in ("id", "tier", "title", "text")},
            "label": rules_mod.TIER_INFO[r["tier"]][0], "desc": meta["desc"],
            "your_record": meta["your_record"], "fired_before": rec.get("fired"),
            "news": core.get("rule_news", {}).get(r["id"], []), "source": r.get("source", "stats"),
            "picks": [leg(mk, sel, "pick") for mk, sel in r["picks"]],
            "avoid": [leg(mk, sel, "avoid") for mk, sel in r["avoid"]],
        })
    out.sort(key=lambda x: order.get(x["tier"], 9))
    return out


def _with_short(f: dict) -> dict:
    for g in f["games"]:
        g["opp_short"] = team_meta(g["opp"])["short"]
    return f


def checks_view(core: dict) -> dict:
    """The checks run on every game: similar opponents, form weighed by opposition, rest and momentum."""
    e, f = engine(), core["fixture"]
    st = e.state
    h, a = f["home"], f["away"]
    form = core["patterns"].get("form", {})
    return {
        "similar": {"home": st.similar(h, a), "away": st.similar(a, h)},
        "form": {side: _with_short(st.form_vs_par(t, 6)) for side, t in (("home", h), ("away", a))},
        "venue": {"home": st.rec(h, "H"), "away": st.rec(a, "A")},
        "table": {"home": st.pos(h), "away": st.pos(a), "played": {"home": st.played(h), "away": st.played(a)}},
        "schedule": {side: {"rest": form.get(side, {}).get("rest"), "mult": form.get(side, {}).get("mult"),
                            "notes": form.get(side, {}).get("notes", []), "bucket": form.get(side, {}).get("rest_bucket")}
                     for side in ("home", "away")},
        "effects": {"momentum": (e.effects or {}).get("momentum"), "rest": (e.effects or {}).get("rest")},
    }


def odds_view(core: dict) -> dict:
    o = core["odds"]
    out = {k: o[k] for k in ("source", "provider", "books", "updated") if k in o}
    if o.get("note"):
        out["note"] = o["note"]
    return out


# ---------------------------------------------------------------- bet-card feed
@app.get("/api/cards")
def cards(fixtures: str = "", groups: str = "", min_prob: float = 0.0, sort: str = "chance", days: int = 10,
          limit: int = 200, rules: bool = False, drop: str = "", tiers: str = ""):
    """Bet cards across upcoming fixtures, like a parlay-builder feed.

    Each card holds every option and line so the app can switch them without a
    round trip. `default` is the option/line we'd show first.
    """
    want_f = set(filter(None, fixtures.split(",")))
    want_g = set(filter(None, groups.split(",")))
    dropped = set(filter(None, drop.split(",")))
    want_t = set(filter(None, tiers.split(",")))   # e.g. "banker" or "star": only cards a rule of that kind backs
    if want_t:
        rules = True
    out = []
    for f in upcoming(days):
        if want_f and f["id"] not in want_f:
            continue
        core = match_core(f["id"], extras=bool(want_f) and len(want_f) <= 3)
        meta = fixture_meta(f)
        for fam in FAMILIES:
            if (want_g and fam["group"] not in want_g) or fam["family"] in dropped:
                continue
            lines = fam["lines"] or [None]
            sels = {}
            for line in lines:
                mk = fam["market"](line)
                for opt in fam["options"]:
                    sels[f"{mk}|{opt}"] = selection_info(core, mk, opt)
            # default: best edge among selections above the chance filter, else the likeliest
            # (prices under 1.30 are kept selectable but never shown first: they add almost nothing to a slip)
            eligible = [k for k, v in sels.items()
                        if v["model_prob"] >= min_prob and (_ref_price(core, v) or 0) >= 1.30]
            if min_prob and not eligible and not want_t:
                continue
            pool = eligible or list(sels)
            backed = [k for k, v in sels.items()
                      if any(not r["against"] and r["id"] != "rule_safe_under" and (not want_t or r["tier"] in want_t)
                             for r in v["rules"])]
            if rules and not backed:
                continue
            if backed and (rules or sort == "rules"):
                default = max(backed, key=lambda k: sels[k]["model_prob"])
            elif sort == "value":
                default = max(pool, key=lambda k: sels[k].get("edge_pct", -99))
            elif sort == "odds":
                default = max(pool, key=lambda k: (sels[k].get("best") or {}).get("price", 0))
            else:
                default = max(pool, key=lambda k: (sels[k]["model_prob"], sels[k].get("edge_pct", -99)))
            out.append({
                "id": f"{f['id']}|{fam['family']}",
                "fixture": meta, "family": fam["family"], "group": fam["group"],
                "title": fam["title"].format(home=f["home"], away=f["away"]),
                "lines": fam["lines"], "options": [
                    {"key": o, "label": option_label(fam["family"], o, meta["home"]["short"], meta["away"]["short"])}
                    for o in fam["options"]],
                "market_for_line": {str(l): fam["market"](l) for l in lines},
                "default": default, "selections": sels,
            })
    keyf = {
        "chance": lambda c: -c["selections"][c["default"]]["model_prob"],
        "value": lambda c: -c["selections"][c["default"]].get("edge_pct", -99),
        "odds": lambda c: -((c["selections"][c["default"]].get("best") or {}).get("price", 0)),
        "kickoff": lambda c: (c["fixture"]["date"], c["fixture"]["time"]),
        "rules": lambda c: (-max([{"banker": 3, "star": 2, "rule": 1, "watch": 0.5}.get(r["tier"], 0)
                                  for r in c["selections"][c["default"]]["rules"] if not r["against"]] or [0]),
                            -c["selections"][c["default"]]["model_prob"]),
    }.get(sort, lambda c: 0)
    out.sort(key=keyf)
    # returned as ready-made JSON: FastAPI's generic converter took about 2/3 of this endpoint's time
    return JSONResponse({"groups": GROUPS, "cards": out[:limit]})


# ---------------------------------------------------------------- slips
class Leg(BaseModel):
    fixture_id: str
    market: str
    selection: str
    bookmaker: str | None = None  # bookmaker key; best price when empty
    odds: float | None = None  # custom price typed by the user


class Slip(BaseModel):
    legs: list[Leg]
    stake: float | None = None


def price_slip(slip: Slip) -> dict:
    e = engine()
    if not slip.legs:
        raise HTTPException(400, "Slip is empty")
    legs, by_fixture = [], {}
    for i, l in enumerate(slip.legs):
        if not valid(l.market, l.selection):
            raise HTTPException(400, f"Unsupported market {l.market}/{l.selection}")
        core = match_core(l.fixture_id, extras=True)
        info = selection_info(core, l.market, l.selection)
        price, book_key = l.odds, l.bookmaker
        if price is None and book_key and book_key in info["prices"]:
            price = info["prices"][book_key]
        if price is None and info.get("best"):
            price, book_key = info["best"]["price"], info["best"]["book"]
        if price is None:
            price, book_key = info["fair_odds"] or 1.0, None
        f = core["fixture"]
        legs.append({
            **{k: info[k] for k in ("fixture_id", "market", "selection", "market_name", "label", "model_prob",
                                     "fair_odds", "best", "prices", "why", "last5", "hit_rate", "avg", "rules", "confidence")},
            "leg_id": str(i + 1), "match": f"{f['home']} v {f['away']}", "date": f["date"],
            "odds": round(price, 2), "bookmaker": book_key,
            "book_titles": {b["key"]: b["title"] for b in core["odds"]["books"]},
            "bookmaker_title": next((b["title"] for b in core["odds"]["books"] if b["key"] == book_key), "Model fair price" if not book_key else book_key),
            "implied_prob": round(1 / price, 4),
            "edge_pct": round(100 * (info["model_prob"] - 1 / price), 1),
            "stats_prob": info.get("stats_prob"), "news_shift": info.get("news_shift"),
        })
        by_fixture.setdefault(l.fixture_id, []).append((l.market, l.selection))

    # combined model chance: exact joint probability within a match, independent across matches
    model = 1.0
    same_game = []
    for fid, picks in by_fixture.items():
        core = match_core(fid)
        g = Engine.grid(*core["lam"])
        model *= Engine.joint(g, [PRED[m][s] for m, s in picks])
        if len(picks) > 1:
            naive = math.prod(core["probs"][m][s] for m, s in picks)
            joint = Engine.joint(g, [PRED[m][s] for m, s in picks])
            same_game.append({"match": f"{core['fixture']['home']} v {core['fixture']['away']}",
                              "legs": len(picks), "joint_prob": round(joint, 4), "naive_prob": round(naive, 4)})
    odds = math.prod(l["odds"] for l in legs)

    # live: where each leg stands now, and the slip's chance from here
    live_prob, any_live = 1.0, False
    for fid, picks in by_fixture.items():
        g = game_for_fixture(fid)
        core = match_core(fid)
        if g and g["state"] in ("in", "ht", "post"):
            any_live = True
            ip = live.inplay(*core["lam"], _with_names(g))
            if g["state"] == "post":
                p_fix = float(all(PRED[m][s_](g["score"]["home"], g["score"]["away"]) for m, s_ in picks))
            else:
                p_fix = live.final_joint(g["score"]["home"] or 0, g["score"]["away"] or 0, *ip["_rem"],
                                         [PRED[m][s_] for m, s_ in picks])
            live_prob *= p_fix
            for l in legs:
                if l["fixture_id"] == fid:
                    p_now = ip["probs"][l["market"]][l["selection"]]
                    l["live"] = {"state": g["state"], "clock": g.get("clock"), "score": g["score"],
                                 "prob_now": p_now, "result": live.settled(l["market"], l["selection"], g, p_now)}
        else:
            live_prob *= Engine.joint(Engine.grid(*core["lam"]), [PRED[m][s_] for m, s_ in picks])

    # bookmaker comparison: the whole slip priced at each bookmaker that quotes every leg
    books = {}
    for l in legs:
        core = match_core(l["fixture_id"])
        for b in core["odds"]["books"]:
            books.setdefault(b["key"], b["title"])
    compare = []
    for bk, title in books.items():
        ps = [l["prices"].get(bk) for l in legs]
        if all(ps):
            compare.append({"book": bk, "title": title, "odds": round(math.prod(ps), 2)})
    compare.sort(key=lambda x: -x["odds"])

    combined = {
        "odds": round(odds, 2), "implied_prob": round(1 / odds, 4), "model_prob": round(model, 4),
        "fair_odds": round(1 / model, 2) if model > 0 else None,
        "edge_pct": round(100 * (model - 1 / odds), 2),
        "expected_value": round(model * odds - 1, 3),
        "returns": round(odds * slip.stake, 2) if slip.stake else None,
        "same_game": same_game,
        "live_prob": round(live_prob, 4) if any_live else None,
    }
    src = "live" if odds_mod.api_key() else "demo"
    if all(comp_mod.of_fixture(l["fixture_id"]) == "UCL" for l in legs):
        src = "none"  # Champions League only: no bookmaker odds, every leg at the model's fair price
    return {"legs": legs, "combined": combined, "bookmakers": compare, "odds_source": src}


# ---------------------------------------------------------------- live games
def fixture_for_game(g: dict) -> dict | None:
    engine()
    for f in _state["fixtures"].values():
        if f["home"] == g["home"] and f["away"] == g["away"]:
            return f
    return None


def live_games() -> tuple[list[dict], int]:
    gs, poll = live.todays_games(engine().today)
    if live.add_finished(gs):
        _state["results_dirty"] = True
    return gs, poll


def game_for_fixture(fid: str) -> dict | None:
    with comp_mod.use(comp_mod.of_fixture(fid)):
        return _game_for_fixture(fid)


def _game_for_fixture(fid: str) -> dict | None:
    try:
        gs, _ = live_games()
    except Exception:  # noqa: BLE001
        return None
    f = _state["fixtures"].get(fid)
    if not f:
        return None
    return next((g for g in gs if g["home"] == f["home"] and g["away"] == f["away"]), None)


def _with_names(g: dict) -> dict:
    return {**g, "home_name": g["home"], "away_name": g["away"]}


def live_view(g: dict, core: dict) -> dict:
    """Compact live card: score, clock, key events, pre-match vs now chances."""
    ip = live.inplay(*core["lam"], _with_names(g)) if g["state"] in ("in", "ht", "post") else None
    return {
        "fixture": fixture_meta(core["fixture"]), "fixture_id": core["fixture"]["id"],
        "state": g["state"], "clock": g.get("clock"), "minute": g.get("minute"), "kickoff": g.get("kickoff"),
        "score": g["score"], "reds": g["reds"], "ht": g.get("ht"),
        "events": [e for e in g["events"] if e["type"] in ("goal", "own_goal", "penalty", "red")],
        "pre": core["probs"]["1x2"],
        "now": ip["probs"]["1x2"] if ip else core["probs"]["1x2"],
        "next_goal": ip["next_goal"] if ip and g["state"] != "post" else None,
        "stats": g["stats"],
    }


@app.get("/api/live")
def live_list():
    e = engine()
    try:
        gs, poll = live_games()
    except Exception as ex:  # noqa: BLE001
        gs, poll = [], live.IDLE_TTL
        live.health["error"] = str(ex)
    out = []
    for g in gs:
        f = fixture_for_game(g)
        if f and g["state"] != "off":
            out.append(live_view(g, match_core(f["id"])))
    order = {"in": 0, "ht": 0, "pre": 1, "post": 2}
    out.sort(key=lambda x: (order.get(x["state"], 3), x["kickoff"] or ""))
    nxt = next((fixture_meta(f) for f in sorted(_state["fixtures"].values(), key=lambda f: (f["date"], f["time"]))
                if f["date"] > e.today.isoformat()), None)
    return {"games": out, "poll_seconds": poll, "source": live.health.get("source"),
            "error": live.health.get("error"), "next": nxt if not out else None,
            "backup": bool(live.fd_key()), "espn": live.espn_enabled()}


LIVE_MARKETS = ["1x2", "double_chance", "btts", "total_0.5", "total_1.5", "total_2.5", "total_3.5", "total_4.5",
                "home_goals_0.5", "home_goals_1.5", "away_goals_0.5", "away_goals_1.5", "clean_sheet", "win_to_nil"]


@app.get("/api/live/{fid}")
def live_detail(fid: str):
    core = match_core(fid)
    g = game_for_fixture(fid)
    if not g:
        raise HTTPException(404, "This match isn't on today, or the live feed can't be reached")
    detail = live.summary(g) or {}
    g = dict(g)
    if detail.get("stats", {}).get("home"):
        g["stats"] = {**g["stats"], "home": {**g["stats"]["home"], **detail["stats"]["home"]},
                      "away": {**g["stats"]["away"], **detail["stats"].get("away", {})}}
    if detail.get("events"):
        g["events"] = detail["events"]
    g = live._finish(g)
    f = core["fixture"]
    ip = live.inplay(*core["lam"], _with_names(g)) if g["state"] in ("in", "ht", "post") else None
    markets = []
    for mk in LIVE_MARKETS:
        sels = []
        for s_ in PRED[mk]:
            pre = core["probs"][mk][s_]
            now = ip["probs"][mk][s_] if ip else pre
            mname, slabel = label(mk, s_, f["home"], f["away"])
            sels.append({"selection": s_, "label": slabel, "pre": pre, "now": now,
                         "fair_now": round(1 / now, 2) if now > 0.005 else None,
                         "result": live.settled(mk, s_, g, now if ip else None)})
        markets.append({"key": mk, "name": label(mk, next(iter(PRED[mk])), f["home"], f["away"])[0], "selections": sels})
    return {
        **live_view(g, core), "events_all": g["events"], "stats": g["stats"],
        "lineups": detail.get("lineups", {}), "markets": markets,
        "reasons": ip["reasons"] if ip else [core["explain"]["summary"]],
        "remaining_xg": ip["remaining_xg"] if ip else core["xg"],
        "poll_seconds": live.LIVE_TTL if live.is_on(g) else live.IDLE_TTL,
        "source": g["source"],
    }


@app.post("/api/slip/price")
def slip_price(slip: Slip):
    return JSONResponse(price_slip(slip))


@app.post("/api/slip/analyse")
def slip_analyse(slip: Slip):
    e = engine()
    priced = price_slip(slip)
    ctx_matches = {}
    for l in priced["legs"]:
        if l["fixture_id"] in ctx_matches:
            continue
        core = match_core(l["fixture_id"])
        f = core["fixture"]
        ctx_matches[l["fixture_id"]] = {
            "match": f"{f['home']} v {f['away']}", "date": f["date"], "expected_goals": core["xg"],
            "model_reasoning": core["explain"],
            "home": {"team": f["home"], "style": core["patterns"]["home_style"], "tier": core["patterns"]["home_tier"]},
            "away": {"team": f["away"], "style": core["patterns"]["away_style"], "tier": core["patterns"]["away_tier"]},
            "patterns": core["patterns"]["patterns"], "league_baseline": core["patterns"]["league"],
            "season_phase": core["patterns"]["phase"],
            "insights": _leg_insights(l["fixture_id"], f),
            "team_news": news_brief(core),
            "rules_backing": [{"rule": r["title"], "tier": r["tier"], "text": r.get("text", "")} for r in core["rules"]],
            "news_vs_rules": [{"rule": rules_mod.RULE_BY_ID[rid]["title"], **n}
                              for rid, ns in core.get("rule_news", {}).items() for n in ns],
            "ai_news_read": news_mod.ai_cached(f["id"]),
        }
    picks = [{
        "pick_id": l["leg_id"], "match": l["match"], "market": l["market_name"], "selection": l["label"],
        "odds": l["odds"], "bookmaker": l["bookmaker_title"], "model_prob_pct": round(100 * l["model_prob"], 1),
        "implied_prob_pct": round(100 * l["implied_prob"], 1), "edge_pct": l["edge_pct"],
        "recent_hit_rate_pct": round(100 * l["hit_rate"], 0) if l["hit_rate"] is not None else None,
        "model_reason": l["why"],
        "stats_only_prob_pct": round(100 * l["stats_prob"], 1) if l.get("stats_prob") is not None else None,
    } for l in priced["legs"]]
    c = priced["combined"]
    ctx = {
        "picks": picks,
        "combined": {"odds": c["odds"], "model_prob_pct": round(100 * c["model_prob"], 2),
                     "implied_prob_pct": round(100 * c["implied_prob"], 2), "edge_pct": c["edge_pct"],
                     "same_match_picks": bool(c["same_game"]), "same_game_detail": c["same_game"]},
        "matches": list(ctx_matches.values()),
        "data_note": f"Current-season results available up to {status()['last_result']}. Odds source: {priced['odds_source']}.",
    }
    return {**priced, "verdict": agents.analyse_slip(ctx)}


def _leg_insights(fid: str, f: dict) -> list:
    with comp_mod.use(comp_mod.of_fixture(fid)):
        e = engine()
        return e.insights(f["home"], f["away"], "H") + e.insights(f["away"], f["home"], "A")


def news_brief(core: dict) -> dict:
    mn = core["news"]
    if not mn.get("enabled"):
        return {}
    av = mn.get("availability") or {}
    return {
        "flags": [x["text"] for x in mn["flags"]],
        "absences": {s: [{k: b[k] for k in ("player", "pos", "status", "chance", "news", "role", "impact")}
                         for b in av.get(s, {}).get("absences", [])[:8]] for s in ("home", "away")},
        "headlines": {s: [h["title"] for h in (mn["headlines"].get(s) or [])[:6]] for s in ("home", "away")},
        "expected_goals_stats_only": core["xg_stats"], "expected_goals_with_news": core["xg"],
        "injury_feed": "ok" if mn["sources"]["fpl"] else (mn["sources"].get("fpl_error") or "unavailable"),
    }


# ---------------------------------------------------------------- weekly plan (Andre's format)
FAMILY_OF = {}
for _fam in FAMILIES:
    for _line in _fam["lines"] or [None]:
        FAMILY_OF[_fam["market"](_line)] = _fam["family"]


@app.get("/api/plan")
def weekly_plan(days: int = 7, drop: str = "", number_one: str = ""):
    """This week's picks in Andre's format: bankers, ★ games, safe picks, medium picks and the wins-only slip.

    Coin flips and "leave off" picks never appear, dropped markets are skipped, and picks involving a team on his
    Number One list are marked."""
    dropped = set(filter(None, drop.split(",")))
    no1 = set(filter(None, number_one.split(",")))
    out = {"bankers": [], "stars": [], "safe": [], "medium": [], "wins_only": []}
    for f in upcoming(days):
        core = match_core(f["id"])
        meta = fixture_meta(f)

        def pick(mk, sel, tier_reason=""):
            info = selection_info(core, mk, sel)
            return {"fixture": meta, "market": mk, "selection": sel, "label": info["label"],
                    "market_name": info["market_name"], "model_prob": info["model_prob"], "best": info.get("best"),
                    "confidence": info["confidence"], "rules": info["rules"], "reason": tier_reason,
                    "number_one": bool(no1 & {f["home"], f["away"]})}

        def ok(mk, sel):
            if FAMILY_OF.get(mk) in dropped:
                return False
            return not any(t["against"] for t in rules_mod.annotate(core["rules"], mk, sel))

        seen = set()
        for r in core["rules"]:
            if r["tier"] == "banker":
                for mk, sel in r["picks"]:
                    if ok(mk, sel) and (mk, sel) not in seen:
                        seen.add((mk, sel))
                        out["bankers"].append(pick(mk, sel, r["title"]))
            if r["id"] == "star" and r.get("side"):
                sel = "home_draw" if r["side"] == "home" else "draw_away"
                if ok("double_chance", sel):
                    out["stars"].append(pick("double_chance", sel, r["text"]))
        cands = []
        for mk in DETAIL_MARKETS:
            for sel in PRED[mk]:
                if (mk, sel) in seen or not ok(mk, sel):
                    continue
                info = selection_info(core, mk, sel)
                if info["confidence"]["level"] == "weak" or (_ref_price(core, info) or 0) < 1.2:
                    continue
                cands.append((info["model_prob"], info["confidence"]["for"] - info["confidence"]["against"], mk, sel))
        safe = sorted((c for c in cands if c[0] >= 0.72), key=lambda c: (-c[1], -c[0]))[:1]
        medium = sorted((c for c in cands if 0.55 <= c[0] < 0.72), key=lambda c: (-c[1], -c[0]))[:1]
        out["safe"] += [pick(c[2], c[3]) for c in safe]
        out["medium"] += [pick(c[2], c[3]) for c in medium]
        wins = sorted((c for c in cands if c[2] == "1x2" and c[3] != "draw" and c[0] >= 0.5), key=lambda c: -c[0])[:1]
        out["wins_only"] += [pick(c[2], c[3]) for c in wins]
    for k in ("safe", "medium", "wins_only"):
        out[k].sort(key=lambda x: (not x["number_one"], -x["confidence"]["for"], -x["model_prob"]))
        out[k] = out[k][:6]
    return JSONResponse(out)


# ---------------------------------------------------------------- results diary
@app.get("/api/diary/suggestions")
def diary_suggestions(days: int = 7):
    """Every bet the app suggests this week, with a snapshot of the factors behind it.

    The phone keeps the diary (like saved slips) and settles each bet after the game, so it can show which
    factors win. Suggested = a pick one of Andre's rules backs, or a pick the confidence meter rates strong."""
    out = []
    for f in upcoming(days):
        core = match_core(f["id"])
        picks = {}
        for r in core["rules"]:
            for mk, sel in r["picks"]:
                picks.setdefault((mk, sel), set()).add(r["title"])
        strong = []
        for mk in DETAIL_MARKETS:
            for sel in PRED[mk]:
                info = selection_info(core, mk, sel)
                if info["confidence"]["level"] == "strong" and 0.55 <= info["model_prob"] <= 0.77:  # skip prices too short to bother with
                    strong.append((info["confidence"]["for"], info["model_prob"], mk, sel))
        for _, _, mk, sel in sorted(strong, reverse=True)[:2]:
            picks.setdefault((mk, sel), set())
        for (mk, sel), rule_titles in picks.items():
            info = selection_info(core, mk, sel)
            out.append({
                "key": f"{f['id']}|{mk}|{sel}", "fixture_id": f["id"], "date": f["date"], "time": f["time"],
                "home": f["home"], "away": f["away"], "market": mk, "selection": sel,
                "label": info["label"], "market_name": info["market_name"],
                "model_prob": info["model_prob"], "stats_prob": info.get("stats_prob"),
                "odds": (info.get("best") or {}).get("price") if core["odds"].get("source") == "live" else None,
                "fair_odds": info["fair_odds"],
                "why": "rule" if rule_titles else "confidence", "rules": sorted(rule_titles),
                "confidence": info["confidence"],
                "news": sorted({x["kind"] for x in core["news"].get("flags", [])}),
            })
    return JSONResponse({"suggestions": out})


class SettleLeg(BaseModel):
    fixture_id: str
    date: str
    home: str
    away: str
    market: str
    selection: str


class SettleReq(BaseModel):
    legs: list[SettleLeg]


@app.post("/api/settle")
def settle(req: SettleReq):
    """Won / lost / pending for past picks, from the final scores (Champions League picks from UCL scores)."""
    groups: dict[str, list[int]] = {}
    for i, l in enumerate(req.legs):
        groups.setdefault(comp_mod.of_fixture(l.fixture_id), []).append(i)
    if set(groups) <= {comp_mod.current()}:
        return _settle(req)
    out: list = [None] * len(req.legs)
    for c, idx in groups.items():
        with comp_mod.use(c):
            res = _settle(SettleReq(legs=[req.legs[i] for i in idx]))["results"]
        for i, r in zip(idx, res):
            out[i] = r
    return {"results": out}


def _settle(req: SettleReq):
    e = engine()
    scores = {(m["date"], m["home"], m["away"]): (m["hg"], m["ag"]) for m in e.matches if m["date"] >= "2026-01-01"}
    for r in live.load_results():
        if r.get("hg") is not None:
            scores[(r["date"], r["home"], r["away"])] = (r["hg"], r["ag"])
    try:
        for g in live_games()[0]:
            if g["state"] == "post" and g["score"]["home"] is not None and g.get("kickoff") \
                    and (comp_mod.is_pl() or (g.get("period") or 0) <= 2):  # UCL: 90-minute scores only
                scores[(g["kickoff"][:10], g["home"], g["away"])] = (g["score"]["home"], g["score"]["away"])
    except Exception:  # noqa: BLE001
        pass
    by_teams = {(h, a): (d, sc) for (d, h, a), sc in scores.items()}
    out = []
    for l in req.legs:
        sc = scores.get((l.date, l.home, l.away))
        if sc is None and (l.home, l.away) in by_teams and by_teams[(l.home, l.away)][0] >= l.date:
            sc = by_teams[(l.home, l.away)][1]  # moved to another date
        if sc is None or not valid(l.market, l.selection):
            out.append({"status": "pending"})
            continue
        out.append({"status": "won" if PRED[l.market][l.selection](*sc) else "lost", "score": f"{sc[0]}-{sc[1]}"})
    return {"results": out}


class AutoReq(BaseModel):
    target_odds: float = 3.0
    legs: int = 2
    days: int = 10
    fixtures: list[str] = []
    groups: list[str] = []
    min_prob: float = 0.0
    rules_only: bool = False
    tiers: list[str] = []           # only legs a rule of these kinds backs, e.g. ["banker"]
    drop_families: list[str] = []   # markets Andre has dropped (from My plan)


@app.post("/api/slip/auto")
def slip_auto(req: AutoReq):
    """Build a slip near the target odds from the legs the model rates best.

    One leg per match (so legs stay independent), each priced near the target's
    per-leg share, preferring value and model confidence.
    """
    k = max(1, min(req.legs, 10))
    per_leg = max(1.05, req.target_odds) ** (1 / k)
    fams = [f for f in FAMILIES if (not req.groups or f["group"] in req.groups) and f["family"] not in req.drop_families]
    best_per_fixture = []
    for f in upcoming(req.days):
        if req.fixtures and f["id"] not in req.fixtures:
            continue
        core = match_core(f["id"])
        cands = []
        for fam in fams:
            for line in fam["lines"] or [None]:
                mk = fam["market"](line)
                for opt in fam["options"]:
                    best = core["odds"]["best"].get(mk, {}).get(opt)
                    if not best and core["odds"].get("source") == "none":  # no odds (UCL): the model's fair price
                        pf = core["probs"][mk][opt]
                        best = {"book": None, "price": round(1 / pf, 2)} if pf > 0.005 else None
                    # bankers are often short prices, so let them through when asked for
                    if not best or best["price"] < (1.01 if req.tiers else 1.15):
                        continue
                    p = core["probs"][mk][opt]
                    if p < req.min_prob:
                        continue
                    tags = rules_mod.annotate(core["rules"], mk, opt)
                    if any(t["against"] for t in tags):   # coin flips and "leave off" picks stay off
                        continue
                    support = max([{"banker": 3, "star": 2, "rule": 1, "watch": 0.5}.get(t["tier"], 0)
                                   for t in tags if t["id"] != "rule_safe_under"] or [0])
                    if req.rules_only and not support:
                        continue
                    if req.tiers and not any(t["tier"] in req.tiers and t["id"] != "rule_safe_under" for t in tags):
                        continue
                    edge = 100 * (p - 1 / best["price"])
                    fit = abs(math.log(best["price"]) - math.log(per_leg))
                    cands.append((edge * 0.6 + p * 4 - fit * 10 + support * 1.5, mk, opt, best))
        if cands:
            best_per_fixture.append((f, cands))
    if not best_per_fixture:
        raise HTTPException(404, "No legs match those filters" + (
            " (no bankers on the upcoming games)" if req.tiers == ["banker"] else
            " (no rules fire on the upcoming games)" if req.rules_only or req.tiers else ""))
    # greedy pick, best fixtures first, nudging away from repeating the same market type
    best_per_fixture.sort(key=lambda x: -max(c[0] for c in x[1]))
    used: dict[str, int] = {}
    family = lambda mk: mk.rsplit("_", 1)[0] if mk[-1].isdigit() else mk
    chosen = []
    for f, cands in best_per_fixture[: k * 3]:
        c = max(cands, key=lambda c: c[0] - 2.0 * used.get(family(c[1]), 0))
        chosen.append((c[0] - 2.0 * used.get(family(c[1]), 0), f, c))
        used[family(c[1])] = used.get(family(c[1]), 0) + 1
    chosen = [(f, c) for _, f, c in sorted(chosen, key=lambda x: -x[0])[:k]]
    slip = Slip(legs=[Leg(fixture_id=f["id"], market=c[1], selection=c[2], bookmaker=c[3]["book"]) for f, c in chosen])
    return JSONResponse(price_slip(slip))


# ---------------------------------------------------------------- rules
@app.get("/api/rules")
def rules_page(days: int = 10):
    """Every rule with its test, both records, and the upcoming games it fires on."""
    e = engine()
    bt = e.effects or {}
    firing = {r["id"]: [] for r in rules_mod.RULES}
    for f in upcoming(days):
        core = match_core(f["id"])
        for r in rules_view(core):
            firing[r["id"]].append({"fixture": fixture_meta(f), "text": r["text"], "picks": r["picks"], "avoid": r["avoid"]})
    out = []
    for r in rules_mod.RULES:
        rec = bt.get("rules", {}).get(r["id"], {})
        out.append({**r, "label": rules_mod.TIER_INFO[r["tier"]][0],
                    "backtest": rec, "baseline": {k: bt.get("baseline", {}).get(k) for k in list(rec.get("picks", {})) + list(rec.get("avoid", {}))},
                    "upcoming": firing.get(r["id"], [])})
    return JSONResponse({"rules": out, "seasons": bt.get("seasons"), "thresholds": rules_mod.thresholds(),
                         "effects": {"momentum": bt.get("momentum"), "rest": bt.get("rest")}})


# ---------------------------------------------------------------- teams
@app.get("/api/teams")
def teams():
    e = engine()
    out = []
    for t in e.teams_in(CURRENT_SEASON):
        style, traits, _ = e.current_style(t)
        cur = e.ts.get((t, CURRENT_SEASON))
        out.append({**team_meta(t), "style": style, "traits": traits, "tier": e.tiers[e.current_tier(t)],
                    "rating": {"attack": round(e.att.get(t, 0.8), 2), "defence": round(e.dfn.get(t, 1.2), 2)},
                    "points": cur.pts if cur else 0, "played": cur.played if cur else 0,
                    "gd": (cur.gf - cur.ga) if cur else 0})
    out.sort(key=lambda x: (-x["points"], -x["gd"], x["name"]))
    return out


@app.get("/api/styles")
def styles():
    return [{"style": k, "description": v} for k, v in STYLE_INFO.items()]


def _synopses() -> dict:
    if SYN_PATH.exists():
        return json.loads(SYN_PATH.read_text(encoding="utf-8"))
    return {}


@app.get("/api/teams/{name}")
def team(name: str, refresh: bool = False):
    e = engine()
    if name not in e.teams_in(CURRENT_SEASON) and not any(t == name for t, _ in e.ts):
        raise HTTPException(404, "Team not found")
    prof = e.team_profile(name)
    cache = _synopses()
    key = f"{name}|{e.today.isoformat()}|{agents.enabled()}"
    cname = name if comp_mod.is_pl() else f"UCL:{name}"  # a club's Champions League profile is a different one
    if refresh or cache.get(cname, {}).get("key") != key:
        syn = agents.profile_team(prof)
        if syn.get("source") == "claude" or cname not in cache or refresh:
            cache[cname] = {"key": key, "synopsis": syn}
            SYN_PATH.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        else:
            cache[cname]["synopsis"] = syn
    prof["synopsis"] = cache[cname]["synopsis"]
    return prof


# ---------------------------------------------------------------- web version of the app
# The web build of the phone app (mobile/ -> npx expo export --platform web) lives in backend/web.
# Registered last so every /api route above wins.
from pathlib import Path as _Path  # noqa: E402

from fastapi.responses import FileResponse  # noqa: E402

WEB = _Path(os.environ.get("WEB_DIR", str(_Path(__file__).resolve().parent.parent / "web"))).resolve()
# Expo puts a content fingerprint in every bundle/asset name (entry-<32 hex>.js), so a changed file always
# gets a new name: the phone can keep these for a year and never download them again until the next deploy.
_FINGERPRINT = re.compile(r"[.-][0-9a-f]{32}\.[a-z0-9]+$")
_IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}


@app.get("/{path:path}", include_in_schema=False)
def web_app(path: str):
    if path.startswith("api/") or not (WEB / "index.html").exists():
        raise HTTPException(404, "Not found")
    f = (WEB / path).resolve()
    if path and f.is_file() and f.is_relative_to(WEB):
        return FileResponse(f, headers=_IMMUTABLE if _FINGERPRINT.search(f.name) else None)
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
