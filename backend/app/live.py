"""Live games: scores, events and stats, plus the model's in-play chances.

Sources (both free):
  * ESPN's public soccer feed (no key). Scores, goals, cards, subs, team stats,
    line-ups. Unofficial, so it can change without notice.
  * football-data.org (free key FOOTBALL_DATA_KEY). Scores only; used when ESPN
    fails or returns nothing.

The same feeds also give this season's finished results, which keep the model
up to date (openfootball's scores lag).
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from . import comp as comp_mod
from . import net
from .engine import PRED
from .teams import canon

DATA = Path(__file__).resolve().parent.parent / "data"
RESULTS_PATH = DATA / "raw" / "live_results.json"

ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1"
ESPN_ROOT = "https://site.api.espn.com/apis/site/v2/sports/soccer"
UCL_RESULTS_PATH = DATA / "ucl" / "raw" / "live_results.json"
FD = "https://api.football-data.org/v4"
UA = {"User-Agent": "pl-edge/1.0"}

LIVE_TTL = 30          # seconds between refreshes while a game is on
IDLE_TTL = 600         # seconds between refreshes when nothing is on
RESULTS_MAX_AGE = 6 * 3600

_cache: dict[str, tuple[float, object]] = {}
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
health: dict = {"source": None, "error": None, "updated": None}


def fd_key() -> str | None:
    return os.environ.get("FOOTBALL_DATA_KEY") or None


def espn_enabled() -> bool:
    return os.environ.get("ESPN_LIVE", "1") != "0"


def _cached(key: str, ttl: float, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    with _locks_guard:
        lock = _locks.setdefault(key, threading.Lock())
    with lock:  # one fetch per feed at a time; requests arriving meanwhile reuse its result
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        val = fn()
        _cache[key] = (time.time(), val)
        return val


def clear_cache() -> None:
    _cache.clear()


# ---------------------------------------------------------------- parsing helpers
def _int(v) -> int | None:
    try:
        return int(float(str(v).replace("%", "")))
    except (TypeError, ValueError):
        return None


def parse_minute(text: str | None) -> tuple[int | None, int]:
    """"67'" -> (67, 0); "45'+2'" -> (45, 2); "90+4'" -> (90, 4)."""
    if not text:
        return None, 0
    m = re.match(r"\s*(\d+)\D*?(?:\+\s*(\d+))?", str(text))
    if not m:
        return None, 0
    return int(m.group(1)), int(m.group(2) or 0)


EVENT_TYPES = [
    ("own goal", "own_goal"), ("penalty - missed", "pen_miss"), ("penalty - saved", "pen_miss"),
    ("penalty", "penalty"), ("goal", "goal"), ("red card", "red"), ("yellow card", "yellow"),
    ("substitution", "sub"), ("var", "var"),
]


def _etype(text: str) -> str:
    t = (text or "").lower()
    for k, v in EVENT_TYPES:
        if k in t:
            return v
    return "other"


ESPN_STATS = {
    "possessionPct": "possession", "totalShots": "shots", "shotsOnTarget": "shots_on_target",
    "wonCorners": "corners", "foulsCommitted": "fouls", "yellowCards": "yellow", "redCards": "red",
    "saves": "saves", "offsides": "offsides", "accuratePasses": "passes_accurate", "totalPasses": "passes",
}


def _stats(items: list | None) -> dict:
    out = {}
    for s in items or []:
        k = ESPN_STATS.get(s.get("name"))
        if k:
            v = _int(s.get("displayValue", s.get("value")))
            if v is not None:
                out[k] = v
    return out


# ---------------------------------------------------------------- ESPN
def _espn_get(path: str, **params) -> dict:
    base = ESPN if comp_mod.is_pl() else f"{ESPN_ROOT}/{comp_mod.cfg()['espn']}"
    r = net.get(f"{base}/{path}", params=params, headers=UA, timeout=15)
    r.raise_for_status()
    return r.json()


def _espn_state(st: dict) -> str:
    t = st.get("type", {})
    name = (t.get("name") or "").upper()
    if "HALFTIME" in name:
        return "ht"
    if "POSTPONED" in name or "CANCELED" in name or "ABANDONED" in name:
        return "off"
    return {"pre": "pre", "in": "in", "post": "post"}.get(t.get("state"), "pre")


def espn_game(ev: dict) -> dict:
    comp = (ev.get("competitions") or [{}])[0]
    st = ev.get("status") or comp.get("status") or {}
    sides = {c.get("homeAway"): c for c in comp.get("competitors", [])}
    h, a = sides.get("home", {}), sides.get("away", {})
    hname, aname = canon(h.get("team", {}).get("displayName", "")), canon(a.get("team", {}).get("displayName", ""))
    team_side = {h.get("team", {}).get("id"): "home", a.get("team", {}).get("id"): "away"}
    events = []
    for d in comp.get("details", []):
        typ = _etype(d.get("type", {}).get("text", ""))
        if d.get("ownGoal"):
            typ = "own_goal"
        elif d.get("penaltyKick") and d.get("scoringPlay"):
            typ = "penalty"
        elif d.get("redCard"):
            typ = "red"
        elif d.get("yellowCard") and typ == "other":
            typ = "yellow"
        mt = d.get("clock", {}).get("displayValue")
        mn, add = parse_minute(mt)
        who = d.get("athletesInvolved") or []
        events.append({"minute": mn, "added": add, "clock": mt, "type": typ,
                       "side": team_side.get(d.get("team", {}).get("id")),
                       "player": who[0].get("displayName") if who else None, "text": d.get("type", {}).get("text")})
    minute, added = parse_minute(st.get("displayClock"))
    if minute is None and st.get("clock"):
        minute = int(float(st["clock"]) // 60)
    lines = lambda c: [_int(x.get("value")) for x in c.get("linescores", [])]  # noqa: E731
    lh, la = lines(h), lines(a)
    g = {
        "source": "espn", "source_id": str(ev.get("id")), "kickoff": ev.get("date"),
        "home": hname, "away": aname, "state": _espn_state(st),
        "period": st.get("period"), "minute": minute, "added": added,
        "clock": st.get("type", {}).get("shortDetail") or st.get("displayClock"),
        "score": {"home": _int(h.get("score")), "away": _int(a.get("score"))},
        "ht": {"home": lh[0], "away": la[0]} if lh and la and lh[0] is not None else None,
        "events": events,
        "stats": {"home": _stats(h.get("statistics")), "away": _stats(a.get("statistics"))},
    }
    return _finish(g)


def _finish(g: dict) -> dict:
    """Fill red-card counts from events when the stats don't carry them."""
    for side in ("home", "away"):
        s = g["stats"].setdefault(side, {})
        if "red" not in s:
            s["red"] = sum(1 for e in g["events"] if e["type"] == "red" and e["side"] == side)
        if "yellow" not in s and g["events"]:
            s["yellow"] = sum(1 for e in g["events"] if e["type"] == "yellow" and e["side"] == side)
    g["reds"] = {"home": g["stats"]["home"].get("red", 0), "away": g["stats"]["away"].get("red", 0)}
    return g


