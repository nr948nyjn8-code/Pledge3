"""Fatigue and rotation from European and cup games.

The model already knows rest days (with a small, backtested nudge). This adds
who actually played: for a team's Champions League, Europa League, Conference
League, FA Cup or League Cup game in the days before a Premier League match, it
reads the line-ups and substitutions (ESPN's free feed) and counts how many of
the team's regulars (60%+ of league starts, from the Fantasy Premier League
feed) played most of the game, and how many were rested.

* Heavy legs: most regulars played 70+ minutes 3 days or fewer before. A small
  extra nudge on top of the model's rest effect (their goals down 3%, the
  opponent's up 2%), and a "rotation risk" list of who may be rested.
* Rotated: the manager rested most regulars midweek, so the first team is fresh.
  This cancels the model's short-rest penalty (+2%).
* A big game 3 days or fewer after the league match is flagged as a rotation
  risk (no number: we can't know who will be rested).

These sizes are estimates, kept small because the backtested rest effect is
small. All of them are in FATIGUE_T.
"""
from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
from datetime import date
from pathlib import Path

from . import net

DATA = Path(__file__).resolve().parent.parent / "data"
CACHE_PATH = DATA / "lineups_cache.json"
SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/soccer/{code}/summary"
UA = {"User-Agent": "Mozilla/5.0 (PL Edge betting helper)"}

FATIGUE_T = {
    "window_before": 4,       # look at cup/European games up to 4 days before the league game
    "short_rest": 3,          # 3 days or fewer = short rest
    "heavy_minutes": 70,      # played 70+ minutes = a full shift
    "rested_minutes": 30,     # under 30 minutes (or unused) = rested
    "heavy_count": 7,         # 7+ regulars on a full shift = heavy legs
    "rotated_count": 3,       # 3 or fewer regulars started = rotated
    "heavy_att": 0.97,        # heavy legs: own goals -3%
    "heavy_def": 1.02,        # ...and the opponent +2%
    "rotated_att": 1.02,      # rotated: fresh first team, cancels the short-rest penalty
    "window_after": 3,        # a big game this soon after = rotation risk
    "travel_att": 0.99,       # away European trip 3 days or fewer before: -1%
    "early_att": 0.99,        # ...and an early kick-off (13:30 or before) on top: another -1%
}
FT = FATIGUE_T

_lock = threading.Lock()
_fail: dict[str, float] = {}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]+", " ", s).strip()


def _minute(text: str | None) -> int | None:
    m = re.match(r"\s*(\d+)", text or "")
    return int(m.group(1)) if m else None


_mem: dict | None = None  # the line-ups cache file, read once and kept in memory


def _load_cache() -> dict:
    global _mem
    if _mem is None:
        data = {}
        if CACHE_PATH.exists():
            try:
                data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            except ValueError:
                data = {}
        _mem = data
    return _mem


def parse_summary(data: dict) -> dict:
    """{'home': [{name, minutes, started, sub_in, sub_out}], 'away': [...]} from an ESPN summary."""
    subs: dict[str, int] = {}
    for k in data.get("keyEvents", []) or []:
        if "substitution" not in (k.get("type", {}).get("text", "") or "").lower():
            continue
        mn = _minute(k.get("clock", {}).get("displayValue"))
        for p in k.get("participants") or []:
            name = _norm(p.get("athlete", {}).get("displayName", ""))
            if name and mn is not None:
                subs.setdefault(name, mn)
    header = (data.get("header", {}).get("competitions") or [{}])[0]
    side_of = {c.get("team", {}).get("id"): c.get("homeAway") for c in header.get("competitors", [])}
    out: dict[str, list[dict]] = {}
    for r in data.get("rosters", []) or []:
        side = r.get("homeAway") or side_of.get(r.get("team", {}).get("id"))
        if not side:
            continue
        players = []
        for p in r.get("roster", []) or []:
            name = p.get("athlete", {}).get("displayName") or ""
            started = bool(p.get("starter"))
            sub_in, sub_out = bool(p.get("subbedIn")), bool(p.get("subbedOut"))
            mn = None
            for play in p.get("plays") or []:
                if play.get("substitution"):
                    mn = _minute(play.get("clock", {}).get("displayValue"))
            if mn is None:
                mn = subs.get(_norm(name))
            if started:
                minutes = (mn if mn is not None else 60) if sub_out else 90
            elif sub_in:
                minutes = 90 - (mn if mn is not None else 65)
            else:
                minutes = 0
            players.append({"name": name, "minutes": max(0, min(90, minutes)), "started": started,
                            "sub_in": sub_in, "sub_out": sub_out})
        out[side] = players
    return out


def lineup(code: str, event_id: str, fetch: bool = True) -> dict | None:
    """Line-ups with minutes for one finished cup/European game (cached on disk for good)."""
    key = f"{code}:{event_id}"
    cache = _load_cache()
    if key in cache:
        return cache[key]
    if not fetch or time.time() - _fail.get(key, 0) < 1800:
        return None
    try:
        r = net.get(SUMMARY.format(code=code), params={"event": event_id}, headers=UA, timeout=12)
        r.raise_for_status()
        parsed = parse_summary(r.json())
    except Exception:  # noqa: BLE001
        _fail[key] = time.time()
        return None
    if not parsed or not any(parsed.values()):
        _fail[key] = time.time()  # not played yet, or no line-ups published
        return None
    with _lock:
        cache = dict(_load_cache())
        cache[key] = parsed
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")
        global _mem
        _mem = cache
    return parsed


