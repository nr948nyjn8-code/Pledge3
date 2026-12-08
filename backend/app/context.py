"""More real-life context on top of the news layer: line-ups, referee, weather,
motivation (derbies, dead rubbers, a manager under pressure) and market moves.

Like the rest of the news layer, none of this switches Andre's rules on or off.
Weather is the only part that nudges expected goals (strong wind, a small cut);
the rest are flags and notes for him to weigh. Line-ups feed into the injury
weighting (a regular left out counts as missing), which is how "line-up lock"
re-scores picks once the team sheets are in.
"""
from __future__ import annotations

import csv
import json
import re
import threading
import time
import unicodedata
from datetime import date, datetime
from pathlib import Path

from . import comp as comp_mod
from . import net

DATA = Path(__file__).resolve().parent.parent / "data"
UA = {"User-Agent": "Mozilla/5.0 (PL Edge betting helper)"}

CONTEXT_T = {
    "windy_kmh": 30,          # flag wind from 30 km/h
    "strong_wind_kmh": 40,    # 40+ km/h (or gusts 60+): goals down a little
    "strong_wind_goals": 0.97,
    "heavy_rain_mm": 3.0,     # mm in the hour around kick-off
    "weather_days": 7,        # forecasts further out aren't worth showing
    "ref_min_games": 15,      # referee needs this many games to judge
    "ref_card_gap": 0.6,      # 0.6+ cards a game above/below average = a card-happy / lenient referee
    "move_pts": 4.0,          # implied chance moved 4+ points since first seen = a market move
    "outlier_pts": 4.0,       # one bookmaker 4+ points longer than the rest = an outlier price
    "dead_rubber_games": 8,   # dead rubbers only in the last 8 games
}
CT = CONTEXT_T

_cache: dict = {}
_lock = threading.Lock()


def _cached(key: str, ttl: float, fn):
    now = time.time()
    hit = _cache.get(key)
    if hit and now - hit[0] < ttl:
        if isinstance(hit[1], Exception):
            raise hit[1]
        return hit[1]
    try:
        v = fn()
    except Exception as e:  # noqa: BLE001
        _cache[key] = (now - ttl + 600, e)  # retry failures after 10 minutes
        raise
    _cache[key] = (now, v)
    return v


def _cached_only(key: str):
    hit = _cache.get(key)
    return hit[1] if hit and not isinstance(hit[1], Exception) else None


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]+", " ", s).strip()


# ---------------------------------------------------------------- derbies
DERBIES = [
    ({"Arsenal", "Tottenham"}, "North London derby"),
    ({"Liverpool", "Everton"}, "Merseyside derby"),
    ({"Man City", "Man United"}, "Manchester derby"),
    ({"Newcastle", "Sunderland"}, "Tyne-Wear derby"),
    ({"Liverpool", "Man United"}, "North West derby"),
    ({"Leeds", "Man United"}, "Roses rivalry"),
    ({"Brighton", "Crystal Palace"}, "M23 derby"),
    ({"Nott'm Forest", "Leicester"}, "East Midlands derby"),
    ({"Ipswich", "Norwich"}, "East Anglian derby"),
    ({"Wolves", "West Brom"}, "Black Country derby"),
    ({"Aston Villa", "Birmingham"}, "Second City derby"),
    ({"Coventry", "Aston Villa"}, "West Midlands derby"),
    ({"Coventry", "Leicester"}, "M69 derby"),
    ({"Chelsea", "Fulham"}, "West London derby"), ({"Chelsea", "Brentford"}, "West London derby"),
    ({"Fulham", "Brentford"}, "West London derby"),
    ({"Arsenal", "Chelsea"}, "London derby"), ({"Chelsea", "Tottenham"}, "London derby"),
    ({"Tottenham", "West Ham"}, "London derby"), ({"Arsenal", "West Ham"}, "London derby"),
    ({"Chelsea", "West Ham"}, "London derby"), ({"Crystal Palace", "Chelsea"}, "London derby"),
    ({"Leeds", "Sheffield United"}, "Yorkshire derby"), ({"Hull", "Leeds"}, "Yorkshire derby"),
    ({"Sheffield United", "Hull"}, "Yorkshire derby"),
]


def derby(home: str, away: str) -> str | None:
    pair = {home, away}
    return next((n for p, n in DERBIES if p == pair), None)