def espn_scoreboard(d1: date, d2: date | None = None) -> list[dict]:
    dates = d1.strftime("%Y%m%d") + (f"-{d2.strftime('%Y%m%d')}" if d2 else "")
    try:
        data = _espn_get("scoreboard", dates=dates, limit=500)
    except httpx.HTTPStatusError as ex:
        # ESPN has started refusing date ranges (400): ask day by day (short spans) or month by month instead
        if not d2 or ex.response.status_code != 400:
            raise
        return _espn_scoreboard_split(d1, d2)
    return [espn_game(ev) for ev in data.get("events", [])]


def _espn_scoreboard_split(d1: date, d2: date) -> list[dict]:
    if (d2 - d1).days <= 7:
        keys = [(d1 + timedelta(days=i)).strftime("%Y%m%d") for i in range((d2 - d1).days + 1)]
    else:
        keys, y, m = [], d1.year, d1.month
        while (y, m) <= (d2.year, d2.month):
            keys.append(f"{y}{m:02d}")
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    seen, out = set(), []
    for k in keys:
        for ev in _espn_get("scoreboard", dates=k, limit=500).get("events", []):
            if ev.get("id") in seen:
                continue
            seen.add(ev.get("id"))
            g = espn_game(ev)
            ko = (g.get("kickoff") or "")[:10]
            if not ko or d1.isoformat() <= ko <= (d2 + timedelta(days=1)).isoformat():
                out.append(g)
    return out


