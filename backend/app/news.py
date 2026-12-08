"""Real-life context: the news a trader would read before betting.

Stats alone miss what happened this week. This module adds it on top of the
model and Andre's rulebook, without replacing either:

* Availability (free, no key): the Fantasy Premier League feed lists every
  player's status (injured, doubtful, suspended), their chance of playing and
  the reason. Each absence is weighed by how much that player matters this
  season (share of the team's expected goal involvements, share of starts).
* Headlines (free, no key): BBC Sport team feeds and Google News, tagged for
  manager changes, injuries, suspensions, returns and off-field trouble.
* Fixture congestion: rest days and cup/European games (from form.rest_info).
* AI news reader (optional, needs ANTHROPIC_API_KEY): Claude searches the web
  for the latest team news on one match and lists what matters.

What it changes:
* Expected goals get a small, capped nudge for missing players (attack down
  for missing scorers/creators, the opponent up for a missing keeper or
  regular defenders). Older absences count less, since recent results already
  reflect them. These sizes are estimates: there is no free history of who was
  missing, so they cannot be backtested like the rest of the model.
* Rules are never switched on or off by news. Each fired rule gets news notes
  that support it or argue against it, and two of Andre's "not automatic yet"
  items fire from news: missing main striker and new-manager lift.

Set NEWS=0 to turn all of it off, NEWS_ADJUST=0 to keep the flags but leave
the model's numbers untouched.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote_plus
from xml.etree import ElementTree

import httpx

from . import fatigue, net
from .teams import canon

DATA = Path(__file__).resolve().parent.parent / "data"
FPL_URL = os.environ.get("FPL_URL", "https://fantasy.premierleague.com/api/bootstrap-static/")
BBC_URL = "https://feeds.bbci.co.uk/sport/football/teams/{slug}/rss.xml"
GNEWS_URL = "https://news.google.com/rss/search?q={q}&hl=en-GB&gl=GB&ceid=GB:en"
UA = {"User-Agent": "Mozilla/5.0 (PL Edge betting helper)"}

# Every size the news layer uses, in one place.
NEWS_T = {
    "replace": 0.5,            # a backup covers about half of a missing player's attacking output
    "att_floor": 0.80,         # missing attackers cut a side's expected goals by 20% at most
    "def_cap": 1.12,           # missing defenders raise the opponent's expected goals by 12% at most
    "gk_out": 0.05,            # first-choice keeper out: opponent +5%
    "def_out": 0.025,          # each regular defender out: +2.5%
    "mid_out": 0.01,           # each regular midfielder out: +1% (their attacking part is in their xGI share)
    "regular": 0.6,            # starts 60%+ of games = a regular
    "key_attack": 0.15,        # 15%+ of the team's goal involvements = a key attacker
    "main_striker": 0.2,       # top expected-goals player with 20%+ of the team's xG
    "stale_days": 21,          # out longer than this: half weight (recent results already show it)
    "very_stale_days": 60,     # out longer than this: quarter weight
    "headline_days": 7,
    "manager_days": 30,        # manager-change headlines this recent count
    "new_manager_days": 42,    # "new-manager lift" window
}
NT = NEWS_T

POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}
POS_NAME = {1: "keeper", 2: "defender", 3: "midfielder", 4: "forward"}

BBC_SLUG = {
    "Arsenal": "arsenal", "Aston Villa": "aston-villa", "Bournemouth": "afc-bournemouth",
    "Brentford": "brentford", "Brighton": "brighton-and-hove-albion", "Burnley": "burnley",
    "Chelsea": "chelsea", "Coventry": "coventry-city", "Crystal Palace": "crystal-palace",
    "Everton": "everton", "Fulham": "fulham", "Hull": "hull-city", "Ipswich": "ipswich-town",
    "Leeds": "leeds-united", "Leicester": "leicester-city", "Liverpool": "liverpool",
    "Luton": "luton-town", "Man City": "manchester-city", "Man United": "manchester-united",
    "Newcastle": "newcastle-united", "Norwich": "norwich-city", "Nott'm Forest": "nottingham-forest",
    "Sheffield United": "sheffield-united", "Southampton": "southampton", "Sunderland": "sunderland",
    "Tottenham": "tottenham-hotspur", "Watford": "watford", "West Brom": "west-bromwich-albion",
    "West Ham": "west-ham-united", "Wolves": "wolverhampton-wanderers", "Middlesbrough": "middlesbrough",
    "Stoke": "stoke-city", "Millwall": "millwall", "Norwich City": "norwich-city",
}
SEARCH_NAME = {
    "Man City": "Manchester City", "Man United": "Manchester United", "Nott'm Forest": "Nottingham Forest",
    "Tottenham": "Tottenham Hotspur", "Wolves": "Wolverhampton Wanderers", "West Ham": "West Ham United",
    "Newcastle": "Newcastle United", "Leeds": "Leeds United", "Brighton": "Brighton Hove Albion",
    "Bournemouth": "AFC Bournemouth", "Hull": "Hull City", "Ipswich": "Ipswich Town",
    "Leicester": "Leicester City", "Coventry": "Coventry City", "West Brom": "West Bromwich Albion",
}

TAGS = [
    ("manager", re.compile(r"\b(sack(ed|s|ing)?|appoint(ed|s|ment)?|new (manager|head coach|boss)|part(ed|s)? company|"
                           r"interim|caretaker|named (as )?(new )?(manager|head coach|boss)|resign(s|ed|ation)?|"
                           r"under pressure|job (is )?(safe|on the line)|takes charge|in charge for the first)\b", re.I)),
    ("injury", re.compile(r"\b(injur(y|ies|ed)|ruled out|hamstring|knee|ankle|groin|calf|thigh|muscle|scan|surgery|"
                          r"setback|fitness (doubt|test|concern)|doubt(ful)?|sidelined|blow|out for)\b", re.I)),
    ("suspension", re.compile(r"\b(ban(ned)?|suspen(ded|sion)|red card|sent off|appeal)\b", re.I)),
    ("boost", re.compile(r"\b(return(s|ing)?|back in training|fit again|boost|available again|recovered)\b", re.I)),
    ("off_field", re.compile(r"\b(takeover|points deduction|deducted|charged?|financial|protest|unrest|"
                             r"bust-up|row|fined|investigation)\b", re.I)),
]
MANAGER_WORD = re.compile(r"\b(manager|head coach|boss|coach)\b", re.I)


def enabled() -> bool:
    return os.environ.get("NEWS", "1") != "0"


def adjust_enabled() -> bool:
    return enabled() and os.environ.get("NEWS_ADJUST", "1") != "0"


health: dict = {"fpl": None, "fpl_error": None, "headlines_error": None}
_cache: dict = {}
_lock = threading.Lock()
_key_locks: dict[str, threading.Lock] = {}


def _key_lock(key: str) -> threading.Lock:
    with _lock:
        return _key_locks.setdefault(key, threading.Lock())


def _fresh(key: str, ttl: float, fail_ttl: float):
    now = time.time()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < (ttl if not isinstance(hit[1], Exception) else fail_ttl):
        return hit
    return None


def _cached(key: str, ttl: float, fn, fail_ttl: float = 600):
    """Cache results for ttl seconds and failures for fail_ttl, so a blocked feed doesn't slow every page.

    Only one request fetches a given feed at a time; others arriving meanwhile wait and reuse its result
    (so opening the app doesn't download the 1.8 MB injury feed four times at once)."""
    hit = _fresh(key, ttl, fail_ttl)
    if hit is None:
        with _key_lock(key):
            hit = _fresh(key, ttl, fail_ttl)
            if hit is None:
                return _fetch(key, fn)
    if isinstance(hit[1], Exception):
        raise hit[1]
    return hit[1]


def _fetch(key: str, fn):
    now = time.time()
    try:
        val = fn()
    except Exception as e:  # noqa: BLE001
        with _lock:
            _cache[key] = (now, e)
        raise
    with _lock:
        _cache[key] = (now, val)
    return val


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def _get(url: str, timeout: float = 8) -> httpx.Response:
    r = net.get(url, headers=UA, timeout=timeout, follow_redirects=True)
    r.raise_for_status()
    return r


def _float(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try:
            d = parsedate_to_datetime(s)
        except (TypeError, ValueError):
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- availability (Fantasy Premier League)
def _fpl_raw() -> dict:
    return _get(FPL_URL, timeout=12).json()


def fpl() -> dict | None:
    """Per-team squads with availability and importance, or None when the feed can't be reached."""
    if not enabled():
        return None
    try:
        data = _cached("fpl", 1800, lambda: build_fpl(_fpl_raw()))
        health.update(fpl=data["updated"], fpl_error=None)
        return data
    except Exception as e:  # noqa: BLE001
        health["fpl_error"] = f"Fantasy Premier League feed unavailable: {e.__class__.__name__}"
        return None


def build_fpl(raw: dict) -> dict:
    teams = {t["id"]: canon(t["name"]) for t in raw.get("teams", [])}
    squads: dict[str, list[dict]] = {t: [] for t in teams.values()}
    for p in raw.get("elements", []):
        t = teams.get(p.get("team"))
        if t:
            squads[t].append(p)
    out = {}
    for t, ps in squads.items():
        xgi_tot = sum(_float(p.get("expected_goal_involvements")) or
                      (p.get("goals_scored", 0) + p.get("assists", 0)) for p in ps) or 1.0
        xg_tot = sum(_float(p.get("expected_goals")) for p in ps) or 1.0
        games = max([p.get("starts", 0) for p in ps] + [1])
        top_xg = max(ps, key=lambda p: _float(p.get("expected_goals")), default=None)
        players = []
        for p in ps:
            xgi = _float(p.get("expected_goal_involvements")) or (p.get("goals_scored", 0) + p.get("assists", 0))
            players.append({
                "id": p.get("id"), "name": p.get("web_name") or p.get("second_name"),
                "full_name": f"{p.get('first_name', '')} {p.get('second_name', '')}".strip(),
                "pos": POS.get(p.get("element_type"), "?"), "pos_n": p.get("element_type"),
                "status": p.get("status", "a"), "chance": p.get("chance_of_playing_next_round"),
                "news": (p.get("news") or "").strip(), "news_added": p.get("news_added"),
                "goals": p.get("goals_scored", 0), "assists": p.get("assists", 0),
                "attack_share": round(xgi / xgi_tot, 3),
                "xg_share": round(_float(p.get("expected_goals")) / xg_tot, 3),
                "starts_share": round(p.get("starts", 0) / games, 2),
                "main_striker": bool(top_xg is p and _float(p.get("expected_goals")) / xg_tot >= NT["main_striker"]),
            })
        out[t] = players
    events = raw.get("events", [])
    nxt = next((i for i, e in enumerate(events) if e.get("is_next")), None)
    window_end = None
    if nxt is not None and nxt + 1 < len(events):
        window_end = events[nxt + 1].get("deadline_time")
    elif nxt is not None:
        window_end = (_parse_dt(events[nxt].get("deadline_time")) + timedelta(days=8)).isoformat() \
            if _parse_dt(events[nxt].get("deadline_time")) else None
    return {"teams": out, "window_end": window_end, "updated": _now().isoformat(timespec="minutes")}


def _out_prob(p: dict) -> float:
    """Chance a player misses the next game."""
    st, ch = p["status"], p["chance"]
    if st in ("u", "n"):          # left the club / on loan / not registered: not an absence this week
        return 0.0
    if ch is not None:
        return max(0.0, min(1.0, 1 - ch / 100))
    return 1.0 if st in ("i", "s") else 0.5 if st == "d" else 0.0


def _staleness(p: dict) -> tuple[float, int | None]:
    d = _parse_dt(p.get("news_added"))
    if not d:
        return 1.0, None
    days = (_now() - d).days
    if days > NT["very_stale_days"]:
        return 0.25, days
    if days > NT["stale_days"]:
        return 0.5, days
    return 1.0, days


def availability(team: str, data: dict | None, xi: list[str] | None = None) -> dict:
    """Absences that matter for one team and what they do to expected goals.

    xi: the official starting XI when it is out (about an hour before kick-off). Then anyone in it counts as
    playing, and a regular left out counts as missing ("line-up lock")."""
    if not data or team not in data["teams"]:
        return {"absences": [], "att_mult": 1.0, "def_mult": 1.0, "main_striker_out": None, "known": False}
    absences, att_loss, def_gain = [], 0.0, 0.0
    striker = None
    in_xi = None
    if xi:
        in_xi = {(fatigue._match_player(n, data["teams"][team]) or {}).get("id") for n in xi} - {None}
    for p in data["teams"][team]:
        q = _out_prob(p)
        benched = False
        if in_xi is not None:
            if p["id"] in in_xi:
                continue
            if p["status"] not in ("u", "n") and (p["starts_share"] >= NT["regular"] or p["main_striker"] or q >= 0.25):
                benched = q < 0.25
                q = 1.0
        if q < 0.25:
            continue
        regular = p["starts_share"] >= NT["regular"]
        key_att = p["attack_share"] >= NT["key_attack"]
        if not (regular or key_att or p["main_striker"] or p["starts_share"] >= 0.4):
            continue
        w, days = (1.0, 0) if benched else _staleness(p)
        att = NT["replace"] * q * w * p["attack_share"]
        de = 0.0
        if regular:
            de = {1: NT["gk_out"], 2: NT["def_out"], 3: NT["mid_out"]}.get(p["pos_n"], 0.0) * q * w
        att_loss += att
        def_gain += de
        role = []
        if p["main_striker"]:
            role.append("main striker")
        elif key_att:
            role.append("key attacker")
        if regular:
            role.append(f"regular {POS_NAME.get(p['pos_n'], 'player')}" if p["pos_n"] != 1 else "first-choice keeper")
        status = "not in XI" if benched else {"i": "injured", "s": "suspended", "d": "doubtful"}.get(p["status"], "doubtful")
        a = {
            "player": p["name"], "pos": p["pos"], "status": status, "chance": p["chance"],
            "out_prob": round(q, 2), "news": p["news"], "since_days": days,
            "role": ", ".join(role) or "squad player", "goals": p["goals"], "assists": p["assists"],
            "attack_share": p["attack_share"], "starts_share": p["starts_share"],
            "impact": {"own_goals_pct": round(-100 * att, 1), "opp_goals_pct": round(100 * de, 1)},
            "weight_note": "out a while, partly priced into recent results" if w < 1 else None,
        }
        absences.append(a)
        if p["main_striker"] and q >= 0.5:
            striker = a
    absences.sort(key=lambda a: -(a["out_prob"] * (a["attack_share"] + 0.5 * a["starts_share"])))
    return {
        "absences": absences,
        "att_mult": round(max(NT["att_floor"], 1 - att_loss), 3),
        "def_mult": round(min(NT["def_cap"], 1 + def_gain), 3),
        "main_striker_out": striker, "known": True, "lineup": in_xi is not None,
    }


# ---------------------------------------------------------------- headlines
def _rss(url: str, source: str) -> list[dict]:
    root = ElementTree.fromstring(_get(url).content)
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        if not title:
            continue
        src = it.find("source")
        out.append({"title": title, "link": (it.findtext("link") or "").strip(),
                    "date": _parse_dt(it.findtext("pubDate")),
                    "source": (src.text.strip() if src is not None and src.text else source)})
    return out


def tag(title: str) -> list[str]:
    tags = [k for k, rx in TAGS if rx.search(title)]
    if "manager" in tags and not MANAGER_WORD.search(title) and not re.search(r"\b(sack|appoint|interim|caretaker)", title, re.I):
        tags.remove("manager")
    return tags


def _cached_only(key: str):
    with _lock:
        hit = _cache.get(key)
    if hit and not isinstance(hit[1], Exception) and time.time() - hit[0] < 3 * 3600:
        return hit[1]
    return None


def warm_headlines(teams: list[str]) -> None:
    """Fetch every team's headlines in parallel (at start-up), so bet cards can use them without waiting."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(headlines, teams))


def headlines(team: str, fetch: bool = True) -> list[dict]:
    """This week's headlines about one team, newest first, tagged. Empty when the feeds can't be reached.

    fetch=False only uses what is already cached (for the bet-card feed, which covers every game)."""
    if not enabled() or os.environ.get("NEWS_FEEDS", "1") == "0":
        return []
    if not fetch:
        items = _cached_only(f"rss:{team}")
        return _tidy(items) if items else []

    def fetch() -> list[dict]:
        items, errors = [], []
        slug = BBC_SLUG.get(team)
        if slug:
            try:
                items += _rss(BBC_URL.format(slug=slug), "BBC Sport")
            except Exception as e:  # noqa: BLE001
                errors.append(f"BBC: {e.__class__.__name__}")
        q = f'"{SEARCH_NAME.get(team, team)}" football when:{NT["manager_days"]}d'
        try:
            items += _rss(GNEWS_URL.format(q=quote_plus(q)), "Google News")
        except Exception as e:  # noqa: BLE001
            errors.append(f"Google News: {e.__class__.__name__}")
        if errors and not items:
            raise RuntimeError("; ".join(errors))
        return items

    try:
        items = _cached(f"rss:{team}", 1800, fetch)
        health["headlines_error"] = None
    except Exception as e:  # noqa: BLE001
        health["headlines_error"] = f"Headline feeds unavailable ({e})"
        return []
    return _tidy(items)


def _tidy(items: list[dict]) -> list[dict]:
    now, seen, out = _now(), set(), []
    for it in sorted(items, key=lambda x: x["date"] or now, reverse=True):
        key = re.sub(r"\W+", " ", it["title"].split(" - ")[0].lower()).strip()
        if key in seen:
            continue
        seen.add(key)
        age = (now - it["date"]).days if it["date"] else None
        tags = tag(it["title"])
        limit = NT["manager_days"] if "manager" in tags else NT["headline_days"]
        if age is not None and age > limit:
            continue
        out.append({"title": it["title"], "link": it["link"], "source": it["source"],
                    "date": it["date"].date().isoformat() if it["date"] else None, "age_days": age, "tags": tags})
    return out[:15]


def manager_change(heads: list[dict]) -> dict | None:
    """A manager-change headline in the last month, if any (headline-based, so worth a quick check)."""
    for h in heads:
        if "manager" in h["tags"] and re.search(r"\b(sack|appoint|new (manager|head coach|boss)|interim|caretaker|"
                                                r"part(ed|s)? company|named|takes charge|first game|resign)", h["title"], re.I):
            return {"headline": h["title"], "date": h["date"], "age_days": h["age_days"], "link": h["link"],
                    "source": h["source"]}
    return None


# ---------------------------------------------------------------- one match
def applies(fixture: dict, data: dict | None) -> bool:
    """Availability is for the next round, so only nudge games before the round after that."""
    if not data:
        return False
    end = _parse_dt(data.get("window_end"))
    if end is None:
        return date.fromisoformat(fixture["date"]) <= date.today() + timedelta(days=8)
    return fixture["date"] <= end.date().isoformat()


def match_news(fixture: dict, rest: dict | None = None, with_headlines: bool = False,
               extra: dict | None = None, xi: dict | None = None) -> dict:
    """Everything newsworthy about one match.

    rest: {"home": rest_info, "away": rest_info}; extra: {"home": [cup/European games], "away": [...]}."""
    if not enabled():
        return {"enabled": False, "adjust": {"home": 1.0, "away": 1.0, "applied": False}, "flags": []}
    h, a = fixture["home"], fixture["away"]
    data = fpl()
    xi = xi or {}
    av = {"home": availability(h, data, xi.get("home")), "away": availability(a, data, xi.get("away"))}
    heads = {"home": headlines(h, fetch=with_headlines), "away": headlines(a, fetch=with_headlines)}
    mgr = {s: manager_change(heads[s] or []) for s in ("home", "away")}
    live = applies(fixture, data)
    if not live:  # injury news is for the next round only: list it, but don't flag or weigh it
        av = {s: {**av[s], "att_mult": 1.0, "def_mult": 1.0, "main_striker_out": None, "in_window": False}
              for s in ("home", "away")}
    mult_h = av["home"]["att_mult"] * av["away"]["def_mult"] if live else 1.0
    mult_a = av["away"]["att_mult"] * av["home"]["def_mult"] if live else 1.0
    # fatigue and rotation from cup/European games: who actually played midweek
    fat = {}
    for s_, t_ in (("home", h), ("away", a)):
        squad = (data or {}).get("teams", {}).get(t_)
        fat[s_] = fatigue.team_load(t_, fixture["date"], (extra or {}).get(s_), squad, fetch=with_headlines,
                                    match_time=fixture.get("time"))
    mult_h *= fat["home"]["att_mult"] * fat["away"]["def_mult"]
    mult_a *= fat["away"]["att_mult"] * fat["home"]["def_mult"]
    flags = []
    names = {"home": h, "away": a}
    for s in ("home", "away"):
        t, x = names[s], av[s]
        if x.get("lineup"):
            out_xi = [b for b in x["absences"] if b["status"] == "not in XI"]
            flags.append({"side": s, "kind": "lineup", "level": "big" if any("main striker" in b["role"] or "key" in b["role"] for b in out_xi) else "medium" if out_xi else "small",
                          "text": f"{t} line-up is in" + (": left out " + ", ".join(f"{b['player']} ({b['pos']})" for b in out_xi[:5]) + "." if out_xi else ": full strength, no regulars left out.")})
        if x.get("in_window") is False:
            pass
        elif x["main_striker_out"]:
            m = x["main_striker_out"]
            flags.append({"side": s, "kind": "striker", "level": "big",
                          "text": f"{t} without main striker {m['player']} ({m['goals']} goals, "
                                  f"{round(100 * m['attack_share'])}% of their attacking output): {m['news'] or m['status']}."})
        keys = [] if x.get("in_window") is False else [b for b in x["absences"] if b["out_prob"] >= 0.5 and b is not x["main_striker_out"]
                and ("key" in b["role"] or "regular" in b["role"] or "keeper" in b["role"])]
        if keys:
            flags.append({"side": s, "kind": "absences", "level": "big" if len(keys) >= 3 else "medium",
                          "text": f"{t} missing {len(keys)} regular{'s' if len(keys) > 1 else ''}: "
                                  + ", ".join(f"{b['player']} ({b['pos']})" for b in keys[:5]) + "."})
        doubts = [] if x.get("in_window") is False else [b for b in x["absences"] if 0.25 <= b["out_prob"] < 0.5]
        if doubts:
            flags.append({"side": s, "kind": "doubts", "level": "small",
                          "text": f"{t} doubts: " + ", ".join(f"{b['player']} ({b['chance']}%)" for b in doubts[:4]) + "."})
        if mgr[s]:
            flags.append({"side": s, "kind": "manager", "level": "medium",
                          "text": f"Manager news at {t}: \"{mgr[s]['headline']}\"" +
                                  (f" ({mgr[s]['age_days']} days ago)." if mgr[s]["age_days"] is not None else ".")})
        for hd in (heads[s] or []):
            if "off_field" in hd["tags"] and (hd["age_days"] or 0) <= NT["headline_days"]:
                flags.append({"side": s, "kind": "off_field", "level": "small", "text": f"{t}: \"{hd['title']}\""})
                break
        flags += fatigue_flags(s, t, fat[s], (rest or {}).get(s) or {})
    return {
        "enabled": True,
        "availability": av, "headlines": heads, "manager": mgr,
        "adjust": {"home": round(mult_h, 3), "away": round(mult_a, 3), "applied": live and adjust_enabled(),
                   "in_window": live,
                   "note": None if live else "Injury news is for the next round only, so it isn't weighed for this game yet."},
        "flags": flags, "fatigue": fat,
        "sources": {"fpl": bool(data), "fpl_updated": data["updated"] if data else None,
                    "fpl_error": None if data else health.get("fpl_error"),
                    "headlines": with_headlines, "headlines_error": health.get("headlines_error") if with_headlines else None},
        "ai": ai_cached(fixture["id"]),
    }


def _score(sc: dict | None, venue: str | None) -> str:
    if not sc or sc.get("home") is None:
        return ""
    us, them = (sc["home"], sc["away"]) if venue == "H" else (sc["away"], sc["home"])
    return f" ({'won' if us > them else 'lost' if us < them else 'drew'} {us}-{them})"


def fatigue_flags(s: str, t: str, f: dict, r: dict) -> list[dict]:
    out = []
    last, nxt = f.get("last"), f.get("next")
    if last:
        game = f"{last['comp']} {'at home to' if last.get('venue') == 'H' else 'away at'} {last.get('opp')}{_score(last.get('score'), last.get('venue'))} {last['days']} days before"
        if f["level"] == "heavy":
            out.append({"side": s, "kind": "fatigue", "level": "medium",
                        "text": f"{t} heavy legs: {len(f['heavy'])} regulars played 70+ minutes in the {game}. "
                                f"Rotation risk for " + ", ".join(f["rotation_risk"][:6]) + "."})
        elif f["level"] == "rotated":
            out.append({"side": s, "kind": "fatigue", "level": "medium",
                        "text": f"{t} rotated for the {game}: rested " + ", ".join(x["player"] for x in f["rested"][:6])
                                + ". Their first team should be fresh."})
        elif last["days"] <= FAT_SHORT:
            extra = ""
            if f["heavy"]:
                extra = f" Full shifts: {', '.join(x['player'] for x in f['heavy'][:5])}."
            if f["rested"]:
                extra += f" Rested: {', '.join(x['player'] for x in f['rested'][:5])}."
            if not last.get("lineups"):
                extra = " Line-ups not available yet."
            out.append({"side": s, "kind": "congestion", "level": "small",
                        "text": f"{t} played the {game} ({r.get('games_8d', 0) or 'several'} games in 8 days).{extra}"})
    elif r.get("days") is not None and r["days"] <= FAT_SHORT:
        out.append({"side": s, "kind": "congestion", "level": "small",
                    "text": f"{t} played {r.get('last_comp') or 'a game'} {r['days']} days earlier "
                            f"({r.get('games_8d', 0)} games in 8 days)."})
    if f.get("travel"):
        out.append({"side": s, "kind": "travel", "level": "small",
                    "text": f"{t} {f['travel']['text']}: travel takes a bit out of the legs."})
    if nxt:
        big = nxt["comp"] in ("Champions League", "Europa League", "Conference League")
        out.append({"side": s, "kind": "rotation", "level": "medium" if big else "small",
                    "text": f"{t} play {nxt['comp']} v {nxt.get('opp')} {nxt['days']} days later: "
                            f"rotation risk, the manager may rest players here."})
    return out


FAT_SHORT = fatigue.FT["short_rest"]


# ---------------------------------------------------------------- news vs Andre's rules
GOALS_UNDER = {"banker_under45", "banker_rule4"}
GOALS_OVER = {"rule_strong_home_compact", "rule_chaotic_home", "watch_attack_v_leaky", "watch_two_attacking"}


def rule_notes(rule: dict, mn: dict, fixture: dict) -> list[dict]:
    """News that backs a fired rule up or argues against it. Never switches a rule off."""
    if not mn.get("enabled") or not mn.get("availability"):
        return []
    av, mgr = mn["availability"], mn.get("manager") or {}
    if not mn["adjust"].get("in_window"):
        av = {s: {**av[s], "absences": []} for s in ("home", "away")}
    names = {"home": fixture["home"], "away": fixture["away"]}
    out = []

    def note(tone: str, text: str):
        out.append({"tone": tone, "text": text})

    rid = rule["id"]
    strikers = {s: av[s]["main_striker_out"] for s in ("home", "away") if av[s]["main_striker_out"]}
    weak_att = {s: av[s]["att_mult"] for s in ("home", "away") if av[s]["att_mult"] <= 0.92}
    leaky = {s: av[s]["def_mult"] for s in ("home", "away") if av[s]["def_mult"] >= 1.05}
    if rid in GOALS_UNDER:
        for s, m in leaky.items():
            gone = [b["player"] for b in av[s]["absences"] if b["impact"]["opp_goals_pct"] > 0 and b["out_prob"] >= 0.5]
            note("against", f"{names[s]} are without {', '.join(gone[:3]) or 'regular defenders'}: more goals risk "
                            f"(opponent +{round(100 * (m - 1))}%).")
        for s, b in strikers.items():
            note("supports", f"{names[s]} lose main striker {b['player']}: fewer goals likely.")
    if rid in GOALS_OVER:
        for s in set(strikers) | set(weak_att):
            b = strikers.get(s)
            note("against", f"{names[s]} attack is weakened"
                            + (f" (no {b['player']})" if b else "") + f": expected goals {round(100 * (av[s]['att_mult'] - 1))}%.")
    if rid == "banker_rule4":
        if "away" in weak_att or "away" in strikers:
            note("against", f"The better side, {names['away']}, have key attackers out.")
        if mgr.get("home") and (mgr["home"].get("age_days") or 99) <= NT["new_manager_days"]:
            note("against", f"{names['home']} may have a new manager: the poor home record may not hold "
                            f"(\"{mgr['home']['headline']}\").")
        if av["home"]["att_mult"] <= 0.92 or av["home"]["def_mult"] >= 1.05:
            note("supports", f"{names['home']} are short-handed too.")
    if rid == "star" and rule.get("side") in ("home", "away"):
        s = rule["side"]
        if av[s]["att_mult"] <= 0.92 or av[s]["def_mult"] >= 1.05:
            note("against", f"{names[s]}, the side the style favours, have key players out.")
    fat = mn.get("fatigue") or {}
    tired = {s for s in ("home", "away") if (fat.get(s) or {}).get("level") == "heavy"}
    rot_next = {s for s in ("home", "away") if (fat.get(s) or {}).get("next")}
    if rid == "banker_rule4":
        if "away" in tired or "away" in rot_next:
            note("against", f"{names['away']} have " + ("heavy legs from midweek" if "away" in tired else
                            f"{fat['away']['next']['comp']} in {fat['away']['next']['days']} days") + ": they may rotate.")
        if "home" in tired:
            note("supports", f"{names['home']} are tired from midweek too.")
    if rid in GOALS_OVER:
        for s in tired:
            note("against", f"{names[s]} have heavy legs from midweek: a little less attacking punch.")
    if rid == "star" and rule.get("side") in tired:
        note("against", f"{names[rule['side']]} played a full-strength team midweek.")
    if rid == "coin_flip":
        diff = (av["home"]["att_mult"] / av["home"]["def_mult"]) - (av["away"]["att_mult"] / av["away"]["def_mult"])
        if abs(diff) >= 0.08:
            s = "home" if diff > 0 else "away"
            note("info", f"Team news tilts it towards {names[s]}, but it is still close.")
    return out


def rule_fires(mn: dict, fixture: dict) -> list[dict]:
    """Andre's 'not automatic yet' items that news can now fire: missing main striker and new-manager lift."""
    if not mn.get("enabled") or not mn.get("availability"):
        return []
    out = []
    names = {"home": fixture["home"], "away": fixture["away"]}
    for s in ("home", "away"):
        b = mn["availability"][s]["main_striker_out"]
        if b:
            chance = f"{b['chance']}% chance of playing" if b["chance"] is not None else b["status"]
            out.append({"id": "weigh_striker", "tier": "weigh", "title": "Missing main striker",
                        "text": f"{names[s]} without {b['player']} ({b['goals']} goals, "
                                f"{round(100 * b['attack_share'])}% of their attacking output; {chance}"
                                + (f": {b['news']}" if b["news"] else "") + "). Weakens their goals markets.",
                        "picks": [], "avoid": [], "side": s, "source": "news"})
    for s in ("home", "away"):
        m = (mn.get("manager") or {}).get(s)
        if m and (m.get("age_days") or 99) <= NT["new_manager_days"]:
            out.append({"id": "watch_new_manager", "tier": "watch", "title": "New-manager lift",
                        "text": f"{names[s]}: \"{m['headline']}\" ({m['source']}, {m['date']}). "
                                f"Check it is a new appointment before counting the lift.",
                        "picks": [], "avoid": [], "side": s, "source": "news"})
    return out


# ---------------------------------------------------------------- AI news reader (optional)
AI_PATH = DATA / "news_ai.json"
AI_TTL = 3 * 3600

AI_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "factors": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "side": {"type": "string", "enum": ["home", "away", "both"]},
                    "kind": {"type": "string", "enum": ["injury", "suspension", "return", "manager", "rotation",
                                                        "motivation", "off_field", "weather", "other"]},
                    "text": {"type": "string"},
                    "effect": {"type": "string", "enum": ["helps_home", "helps_away", "more_goals", "fewer_goals", "unclear"]},
                    "size": {"type": "string", "enum": ["small", "medium", "big"]},
                    "source": {"type": "string"},
                    "date": {"type": "string"},
                },
                "required": ["side", "kind", "text", "effect", "size", "source", "date"],
                "additionalProperties": False,
            },
        },
        "rule_checks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"rule": {"type": "string"}, "tone": {"type": "string", "enum": ["supports", "against", "info"]},
                               "text": {"type": "string"}},
                "required": ["rule", "tone", "text"],
                "additionalProperties": False,
            },
        },
        "confidence_note": {"type": "string"},
    },
    "required": ["headline", "factors", "rule_checks", "confidence_note"],
    "additionalProperties": False,
}