def motivation(st, home: str, away: str, need_fn, heads: dict, derbies_rec: dict | None = None) -> list[dict]:
    """Derbies, dead rubbers and a manager under pressure (flags only; Andre weighs motivation himself)."""
    out = []
    d = derby(home, away)
    if d:
        rec = (derbies_rec or {}).get(frozenset((home, away)))
        extra = (f" Past meetings since 2019: {rec['avg_goals']} goals a game, {rec['draws']} draws in {rec['n']}."
                 if rec and rec.get("n") else "")
        out.append({"side": None, "kind": "motivation", "level": "medium",
                    "text": f"{d}: form counts for less, expect it tight and feisty.{extra}"})
    c = comp_mod.cfg()
    left = c["games"] - max(st.played(home), st.played(away))
    if c.get("dead_left_min", -999) < left <= c.get("dead_left", CT["dead_rubber_games"]):
        tb = st.table()
        for t, side in ((home, "home"), (away, "away")):
            pos = st.pos(t)
            if not pos or need_fn(st, t):
                continue
            pts = tb[pos - 1]["pts"]
            top, bottom = st.pts_at(c["dead_top"]), st.pts_at(c["dead_bottom"])
            if top is not None and bottom is not None and pts + 3 * left < top and pts - bottom > 3 * left * 0.6:
                out.append({"side": side, "kind": "motivation", "level": "medium",
                            "text": f"{t} have little left to play for ({pos}th, {c['dead_text']} "
                                    f"with {left} games left): possible dead rubber."})
    pressure = re.compile(r"\b(under pressure|sack race|faces? the sack|job on the line|future in doubt|"
                          r"under fire|pressure mounts|ultimatum)\b", re.I)
    for side, t in (("home", home), ("away", away)):
        h = next((x for x in heads.get(side) or [] if pressure.search(x["title"])), None)
        if h:
            out.append({"side": side, "kind": "motivation", "level": "small",
                        "text": f"{t} manager under pressure: \"{h['title']}\". Teams can raise it, or fold."})
    return out


def derby_records(matches: list[dict]) -> dict:
    rec: dict = {}
    for m in matches:
        if derby(m["home"], m["away"]):
            k = frozenset((m["home"], m["away"]))
            r = rec.setdefault(k, {"n": 0, "goals": 0, "draws": 0})
            r["n"] += 1
            r["goals"] += m["hg"] + m["ag"]
            r["draws"] += m["hg"] == m["ag"]
    for r in rec.values():
        r["avg_goals"] = round(r["goals"] / r["n"], 1)
    return rec


# ---------------------------------------------------------------- referee
def referee_table() -> dict:
    """Referee -> games, cards, fouls and goals a game since 2019/20 (from the football-data.co.uk files)."""
    def build():
        refs: dict = {}
        tot = {"n": 0, "cards": 0, "fouls": 0, "goals": 0}
        for f in sorted((DATA / "raw").glob("E0_*.csv")):
            with f.open(encoding="utf-8-sig", errors="ignore") as fh:
                for row in csv.DictReader(fh):
                    ref = (row.get("Referee") or "").strip()
                    try:
                        cards = sum(int(row[k]) for k in ("HY", "AY", "HR", "AR"))
                        fouls = int(row["HF"]) + int(row["AF"])
                        goals = int(row["FTHG"]) + int(row["FTAG"])
                    except (KeyError, ValueError, TypeError):
                        continue
                    for r in ([refs.setdefault(ref, {"n": 0, "cards": 0, "fouls": 0, "goals": 0, "name": ref})] if ref else []) + [tot]:
                        r["n"] += 1
                        r["cards"] += cards
                        r["fouls"] += fouls
                        r["goals"] += goals
        def pg(r):
            return {"name": r.get("name"), "n": r["n"], "cards": round(r["cards"] / r["n"], 2),
                    "fouls": round(r["fouls"] / r["n"], 1), "goals": round(r["goals"] / r["n"], 2)}
        return {"refs": {k: pg(v) for k, v in refs.items() if v["n"]}, "league": pg(tot) if tot["n"] else None}
    return _cached("refs", 86400, build)


def referee_view(name: str | None) -> dict | None:
    if not name:
        return None
    t = referee_table()
    toks = _norm(name).split()
    if not toks:
        return None
    key = None
    for k in t["refs"]:  # "M Oliver" in the files, "Michael Oliver" on ESPN
        kt = _norm(k).split()
        if kt and kt[-1] == toks[-1] and kt[0][:1] == toks[0][:1]:
            key = k
            break
    lg = t["league"]
    if not key:
        return {"name": name, "known": False}
    r = t["refs"][key]
    out = {"name": name, "known": True, **{k: r[k] for k in ("n", "cards", "fouls", "goals")}, "league": lg}
    if r["n"] >= CT["ref_min_games"] and lg:
        gap = r["cards"] - lg["cards"]
        out["style"] = "card-happy" if gap >= CT["ref_card_gap"] else "lenient" if gap <= -CT["ref_card_gap"] else "average"
    return out