def espn_summary(event_id: str) -> dict:
    """Detailed stats, key events and line-ups for one game."""
    data = _espn_get("summary", event=event_id)
    out: dict = {"stats": {}, "events": [], "lineups": {}}
    header = (data.get("header", {}).get("competitions") or [{}])[0]
    side_of = {}
    for c in header.get("competitors", []):
        side_of[c.get("team", {}).get("displayName")] = c.get("homeAway")
        side_of[c.get("team", {}).get("id")] = c.get("homeAway")
    for t in data.get("boxscore", {}).get("teams", []):
        side = t.get("homeAway") or side_of.get(t.get("team", {}).get("id")) or side_of.get(t.get("team", {}).get("displayName"))
        if side:
            out["stats"][side] = _stats(t.get("statistics"))
    for k in data.get("keyEvents", []) or []:
        typ = _etype(k.get("type", {}).get("text", ""))
        if typ == "other" and not k.get("scoringPlay"):
            continue
        if typ == "other":
            typ = "goal"
        mt = k.get("clock", {}).get("displayValue")
        mn, add = parse_minute(mt)
        team = k.get("team", {})
        ps = k.get("participants") or []
        out["events"].append({
            "minute": mn, "added": add, "clock": mt, "type": typ,
            "side": side_of.get(team.get("id")) or side_of.get(team.get("displayName")),
            "player": ps[0].get("athlete", {}).get("displayName") if ps else None, "text": k.get("text"),
        })
    for r in data.get("rosters", []) or []:
        side = r.get("homeAway") or side_of.get(r.get("team", {}).get("id")) or side_of.get(r.get("team", {}).get("displayName"))
        if not side:
            continue
        starters = [{"name": p.get("athlete", {}).get("displayName"), "pos": p.get("position", {}).get("abbreviation"),
                     "number": p.get("jersey")} for p in r.get("roster", []) if p.get("starter")]
        out["lineups"][side] = {"formation": r.get("formation"), "starters": starters}
    return out


# ---------------------------------------------------------------- football-data.org
FD_STATE = {"IN_PLAY": "in", "PAUSED": "ht", "FINISHED": "post", "POSTPONED": "off", "SUSPENDED": "off",
            "CANCELLED": "off", "AWARDED": "post"}


def _fd_get(path: str, **params) -> dict:
    r = net.get(f"{FD}/{path}", params=params, headers={"X-Auth-Token": fd_key() or "", **UA}, timeout=15)
    if r.status_code in (401, 403):
        raise RuntimeError("football-data.org rejected the key (check FOOTBALL_DATA_KEY in backend/.env)")
    if r.status_code == 429:
        raise RuntimeError("football-data.org rate limit hit (free plan: 10 requests a minute)")
    r.raise_for_status()
    return r.json()


def fd_game(m: dict) -> dict:
    sc = m.get("score", {})
    ft, ht = sc.get("fullTime") or {}, sc.get("halfTime") or {}
    minute = _int(m.get("minute"))
    g = {
        "source": "football-data", "source_id": str(m.get("id")), "kickoff": m.get("utcDate"),
        "home": canon(m.get("homeTeam", {}).get("name", "")), "away": canon(m.get("awayTeam", {}).get("name", "")),
        "state": FD_STATE.get(m.get("status"), "pre"), "period": None,
        "minute": minute, "added": _int(m.get("injuryTime")) or 0,
        "clock": f"{minute}'" if minute else None,
        "score": {"home": ft.get("home"), "away": ft.get("away")},
        "ht": {"home": ht["home"], "away": ht["away"]} if ht.get("home") is not None else None,
        "events": [], "stats": {"home": {}, "away": {}},
    }
    if g["state"] == "in" and minute and minute > 45:
        g["period"] = 2
    elif g["state"] == "in":
        g["period"] = 1
    if g["state"] in ("in", "ht") and g["score"]["home"] is None:
        g["score"] = {"home": 0, "away": 0}
    return _finish(g)


