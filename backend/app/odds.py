"""Bookmaker odds.

With ODDS_API_KEY set, prices come from The Odds API (the-odds-api.com, UK region).
Without it, the app shows clearly labelled DEMO odds generated from the model
plus a typical bookmaker margin, so every screen still works.
"""
from __future__ import annotations

import hashlib
import os
import random
import threading
import time
from datetime import datetime, timezone

import httpx

from . import net
from .teams import canon

API = "https://api.the-odds-api.com/v4"
SPORT = "soccer_epl"

DEMO_BOOKS = [
    ("bet365", "bet365", 0.055),
    ("skybet", "Sky Bet", 0.065),
    ("paddypower", "Paddy Power", 0.06),
    ("williamhill", "William Hill", 0.06),
    ("betfair_sb_uk", "Betfair Sportsbook", 0.058),
    ("ladbrokes_uk", "Ladbrokes", 0.068),
    ("unibet_uk", "Unibet", 0.05),
    ("betfred_uk", "Betfred", 0.07),
]

_cache: dict[str, tuple[float, object]] = {}
quota: dict = {"remaining": None, "used": None, "last_call": None}

# markets requested per event from The Odds API (each costs quota). If the provider
# rejects one, we fall back to the smaller set.
EXTRA_MARKETS = ["btts,double_chance,alternate_totals,team_totals", "btts,double_chance"]

_lock = threading.Lock()
# how long prices are kept before asking The Odds API again (each ask costs quota). Defaults are unchanged;
# set ODDS_TTL / ODDS_EXTRA_TTL (seconds) on Render to make the free 500 credits a month last longer.
EVENTS_TTL = int(os.environ.get("ODDS_TTL", "900"))
EXTRA_TTL = int(os.environ.get("ODDS_EXTRA_TTL", "1800"))
FAIL_TTL = 300  # after an error, wait 5 minutes before asking The Odds API again


def _cached(key: str, ttl: float, fn):
    hit = _cache.get(key)
    if hit and not isinstance(hit[1], Exception) and time.time() - hit[0] < ttl:
        return hit[1]
    if hit and isinstance(hit[1], Exception) and time.time() - hit[0] < FAIL_TTL:
        raise hit[1]
    with _lock:  # several screens asking at once pay for one API call, not one each
        hit = _cache.get(key)
        if hit and not isinstance(hit[1], Exception) and time.time() - hit[0] < ttl:
            return hit[1]
        try:
            val = fn()
        except Exception as e:  # a rejected key or used-up quota: don't ask again for every match on the page
            _cache[key] = (time.time(), e)
            raise
        _cache[key] = (time.time(), val)
        return val


def api_key() -> str | None:
    return os.environ.get("ODDS_API_KEY") or None


# ---------------------------------------------------------------- live (The Odds API)
def _track(r: httpx.Response) -> None:
    quota["remaining"] = r.headers.get("x-requests-remaining", quota["remaining"])
    quota["used"] = r.headers.get("x-requests-used", quota["used"])
    quota["last_call"] = datetime.now(timezone.utc).isoformat(timespec="seconds")


def _live_events() -> list[dict]:
    def load():
        r = net.get(f"{API}/sports/{SPORT}/odds", params={
            "apiKey": api_key(), "regions": "uk", "markets": "h2h,totals", "oddsFormat": "decimal",
        }, timeout=20)
        _track(r)
        if r.status_code == 401:
            raise RuntimeError("The Odds API rejected the key (check ODDS_API_KEY)")
        if r.status_code == 429:
            raise RuntimeError("The Odds API quota is used up for this month")
        r.raise_for_status()
        return r.json()
    return _cached("events", EVENTS_TTL, load)


def _live_event_extra(event_id: str) -> list[dict]:
    def load():
        for markets in EXTRA_MARKETS:
            r = net.get(f"{API}/sports/{SPORT}/events/{event_id}/odds", params={
                "apiKey": api_key(), "regions": "uk", "markets": markets, "oddsFormat": "decimal",
            }, timeout=20)
            _track(r)
            if r.status_code == 200:
                return r.json().get("bookmakers", [])
        return []
    return _cached(f"extra:{event_id}", EXTRA_TTL, load)


def clear_cache() -> None:
    _cache.clear()