AI_SEARCH_SYSTEM = """You are the news desk for a Premier League betting helper. Like a trader reading the
news before a trade, find what has happened this week that the statistics cannot know.
Search the web for the latest on both teams before this match: confirmed injuries and suspensions, players
returning, expected line-ups, manager changes or a manager under pressure, rotation because of cup or European
games, dressing-room or off-field trouble, motivation (title race, relegation, derby, nothing to play for),
and anything unusual (weather, travel). Prefer reports from the last 7 days and official club news or
established outlets. Ignore betting tips and predictions. Write a plain list of findings, each with the
team, what happened, the date and the source outlet. Say clearly when something is a rumour."""

AI_STRUCT_SYSTEM = """You turn a news brief on one Premier League match into structured factors for a bettor.
You get the brief, the match, what the app already knows (injury list from Fantasy Premier League, flags) and
which of the user's own betting rules fired. Rules are the user's own method: never tell them to drop a rule,
only say where the news supports it or argues against it (rule_checks; use the rule's title).
- factors: only things found in the brief, most important first, at most 8. effect is the direction for the
  match; size is how much it should matter. source is the outlet, date as given (or "unknown").
- headline: one sentence on the biggest news angle, or "No major team news" if there is none.
- confidence_note: one sentence on how fresh and reliable the news is.
Do not invent anything that is not in the brief."""