def fd_matches(d1: date, d2: date) -> list[dict]:
    data = _fd_get(f"competitions/{comp_mod.cfg()['fd']}/matches", dateFrom=d1.isoformat(), dateTo=d2.isoformat())
    return [fd_game(m) for m in data.get("matches", [])]


# ---------------------------------------------------------------- feed with fallback
def games(d1: date, d2: date | None = None) -> list[dict]:
    """Games between two dates from ESPN, falling back to football-data.org."""
    errors = []
    if espn_enabled():
        try:
            out = espn_scoreboard(d1, d2)
            if out:
                health.update(source="espn", error=None, updated=datetime.now(timezone.utc).isoformat())
                return out
        except Exception as e:  # noqa: BLE001
            errors.append(f"ESPN: {e}")
    if fd_key():
        try:
            out = fd_matches(d1, d2 or d1)
            health.update(source="football-data", error=None, updated=datetime.now(timezone.utc).isoformat())
            return out
        except Exception as e:  # noqa: BLE001
            errors.append(f"football-data.org: {e}")
    health.update(error="; ".join(errors) or None, source=None if errors else health.get("source"))
    return []


def is_on(g: dict) -> bool:
    return g["state"] in ("in", "ht")


def todays_games(today: date) -> tuple[list[dict], int]:
    """Today's games (cached) and how long the app should wait before asking again."""
    key = f"day:{today.isoformat()}" if comp_mod.is_pl() else f"{comp_mod.current()}:day:{today.isoformat()}"
    hit = _cache.get(key)
    ttl = LIVE_TTL if hit and any(is_on(g) for g in hit[1]) else _idle_ttl(hit[1] if hit else [])
    out = _cached(key, ttl, lambda: games(today - timedelta(days=0), today + timedelta(days=1)))
    poll = LIVE_TTL if any(is_on(g) for g in out) else _idle_ttl(out)
    return out, poll


def _idle_ttl(gs: list[dict]) -> int:
    """Wait until the next kick-off (but no more than IDLE_TTL)."""
    now = datetime.now(timezone.utc)
    soon = []
    for g in gs:
        if g["state"] == "pre" and g.get("kickoff"):
            try:
                k = datetime.fromisoformat(g["kickoff"].replace("Z", "+00:00"))
                soon.append((k - now).total_seconds())
            except ValueError:
                pass
    nxt = min([s for s in soon if s > -600], default=IDLE_TTL)
    return int(max(LIVE_TTL, min(IDLE_TTL, nxt)))


def summary(g: dict) -> dict | None:
    if g["source"] != "espn":
        return None
    ttl = LIVE_TTL if is_on(g) else 3600
    try:
        return _cached(f"sum:{g['source_id']}", ttl, lambda: espn_summary(g["source_id"]))
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- results sync
def sync_results(season_start: date, today: date, force: bool = False) -> int | None:
    """Pull this season's finished games into data/raw/live_results.json.

    Returns the number of results, or None when nothing was fetched.
    """
    if not force and RESULTS_PATH.exists() and time.time() - RESULTS_PATH.stat().st_mtime < RESULTS_MAX_AGE:
        return None
    gs = games(season_start, today)
    done = [result_row(g) for g in gs if g["state"] == "post" and g["score"]["home"] is not None]
    done = [r for r in done if r]
    if not done:
        return None
    save_results(done)
    return len(done)