# ---------------------------------------------------------------- weather (Open-Meteo, free, no key)
STADIUM = {
    "Arsenal": (51.555, -0.108), "Aston Villa": (52.509, -1.885), "Bournemouth": (50.735, -1.838),
    "Brentford": (51.491, -0.289), "Brighton": (50.862, -0.083), "Burnley": (53.789, -2.230),
    "Chelsea": (51.482, -0.191), "Coventry": (52.448, -1.496), "Crystal Palace": (51.398, -0.086),
    "Everton": (53.427, -3.002), "Fulham": (51.475, -0.222), "Hull": (53.746, -0.368),
    "Ipswich": (52.055, 1.145), "Leeds": (53.778, -1.572), "Leicester": (52.620, -1.142),
    "Liverpool": (53.431, -2.961), "Luton": (51.884, -0.432), "Man City": (53.483, -2.200),
    "Man United": (53.463, -2.291), "Middlesbrough": (54.578, -1.217), "Newcastle": (54.976, -1.622),
    "Norwich": (52.622, 1.309), "Nott'm Forest": (52.940, -1.133), "Sheffield United": (53.370, -1.471),
    "Southampton": (50.906, -1.391), "Sunderland": (54.915, -1.388), "Tottenham": (51.604, -0.066),
    "Watford": (51.650, -0.402), "West Brom": (52.509, -1.964), "West Ham": (51.539, -0.017),
    "Wolves": (52.590, -2.130), "Birmingham": (52.476, -1.868), "Stoke": (52.988, -2.176),
}
WMO_TEXT = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "fog", 48: "fog", 51: "drizzle",
            53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow",
            73: "snow", 75: "heavy snow", 80: "showers", 81: "heavy showers", 82: "violent showers",
            95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}


def weather(fixture: dict, fetch: bool = True) -> dict | None:
    """Forecast at the ground for kick-off, and whether it should matter for goals."""
    loc = STADIUM.get(fixture["home"])
    if not loc:
        return None
    try:
        days = (date.fromisoformat(fixture["date"]) - date.today()).days
    except ValueError:
        return None
    if days < 0 or days > CT["weather_days"]:
        return None
    key = f"wx:{fixture['home']}:{fixture['date']}"

    def load():
        r = net.get("https://api.open-meteo.com/v1/forecast", headers=UA, timeout=10, params={
            "latitude": loc[0], "longitude": loc[1], "timezone": "Europe/London",
            "hourly": "temperature_2m,precipitation,wind_speed_10m,wind_gusts_10m,weather_code",
            "start_date": fixture["date"], "end_date": fixture["date"]})
        r.raise_for_status()
        return r.json().get("hourly", {})

    try:
        hourly = _cached(key, 3 * 3600, load) if fetch else _cached_only(key)
    except Exception:  # noqa: BLE001
        return None
    if not hourly or not hourly.get("time"):
        return None
    hour = int((fixture.get("time") or "15:00").split(":")[0])
    idx = min(range(len(hourly["time"])), key=lambda i: abs(int(hourly["time"][i][11:13]) - hour))

    def at(k):
        v = hourly.get(k) or []
        return v[idx] if idx < len(v) else None

    wind, gust, rain = at("wind_speed_10m") or 0, at("wind_gusts_10m") or 0, at("precipitation") or 0
    code = at("weather_code")
    w = {"temp": at("temperature_2m"), "wind": round(wind), "gusts": round(gust), "rain_mm": rain,
         "sky": WMO_TEXT.get(code, ""), "goals_mult": 1.0, "notes": []}
    if wind >= CT["strong_wind_kmh"] or gust >= 60:
        w["goals_mult"] = CT["strong_wind_goals"]
        w["notes"].append(f"strong wind ({w['wind']} km/h, gusts {w['gusts']}): fewer clean chances, goals a little down")
    elif wind >= CT["windy_kmh"]:
        w["notes"].append(f"windy ({w['wind']} km/h): long balls and crosses harder")
    if rain >= CT["heavy_rain_mm"]:
        w["notes"].append(f"heavy rain ({rain} mm in the hour): slick pitch, more errors")
    if code in (71, 73, 75):
        w["notes"].append("snow forecast")
    return w