def _normalise(bookmakers: list[dict], home: str, away: str, out: dict) -> None:
    for b in bookmakers:
        bk = b["key"]
        out["books"].setdefault(bk, b.get("title", bk))
        for mk in b.get("markets", []):
            for o in mk.get("outcomes", []):
                name, price = o.get("name"), o.get("price")
                if mk["key"] == "h2h":
                    sel = "home" if canon(name) == home else ("away" if canon(name) == away else "draw")
                    out["markets"].setdefault("1x2", {}).setdefault(sel, {})[bk] = price
                elif mk["key"] in ("totals", "alternate_totals") and o.get("point") is not None:
                    out["markets"].setdefault(f"total_{o['point']}", {}).setdefault(name.lower(), {})[bk] = price
                elif mk["key"] == "team_totals" and o.get("point") is not None and o.get("description"):
                    side = "home" if canon(o["description"]) == home else ("away" if canon(o["description"]) == away else None)
                    if side and o["point"] in (0.5, 1.5, 2.5):
                        out["markets"].setdefault(f"{side}_goals_{o['point']}", {}).setdefault(name.lower(), {})[bk] = price
                elif mk["key"] == "btts":
                    out["markets"].setdefault("btts", {}).setdefault(name.lower(), {})[bk] = price
                elif mk["key"] == "double_chance":
                    n = name.lower()
                    hn, an = home.lower(), away.lower()
                    if "draw" in n and (hn in n or canon(name.split(" or ")[0]) == home):
                        sel = "home_draw"
                    elif "draw" in n:
                        sel = "draw_away"
                    else:
                        sel = "home_away"
                    out["markets"].setdefault("double_chance", {}).setdefault(sel, {})[bk] = price


def live_odds(home: str, away: str, date: str, extras: bool = False) -> dict | None:
    try:
        events = _live_events()
    except Exception as e:
        return {"error": str(e)}
    for ev in events:
        if canon(ev["home_team"]) == home and canon(ev["away_team"]) == away and ev["commence_time"][:10] == date:
            out = {"source": "live", "provider": "The Odds API", "books": {}, "markets": {},
                   "updated": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            _normalise(ev.get("bookmakers", []), home, away, out)
            if extras:  # per-event markets cost quota, so only for matches someone opens
                _normalise(_live_event_extra(ev["id"]), home, away, out)
            out["extras"] = extras
            return out
    return None


# ---------------------------------------------------------------- demo
def _price(p: float, margin: float, rng: random.Random) -> float:
    p = max(0.01, min(0.97, p * (1 + margin) * rng.uniform(0.97, 1.03)))
    d = 1 / p
    step = 0.01 if d < 2 else (0.05 if d < 4 else (0.1 if d < 10 else 0.5))
    return round(max(1.01, round(d / step) * step), 2)


def demo_odds(fixture_id: str, probs: dict) -> dict:
    out = {"source": "demo", "provider": "Demo prices (model + typical margin)", "books": {}, "markets": {},
           "updated": None}
    wanted = [k for k in probs if k != "correct_score"]
    for key, title, margin in DEMO_BOOKS:
        out["books"][key] = title
        for mk in wanted:
            for sel, p in probs[mk].items():
                seed = int(hashlib.md5(f"{fixture_id}|{key}|{mk}|{sel}".encode()).hexdigest()[:8], 16)
                m = margin
                out["markets"].setdefault(mk, {}).setdefault(sel, {})[key] = _price(p, m, random.Random(seed))
    return out


NO_ODDS_NOTE = "No bookmaker prices for Champions League games: the free Odds API plan is kept for the Premier League."


def no_odds() -> dict:
    """Champions League on the free plan: no prices at all (not even demo ones), and no API call."""
    return {"source": "none", "provider": "No odds (Champions League, free plan)", "books": [], "markets": {},
            "best": {}, "note": NO_ODDS_NOTE}


def get_odds(fixture: dict, probs: dict, extras: bool = False) -> dict:
    if str(fixture.get("id", "")).startswith("UCL-"):
        return no_odds()
    if api_key():
        live = live_odds(fixture["home"], fixture["away"], fixture["date"], extras)
        if live and "error" not in live and live["markets"]:
            live["markets"] = {k: v for k, v in live["markets"].items() if k in probs}
            return with_best(live)
        demo = demo_odds(fixture["id"], probs)
        demo["note"] = (live or {}).get("error") or "No live prices for this match yet, showing demo prices."
        return with_best(demo)
    return with_best(demo_odds(fixture["id"], probs))


def with_best(odds: dict) -> dict:
    best = {}
    for mk, sels in odds["markets"].items():
        for sel, books in sels.items():
            if books:
                bk = max(books, key=books.get)
                best.setdefault(mk, {})[sel] = {"book": bk, "title": odds["books"].get(bk, bk), "price": books[bk]}
    odds["best"] = best
    odds["books"] = [{"key": k, "title": v} for k, v in odds["books"].items()]
    return odds