def result_row(g: dict) -> dict | None:
    if not g["home"] or not g["away"] or not g.get("kickoff"):
        return None
    k = datetime.fromisoformat(g["kickoff"].replace("Z", "+00:00"))
    uk = k + timedelta(hours=1 if 3 < k.month < 11 else 0)  # rough UK local date
    r = {"date": uk.date().isoformat(), "home": g["home"], "away": g["away"],
         "hg": g["score"]["home"], "ag": g["score"]["away"]}
    if g.get("ht"):
        r["hthg"], r["htag"] = g["ht"]["home"], g["ht"]["away"]
    sh, sa = g["stats"]["home"], g["stats"]["away"]
    cols = {"shots": ("hs", "as"), "shots_on_target": ("hst", "ast"), "corners": ("hc", "ac"),
            "fouls": ("hf", "af"), "yellow": ("hy", "ay"), "red": ("hr", "ar")}
    for k2, (ch, ca) in cols.items():
        if k2 in sh and k2 in sa:
            r[ch], r[ca] = sh[k2], sa[k2]
    r.setdefault("hr", 0)
    r.setdefault("ar", 0)
    r["has_stats"] = all(c in r for c in ("hs", "as", "hst", "ast", "hc", "ac", "hf", "af", "hy", "ay"))
    return r


def _results_path():
    return RESULTS_PATH if comp_mod.is_pl() else UCL_RESULTS_PATH


def load_results() -> list[dict]:
    path = _results_path()
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return []
    return []


def save_results(rows: list[dict]) -> None:
    merged = {(r["home"], r["away"]): r for r in load_results()}
    for r in rows:
        merged[(r["home"], r["away"])] = r
    path = _results_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(merged.values(), key=lambda r: r["date"])), encoding="utf-8")


def add_finished(gs: list[dict]) -> bool:
    """Record games that just finished. True when something new was added."""
    known = {(r["home"], r["away"]) for r in load_results()}
    new = [result_row(g) for g in gs if g["state"] == "post" and (g["home"], g["away"]) not in known
           and g["score"]["home"] is not None
           and (comp_mod.is_pl() or (g.get("period") or 0) <= 2)]  # Champions League: 90-minute scores only
    new = [r for r in new if r]
    if new:
        save_results(new)
    return bool(new)


# ---------------------------------------------------------------- in-play model
# Share of a match's goals scored in each spell (later spells include stoppage time).
# Late goals are more common, so the clock doesn't run down evenly.
SPELLS = [(0, 15, .145), (15, 30, .155), (30, 48, .170), (45, 60, .160), (60, 75, .170), (75, 97, .200)]
SOT_PER_GOAL = 3.2   # league average shots on target per goal


def remaining_share(g: dict) -> float:
    """Share of the match's expected goals still to come."""
    st = g["state"]
    if st == "pre":
        return 1.0
    if st == "post":
        return 0.0
    if st == "ht":
        return sum(s for *_, s in SPELLS[3:])
    minute, added = g.get("minute") or 0, g.get("added") or 0
    period = g.get("period") or (2 if minute > 45 else 1)
    pos = minute + added
    spells = SPELLS[:3] if period == 1 else SPELLS[3:]
    if period == 1:
        rest = sum(s for *_, s in SPELLS[3:])
    else:
        rest = 0.0
    left = 0.0
    for a, b, s in spells:
        if pos <= a:
            left += s
        elif pos < b:
            left += s * (b - pos) / (b - a)
    return max(left + rest, 0.004)