_ai_mem: dict = {"mtime": None, "data": {}}


def _ai_load() -> dict:
    """The AI news cache file, re-read only when it changes (it was read from disk for every match)."""
    try:
        mtime = AI_PATH.stat().st_mtime_ns
    except OSError:
        return {}
    if _ai_mem["mtime"] != mtime:
        try:
            data = json.loads(AI_PATH.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
        _ai_mem.update(mtime=mtime, data=data)
    return dict(_ai_mem["data"])


def ai_cached(fid: str) -> dict | None:
    c = _ai_load().get(fid)
    if c and time.time() - c.get("t", 0) < AI_TTL:
        return c["data"]
    return None


def ai_read(fixture: dict, mn: dict, rules_fired: list[dict], force: bool = False) -> dict:
    """Claude searches the web for this match's team news and lists what matters (cached 3 hours)."""
    from . import agents
    fid = fixture["id"]
    if not force and (hit := ai_cached(fid)):
        return hit
    if not agents.enabled():
        raise RuntimeError("Add ANTHROPIC_API_KEY to use the AI news reader.")
    from . import comp as comp_mod
    league = comp_mod.COMPS[comp_mod.of_fixture(fixture["id"])]["name"]
    match = f"{fixture['home']} v {fixture['away']}, {league}, {fixture['date']} {fixture.get('time', '')}".strip()
    brief, sources = agents.web_brief(AI_SEARCH_SYSTEM, f"Match: {match}. Today is {date.today().isoformat()}.")
    payload = {
        "match": match, "home": fixture["home"], "away": fixture["away"], "brief": brief,
        "app_knows": {"flags": [f["text"] for f in mn.get("flags", [])],
                      "absences": {s: [{k: b[k] for k in ("player", "pos", "status", "chance", "news", "role")}
                                       for b in (mn.get("availability") or {}).get(s, {}).get("absences", [])]
                                   for s in ("home", "away")}},
        "rules_fired": [{"title": r["title"], "text": r.get("text", "")} for r in rules_fired],
    }
    data = agents.ask_json(AI_STRUCT_SYSTEM, payload, AI_SCHEMA)
    data.update(sources=sources[:10], model=agents.MODEL, read_at=_now().isoformat(timespec="minutes"))
    allc = _ai_load()
    allc = {k: v for k, v in allc.items() if time.time() - v.get("t", 0) < 7 * 86400}
    allc[fid] = {"t": time.time(), "data": data}
    AI_PATH.write_text(json.dumps(allc), encoding="utf-8")
    return data