def _match_player(name: str, squad: list[dict]) -> dict | None:
    n = _norm(name)
    toks = n.split()
    for p in squad:
        if _norm(p.get("full_name", "")) == n:
            return p
    for p in squad:
        web = _norm(p.get("name", ""))
        if web and (web == n or (toks and web == toks[-1]) or (len(web) > 3 and web in n)):
            return p
    return None


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


EURO = ("Champions League", "Europa League", "Conference League")


def team_load(team: str, match_date: str, extra: list[dict] | None, squad: list[dict] | None,
              fetch: bool = True, match_time: str | None = None) -> dict:
    """Fatigue and rotation picture for one team before one league game."""
    extra = extra or []
    before = sorted((x for x in extra if 0 < _days(x["date"], match_date) <= FT["window_before"]),
                    key=lambda x: x["date"])
    after = sorted((x for x in extra if 0 < _days(match_date, x["date"]) <= FT["window_after"]),
                   key=lambda x: x["date"])
    out = {"team": team, "last": None, "next": None, "level": "none", "att_mult": 1.0, "def_mult": 1.0,
           "heavy": [], "rested": [], "rotation_risk": []}
    past = sorted((x for x in extra if 0 < _days(x["date"], match_date) <= 14), key=lambda x: x["date"])
    soon = sorted((x for x in extra if 0 < _days(match_date, x["date"]) <= 14), key=lambda x: x["date"])
    if past:
        x = past[-1]
        out["recent"] = {"date": x["date"], "comp": x["comp"], "opp": x.get("opp"), "venue": x.get("venue"),
                         "days": _days(x["date"], match_date), "score": x.get("score")}
    if soon:
        x = soon[0]
        out["upcoming"] = {"date": x["date"], "comp": x["comp"], "opp": x.get("opp"), "venue": x.get("venue"),
                           "days": _days(match_date, x["date"])}
    if after:
        n = after[0]
        out["next"] = {"date": n["date"], "comp": n["comp"], "opp": n.get("opp"), "days": _days(match_date, n["date"])}
    if not before:
        return out
    g = before[-1]
    days = _days(g["date"], match_date)
    last = {"date": g["date"], "comp": g["comp"], "opp": g.get("opp"), "venue": g.get("venue"), "days": days,
            "score": g.get("score"), "lineups": False}
    out["last"] = last
    # travel and kick-off timing: an away European trip, then a quick turnaround or an early kick-off
    if g["comp"] in EURO and g.get("venue") == "A" and days <= FT["short_rest"]:
        early = bool(match_time) and match_time <= "13:30"
        out["travel"] = {"text": f"travelled to {g.get('opp')} for {g['comp']} {days} days before"
                                 + (f", then a {match_time} kick-off" if early else ""), "early": early}
        out["att_mult"] = FT["travel_att"] * (FT["early_att"] if early else 1.0)
    lu = lineup(g["code"], g["id"], fetch=fetch) if g.get("code") and g.get("id") else None
    if not lu:
        out["level"] = "unknown"
        return out
    side = "home" if g.get("venue") == "H" else "away"
    players = lu.get(side) or []
    last["lineups"] = True
    regulars = [p for p in (squad or []) if p.get("starts_share", 0) >= 0.6 and p.get("status") not in ("u", "n")]
    played = {}
    for pl in players:
        m = _match_player(pl["name"], squad or []) if squad else None
        played[(m or {}).get("id") or pl["name"]] = {**pl, "fpl": m}
    if regulars:
        heavy, rested = [], []
        for r in regulars:
            pl = played.get(r["id"])
            mins = pl["minutes"] if pl else 0
            if mins >= FT["heavy_minutes"]:
                heavy.append({"player": r["name"], "pos": r["pos"], "minutes": mins})
            elif mins < FT["rested_minutes"] and r.get("status") == "a":
                rested.append({"player": r["name"], "pos": r["pos"], "minutes": mins})
        started_regs = sum(1 for r in regulars if (played.get(r["id"]) or {}).get("started"))
    else:  # no injury feed: judge from the starting XI alone
        heavy = [{"player": p["name"], "pos": "", "minutes": p["minutes"]} for p in players
                 if p["minutes"] >= FT["heavy_minutes"]]
        rested = []
        started_regs = None
    out["heavy"], out["rested"] = heavy, rested
    short = days <= FT["short_rest"]
    if short and len(heavy) >= FT["heavy_count"]:
        out.update(level="heavy", att_mult=out["att_mult"] * FT["heavy_att"], def_mult=FT["heavy_def"])
        out["rotation_risk"] = [h["player"] for h in heavy]
    elif short and started_regs is not None and len(regulars) >= 8 and started_regs <= FT["rotated_count"]:
        out.update(level="rotated", att_mult=out["att_mult"] * FT["rotated_att"])
    else:
        out["level"] = "normal" if short else "rested_enough"
    return out


def warm(extra_by_team: dict[str, list[dict]], teams: set[str], today: date) -> int:
    """Fetch line-ups for the Premier League sides' recent cup/European games (at start-up)."""
    jobs = []
    seen = set()
    for t in teams:
        for x in extra_by_team.get(t, []):
            if x.get("code") and x.get("id") and 0 <= _days(x["date"], today.isoformat()) <= 6:
                key = f"{x['code']}:{x['id']}"
                if key not in seen:
                    seen.add(key)
                    jobs.append((x["code"], x["id"]))
    if not jobs:
        return 0
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as ex:  # fetch the line-ups side by side, not one after another
        return sum(1 for r in ex.map(lambda j: lineup(*j), jobs) if r)