def inplay(lam_h: float, lam_a: float, g: dict) -> dict:
    """Chances for the final result, given the score, clock, red cards and live shots."""
    share = remaining_share(g)
    gh, ga = g["score"]["home"] or 0, g["score"]["away"] or 0
    rh, ra = lam_h * share, lam_a * share
    reasons = []
    names = (g.get("home_name") or g["home"], g.get("away_name") or g["away"])

    # red cards: each extra man down cuts that side's rate by a quarter and lifts the other by a quarter
    diff = (g["reds"]["home"] or 0) - (g["reds"]["away"] or 0)
    if diff and share > 0:
        down, up = (0, 1) if diff > 0 else (1, 0)
        k = abs(diff)
        mult = [1.0, 1.0]
        mult[down], mult[up] = 0.75 ** k, 1.25 ** k
        rh, ra = rh * mult[0], ra * mult[1]
        reasons.append(f"{names[down]} {'are down to 10' if k == 1 else f'have {k} fewer players'}: "
                       f"their scoring rate is cut and {names[up]}'s goes up.")

    # game state: the side behind pushes, the side ahead sits a little deeper
    if gh != ga and share > 0:
        trail = 0 if gh < ga else 1
        m = [1.0, 1.0]
        m[trail], m[1 - trail] = 1.08, 0.97
        rh, ra = rh * m[0], ra * m[1]

    # live shots on target vs what the model expected by now (shrunk early on)
    played = 1 - share
    sh, sa = g["stats"]["home"].get("shots_on_target"), g["stats"]["away"].get("shots_on_target")
    if sh is not None and sa is not None and played > 0.15 and share > 0:
        for i, (sot, lam) in enumerate(((sh, lam_h), (sa, lam_a))):
            exp = lam * SOT_PER_GOAL * played
            if exp <= 0:
                continue
            w = played / (played + 0.5)
            mult = min(1.2, max(0.85, 1 + w * 0.35 * (sot / exp - 1)))
            if i == 0:
                rh *= mult
            else:
                ra *= mult
            if abs(mult - 1) >= 0.06:
                reasons.append(f"{names[i]} have {sot} shots on target, "
                               f"{'more' if mult > 1 else 'fewer'} than the {exp:.1f} expected by now.")

    probs = final_markets(gh, ga, rh, ra)
    tot = rh + ra
    p_none = math.exp(-tot)
    nxt = {"home": round(rh / tot * (1 - p_none), 4) if tot else 0.0,
           "away": round(ra / tot * (1 - p_none), 4) if tot else 0.0, "none": round(p_none, 4)}

    if g["state"] in ("in", "ht"):
        lead = ("It is level at" if gh == ga else f"{names[0] if gh > ga else names[1]} lead")
        mins = max(0, 90 - (g.get("minute") or 45)) if g["state"] == "in" else 45
        reasons.insert(0, f"{lead} {gh}-{ga} with about {mins} minutes plus stoppage left "
                          f"({round(share * 100)}% of the match's goals still to come on average).")
    reasons.append(f"Goals expected from here: {names[0]} {rh:.2f}, {names[1]} {ra:.2f}.")
    return {"probs": probs, "next_goal": nxt, "remaining_xg": {"home": round(rh, 2), "away": round(ra, 2)},
            "share_left": round(share, 3), "reasons": reasons, "_rem": (rh, ra)}


def final_markets(gh: int, ga: int, rh: float, ra: float, n: int = 10) -> dict:
    """Probability of every market given the current score and goals still to come."""
    ph = [math.exp(-rh) * rh ** k / math.factorial(k) for k in range(n)]
    pa = [math.exp(-ra) * ra ** k / math.factorial(k) for k in range(n)]
    cells = [(gh + i, ga + j, ph[i] * pa[j]) for i in range(n) for j in range(n)]
    total = sum(p for *_, p in cells)
    out = {}
    for mk, sels in PRED.items():
        out[mk] = {s: round(sum(p for i, j, p in cells if f(i, j)) / total, 4) for s, f in sels.items()}
    return out


def final_joint(gh: int, ga: int, rh: float, ra: float, preds: list, n: int = 10) -> float:
    """Chance that every pick in one game lands, given the score and goals to come."""
    ph = [math.exp(-rh) * rh ** k / math.factorial(k) for k in range(n)]
    pa = [math.exp(-ra) * ra ** k / math.factorial(k) for k in range(n)]
    tot = good = 0.0
    for i in range(n):
        for j in range(n):
            p = ph[i] * pa[j]
            tot += p
            if all(f(gh + i, ga + j) for f in preds):
                good += p
    return good / tot


def settled(market: str, sel: str, g: dict, p_now: float | None) -> str | None:
    """'won' / 'lost' when a leg is already decided, else None."""
    if g["state"] == "post" and g["score"]["home"] is not None:
        return "won" if PRED[market][sel](g["score"]["home"], g["score"]["away"]) else "lost"
    if p_now is not None and g["state"] in ("in", "ht"):
        if p_now >= 0.9999:
            return "won"
        if p_now <= 0.0001:
            return "lost"
    return None