# ---------------------------------------------------------------- line-ups and referee on matchday (ESPN)
def prematch(espn_get, event_id: str) -> dict | None:
    """Starting XIs (when published, about an hour before kick-off) and the referee, from ESPN's summary."""
    def load():
        data = espn_get("summary", event=event_id)
        out = {"lineups": {}, "referee": None}
        header = (data.get("header", {}).get("competitions") or [{}])[0]
        side_of = {c.get("team", {}).get("id"): c.get("homeAway") for c in header.get("competitors", [])}
        for r in data.get("rosters", []) or []:
            side = r.get("homeAway") or side_of.get(r.get("team", {}).get("id"))
            xi = [p.get("athlete", {}).get("displayName") for p in r.get("roster", []) or [] if p.get("starter")]
            if side and len(xi) >= 11:
                out["lineups"][side] = xi
        for o in (data.get("gameInfo", {}) or {}).get("officials", []) or []:
            pos = (o.get("position", {}) or {}).get("displayName", "") or o.get("position", "")
            if not out["referee"] and ("referee" in str(pos).lower() and "assistant" not in str(pos).lower()
                                       and "video" not in str(pos).lower()):
                out["referee"] = o.get("displayName") or o.get("fullName")
        if not out["referee"]:
            offs = (data.get("gameInfo", {}) or {}).get("officials", []) or []
            if offs:
                out["referee"] = offs[0].get("displayName") or offs[0].get("fullName")
        return out
    try:
        return _cached(f"pre:{event_id}", 300, load)
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- market moves
MOVES_PATH = DATA / "odds_seen.json"
MOVE_MARKETS = [("1x2", "home"), ("1x2", "draw"), ("1x2", "away"), ("total_2.5", "over"), ("total_2.5", "under"),
                ("btts", "yes"), ("btts", "no")]


def _consensus(prices: dict) -> float | None:
    ps = [1 / p for p in prices.values() if p and p > 1]
    return sum(ps) / len(ps) if ps else None


_moves_mem: dict | None = None


def market_moves(fixture: dict, odds: dict) -> dict:
    """Compare live prices with the first prices we saw, and spot one bookmaker far out of line.

    Only with real odds (ODDS_API_KEY). The first-seen prices are kept on the server's disk, which the free host
    wipes when it restarts, so moves are tracked from the last restart."""
    if odds.get("source") != "live":
        return {"tracked": False, "moves": [], "outliers": []}
    global _moves_mem
    with _lock:
        if _moves_mem is None:  # read the file once, then keep it in memory
            try:
                _moves_mem = json.loads(MOVES_PATH.read_text(encoding="utf-8")) if MOVES_PATH.exists() else {}
            except ValueError:
                _moves_mem = {}
        seen = dict(_moves_mem)
        now = datetime.utcnow().isoformat(timespec="minutes")
        moves, outliers, changed = [], [], False
        bks = odds.get("books") or []
        titles = {b["key"]: b["title"] for b in bks} if isinstance(bks, list) else dict(bks)
        for mk, sel in MOVE_MARKETS:
            prices = odds.get("markets", {}).get(mk, {}).get(sel) or {}
            c = _consensus(prices)
            if c is None:
                continue
            k = f"{fixture['id']}|{mk}|{sel}"
            first = seen.get(k)
            if not first:
                seen[k] = {"p": round(c, 4), "t": now}
                changed = True
            else:
                d = 100 * (c - first["p"])
                if abs(d) >= CT["move_pts"]:
                    moves.append({"market": mk, "selection": sel, "from_pct": round(100 * first["p"], 1),
                                  "to_pct": round(100 * c, 1), "move_pts": round(d, 1), "since": first["t"],
                                  "from_odds": round(1 / first["p"], 2), "to_odds": round(1 / c, 2)})
            if len(prices) >= 3:
                for bk, pr in prices.items():
                    others = [1 / p for b, p in prices.items() if b != bk and p > 1]
                    if others and 100 * (sum(others) / len(others) - 1 / pr) >= CT["outlier_pts"]:
                        outliers.append({"market": mk, "selection": sel, "book": titles.get(bk, bk),
                                         "price": pr, "others_odds": round(len(others) / sum(others), 2)})
        if changed:
            cutoff = date.today().isoformat()
            seen = {k: v for k, v in seen.items() if k[:10] >= cutoff}
            MOVES_PATH.parent.mkdir(parents=True, exist_ok=True)
            MOVES_PATH.write_text(json.dumps(seen), encoding="utf-8")
            _moves_mem = seen
    return {"tracked": True, "moves": moves, "outliers": outliers}