# ---------------------------------------------------------------- cup and European games (for rest days)
OTHER_COMPS = {"uefa.champions": "Champions League", "uefa.europa": "Europa League",
               "uefa.europa.conf": "Conference League", "eng.fa": "FA Cup", "eng.league_cup": "League Cup"}
OTHER_PATH = DATA / "raw" / "other_comps.json"


other_health: dict = {"updated": None, "games": 0, "by_comp": {}, "errors": []}
OTHER_MAX_AGE = 2 * 3600  # European results matter for the weekend, so refresh every 2 hours


def _comp_events(code: str, d1: date, d2: date) -> list[dict]:
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{code}/scoreboard"
    r = net.get(url, params={"dates": d1.strftime("%Y%m%d") + "-" + d2.strftime("%Y%m%d"), "limit": 500},
                  headers=UA, timeout=15)
    r.raise_for_status()
    evs = r.json().get("events", [])
    if evs:
        return evs
    # some competitions ignore date ranges: ask day by day around today instead
    out = []
    d = max(d1, date.today() - timedelta(days=10))
    while d <= min(d2, date.today() + timedelta(days=7)):
        r = net.get(url, params={"dates": d.strftime("%Y%m%d")}, headers=UA, timeout=15)
        if r.status_code == 200:
            out += r.json().get("events", [])
        d += timedelta(days=1)
    return out


def sync_other_comps(today: date, force: bool = False) -> int | None:
    """Fetch cup and European games for 3 weeks either side of today from ESPN (cached 2 hours)."""
    if not espn_enabled():
        other_health["errors"] = ["ESPN feed switched off (ESPN_LIVE=0)"]
        return None
    if not force and OTHER_PATH.exists() and time.time() - OTHER_PATH.stat().st_mtime < OTHER_MAX_AGE:
        return None
    rows, errors, by_comp = [], [], {}
    d1, d2 = today - timedelta(days=21), today + timedelta(days=21)
    seen = set()

    def fetch(code):
        try:
            return _comp_events(code, d1, d2)
        except Exception as e:  # noqa: BLE001
            return e
    # the five competitions are fetched side by side, then read in the usual order (same result as before)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=len(OTHER_COMPS)) as ex:
        fetched = dict(zip(OTHER_COMPS, ex.map(fetch, OTHER_COMPS)))
    for code, name in OTHER_COMPS.items():
        try:
            n = 0
            evs = fetched[code]
            if isinstance(evs, Exception):
                raise evs
            for ev in evs:
                g = espn_game(ev)
                if g.get("kickoff") and g["source_id"] not in seen:
                    seen.add(g["source_id"])
                    n += 1
                    rows.append({"date": g["kickoff"][:10], "home": g["home"], "away": g["away"], "comp": name,
                                 "code": code, "id": g["source_id"], "state": g["state"], "score": g["score"]})
            by_comp[name] = n
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {e.__class__.__name__}")
    other_health.update(updated=datetime.now().isoformat(timespec="minutes"), games=len(rows), by_comp=by_comp,
                        errors=errors)
    if not rows:
        return None
    OTHER_PATH.parent.mkdir(parents=True, exist_ok=True)
    OTHER_PATH.write_text(json.dumps(rows), encoding="utf-8")
    return len(rows)


def load_other_comps() -> dict[str, list[dict]]:
    """team -> [{date, comp}] for cup and European games."""
    if not OTHER_PATH.exists():
        return {}
    try:
        rows = json.loads(OTHER_PATH.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    out: dict[str, list[dict]] = {}
    for r in rows:
        for t, opp, venue in ((r["home"], r["away"], "H"), (r["away"], r["home"], "A")):
            out.setdefault(t, []).append({"date": r["date"], "comp": r["comp"], "opp": opp, "venue": venue,
                                          "code": r.get("code"), "id": r.get("id"), "score": r.get("score")})
    return out
