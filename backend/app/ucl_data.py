"""Champions League data: fetch (ESPN, free, no key), clean, and build what the model needs.

Files (all under backend/data/ucl, committed to the repo so Render's wiped disk doesn't matter):
  raw/espn_<code>.json   every game ESPN lists for that competition, one compact row per game
  matches.json           finished Champions League games (90-minute scores only)
  fixtures.json          upcoming Champions League games this season
  strength.json          every club's attack/defence rating from a joint fit of domestic + European games
  extra.json             each club's domestic league and other European games (for rest days)
  teams.json             ESPN short codes and colours for clubs outside the Premier League

Scores are 90-minute scores. ESPN's score after extra time includes extra-time goals (never shoot-out
penalties); for those games the 90-minute score is rebuilt from the goal list, and the game is skipped if the
goal list doesn't add up to the final score.

Run (from backend):
  python -m app.ucl_data fetch        # download everything (about 650 small requests, a few minutes)
  python -m app.ucl_data recent       # just the last few months (what the server does by itself)
  python -m app.ucl_data build        # rebuild matches/fixtures/strength from the raw files (offline)
"""
from __future__ import annotations

import json
import re
import statistics
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from .pipeline import CURRENT_SEASON, DATA
from .teams import canon

UCL = DATA / "ucl"
RAW = UCL / "raw"
BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer/{code}/scoreboard"
UA = {"User-Agent": "pl-edge/1.0"}

EURO = {"uefa.champions": "Champions League", "uefa.europa": "Europa League", "uefa.europa.conf": "Conference League"}
DOMESTIC = {
    "eng.1": "Premier League", "esp.1": "LaLiga", "ger.1": "Bundesliga", "ita.1": "Serie A", "fra.1": "Ligue 1",
    "ned.1": "Eredivisie", "por.1": "Primeira Liga", "bel.1": "Belgian Pro League", "tur.1": "Super Lig",
    "gre.1": "Greek Super League", "sco.1": "Scottish Premiership", "aut.1": "Austrian Bundesliga",
    "den.1": "Danish Superliga", "nor.1": "Eliteserien", "swe.1": "Allsvenskan", "sui.1": "Swiss Super League",
    "rou.1": "Romanian Liga 1", "isr.1": "Israeli Premier League",
}
EURO_FROM = (2023, 7)      # European history from July 2023
DOMESTIC_FROM = (2024, 7)  # domestic results from July 2024 (older games weigh almost nothing anyway)
HALF_LIFE = 180.0          # days: the same time weighting as the Premier League model
# European games count double: they are the only games that compare leagues directly. Checked on 468 Champions
# League games (2024/25 to 2026/27, strength re-fitted before each matchday): result log loss 0.901 at 1x,
# 0.891 at 2x, 0.888 at 3x, 0.891 at 5x; 2x is the cautious pick (over/under 2.5 barely moves).
EURO_WEIGHT = 2.0
STRENGTH_ITERS = 150       # more passes than the PL fit (leagues only connect through European games); settles by ~100


# ---------------------------------------------------------------- dates
def _last_sunday(y: int, m: int) -> date:
    d = (date(y, m + 1, 1) if m < 12 else date(y + 1, 1, 1)) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def uk_local(iso: str) -> datetime:
    """UTC kick-off -> UK clock time (BST from the last Sunday of March to the last Sunday of October)."""
    k = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    start = datetime(k.year, 3, _last_sunday(k.year, 3).day, 1, tzinfo=timezone.utc)
    end = datetime(k.year, 10, _last_sunday(k.year, 10).day, 1, tzinfo=timezone.utc)
    return k + timedelta(hours=1 if start <= k < end else 0)


def season_of(d: str) -> int:
    """Season start year: games from July onwards belong to that year's season."""
    y, m = int(d[:4]), int(d[5:7])
    return y if m >= 7 else y - 1


def months(frm: tuple[int, int], to: tuple[int, int]) -> list[str]:
    y, m = frm
    out = []
    while (y, m) <= to:
        out.append(f"{y}{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _add_months(today: date, n: int) -> tuple[int, int]:
    i = today.year * 12 + today.month - 1 + n
    return i // 12, i % 12 + 1


# ---------------------------------------------------------------- parsing
def _minute(txt: str | None) -> int | None:
    m = re.match(r"\s*(\d+)", txt or "")
    return int(m.group(1)) if m else None


def parse_event(ev: dict, code: str) -> dict | None:
    """One ESPN event -> a compact row with the 90-minute score (or None if it can't be trusted)."""
    c = (ev.get("competitions") or [{}])[0]
    sides = {x.get("homeAway"): x for x in c.get("competitors", [])}
    h, a = sides.get("home"), sides.get("away")
    if not h or not a or not ev.get("date"):
        return None
    st = (ev.get("status") or {}).get("type") or {}
    name = (st.get("name") or "").upper()
    local = uk_local(ev["date"])
    off = any(k in name for k in ("POSTPONED", "CANCELED", "CANCELLED", "ABANDONED", "SUSPENDED"))
    row = {
        "c": code, "id": str(ev.get("id")), "ko": ev["date"], "d": local.date().isoformat(),
        "t": local.strftime("%H:%M"),
        "h": canon(h["team"].get("displayName", "")), "a": canon(a["team"].get("displayName", "")),
        "hid": str(h["team"].get("id")), "aid": str(a["team"].get("id")),
        "stage": (ev.get("season") or {}).get("slug") or "",
        "s": "off" if off else ("post" if st.get("state") == "post" else (st.get("state") or "pre")),
    }
    if row["s"] == "post":
        try:
            hs, as_ = int(float(h.get("score"))), int(float(a.get("score")))
        except (TypeError, ValueError):
            return None
        if "AET" in name or "PEN" in name or "EXTRA" in name:
            tot = {"h": 0, "a": 0}
            reg = {"h": 0, "a": 0}
            for d in c.get("details", []):
                if not d.get("scoringPlay") or d.get("shootout"):
                    continue
                tid = str((d.get("team") or {}).get("id"))
                side = "h" if tid == row["hid"] else ("a" if tid == row["aid"] else None)
                mn = _minute((d.get("clock") or {}).get("displayValue"))
                if side is None or mn is None:
                    return None
                tot[side] += 1
                if mn <= 90:
                    reg[side] += 1
            if (tot["h"], tot["a"]) != (hs, as_):
                return None  # goal list doesn't match the score: don't guess
            hs, as_ = reg["h"], reg["a"]
            row["aet"] = True
        row["hg"], row["ag"] = hs, as_
        ls = lambda x: [v.get("value") for v in x.get("linescores", [])]  # noqa: E731
        lh, la = ls(h), ls(a)
        if lh and la and lh[0] is not None and la[0] is not None:
            row["hthg"], row["htag"] = int(float(lh[0])), int(float(la[0]))
    return row


def team_info(ev: dict, into: dict) -> None:
    c = (ev.get("competitions") or [{}])[0]
    for x in c.get("competitors", []):
        t = x.get("team") or {}
        n = canon(t.get("displayName", ""))
        if n:
            into[n] = {"short": t.get("abbreviation") or n[:3].upper(),
                       "colour": ("#" + t["color"]) if t.get("color") else None, "espn_id": str(t.get("id"))}


# ---------------------------------------------------------------- fetching
def _get_month(code: str, ym: str) -> list[dict]:
    from . import net
    for attempt in range(3):
        try:
            r = net.get(BASE.format(code=code), params={"dates": ym, "limit": 500}, headers=UA, timeout=20)
            if r.status_code == 200:
                return r.json().get("events", [])
            if r.status_code in (400, 404):
                return []
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1 + attempt)
    raise RuntimeError(f"ESPN {code} {ym} failed")


def fetch(codes_months: dict[str, list[str]]) -> dict[str, int]:
    """Download the given months for each competition and merge them into raw/espn_<code>.json."""
    RAW.mkdir(parents=True, exist_ok=True)
    jobs = [(c, m) for c, ms in codes_months.items() for m in ms]
    with ThreadPoolExecutor(max_workers=8) as ex:
        res = list(ex.map(lambda j: (j, _get_month(*j)), jobs))
    teams = load_json(UCL / "teams.json", {})
    by_code: dict[str, dict[str, dict]] = defaultdict(dict)
    for (code, _), evs in res:
        for ev in evs:
            row = parse_event(ev, code)
            if row:
                by_code[code][row["id"]] = row
            if code in EURO:
                team_info(ev, teams)
    counts = {}
    for code, rows in by_code.items():
        path = RAW / f"espn_{code}.json"
        old = {r["id"]: r for r in load_json(path, [])}
        old.update(rows)
        out = sorted(old.values(), key=lambda r: (r["ko"], r["id"]))
        path.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
        counts[code] = len(out)
    (UCL / "teams.json").write_text(json.dumps(teams, indent=0, sort_keys=True), encoding="utf-8")
    return counts


def fetch_all(today: date | None = None) -> dict[str, int]:
    today = today or date.today()
    end, now = _add_months(today, 2), (today.year, today.month)
    jobs = {c: months(EURO_FROM, end) for c in EURO}
    jobs.update({c: months(DOMESTIC_FROM, now) for c in DOMESTIC})
    return fetch(jobs)


def fetch_recent(today: date | None = None) -> dict[str, int]:
    """The small refresh the server does itself: last month, this month and the next two (about 45 requests)."""
    today = today or date.today()
    prev, end, now = _add_months(today, -1), _add_months(today, 2), (today.year, today.month)
    jobs = {c: months(prev, end) for c in EURO}
    jobs.update({c: months(prev, now) for c in DOMESTIC})
    return fetch(jobs)


# ---------------------------------------------------------------- building
def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
    except ValueError:
        return default


def raw_rows(code: str) -> list[dict]:
    return load_json(RAW / f"espn_{code}.json", [])


STAGES = {"league-phase": "League phase", "knockout-round-playoffs": "Knockout play-offs", "round-of-16": "Round of 16",
          "quarterfinals": "Quarter-finals", "semifinals": "Semi-finals", "final": "Final"}


def stage_label(slug: str) -> str:
    return STAGES.get(slug, slug.replace("-", " ").capitalize() if slug else "")


def fixture_id(d: str, h: str, a: str) -> str:
    return ("UCL-" + f"{d}-{h}-{a}").replace(" ", "_").replace("'", "").replace("/", "-")


def cl_matches_and_fixtures(today: date) -> tuple[list[dict], list[dict]]:
    matches, fixtures = [], []
    for r in raw_rows("uefa.champions"):
        if "qual" in r["stage"]:
            continue
        if r["s"] == "post" and r.get("hg") is not None and r["d"] < today.isoformat():
            m = {"date": r["d"], "season": season_of(r["d"]), "home": r["h"], "away": r["a"], "has_stats": False,
                 "hg": r["hg"], "ag": r["ag"], "stage": r["stage"]}
            if "hthg" in r:
                m["hthg"], m["htag"] = r["hthg"], r["htag"]
            if r.get("aet"):
                m["aet"] = True
            matches.append(m)
        elif r["s"] != "off" and r["d"] >= today.isoformat() and season_of(r["d"]) == CURRENT_SEASON:
            fixtures.append({"id": fixture_id(r["d"], r["h"], r["a"]), "date": r["d"], "time": r["t"],
                             "round": stage_label(r["stage"]), "stage": r["stage"], "home": r["h"], "away": r["a"], "comp": "UCL",
                             "espn_id": r["id"]})
    matches.sort(key=lambda m: m["date"])
    fixtures.sort(key=lambda f: (f["date"], f["time"]))
    return matches, fixtures


def strength_rows(today: date) -> list[tuple]:
    """(date, home, away, hg, ag, code) for every finished domestic and European game before today."""
    rows = []
    for code in list(EURO) + list(DOMESTIC):
        for r in raw_rows(code):
            if r["s"] == "post" and r.get("hg") is not None and r["d"] < today.isoformat():  # qualifiers too: they link small leagues
                rows.append((r["d"], r["h"], r["a"], r["hg"], r["ag"], code))
    return rows


def fit_strength(rows: list[tuple], today: date, half_life: float = HALF_LIFE, iters: int = STRENGTH_ITERS,
                 euro_weight: float | None = None) -> dict:
    """The Premier League model's own fit (time-weighted Poisson, same priors), run on every league at once.

    European games are the bridges between leagues, so a strong Spanish side is rated on the same scale as a
    strong English or Norwegian one."""
    euro_weight = EURO_WEIGHT if euro_weight is None else euro_weight
    data = []
    for d, h, a, hg, ag, code in rows:
        age = (today - date.fromisoformat(d)).days
        if age < 0:
            continue
        data.append((h, a, hg, ag, 0.5 ** (age / half_life) * (euro_weight if code in EURO else 1.0)))
    teams = {r[0] for r in data} | {r[1] for r in data}
    sw = sum(r[4] for r in data)
    mu_h = sum(r[2] * r[4] for r in data) / sw
    mu_a = sum(r[3] * r[4] for r in data) / sw
    seen = defaultdict(float)
    for h, a, _, _, w in data:
        seen[h] += w
        seen[a] += w
    k = 4.0
    prior_att = {t: (1.0 if seen[t] > 8 else 0.78) for t in teams}
    prior_def = {t: (1.0 if seen[t] > 8 else 1.25) for t in teams}
    kk = {t: (k if seen[t] > 8 else 2 * k) for t in teams}
    att = {t: 1.0 for t in teams}
    dfn = {t: 1.0 for t in teams}
    for _ in range(iters):
        num, den = defaultdict(float), defaultdict(float)
        for h, a, hg, ag, w in data:
            num[h] += w * hg
            den[h] += w * mu_h * dfn[a]
            num[a] += w * ag
            den[a] += w * mu_a * dfn[h]
        att = {t: (num[t] + kk[t] * prior_att[t]) / (den[t] + kk[t]) for t in teams}
        num, den = defaultdict(float), defaultdict(float)
        for h, a, hg, ag, w in data:
            num[a] += w * hg
            den[a] += w * mu_h * att[h]
            num[h] += w * ag
            den[h] += w * mu_a * att[a]
        dfn = {t: (num[t] + kk[t] * prior_def[t]) / (den[t] + kk[t]) for t in teams}
        ma = statistics.mean(att.values())
        att = {t: v / ma for t, v in att.items()}
    league = {}
    for d, h, a, *_, code in sorted(rows):
        if code in DOMESTIC:
            league[h] = code
            league[a] = code
    return {"today": today.isoformat(), "mu_h": mu_h, "mu_a": mu_a, "games": len(data), "half_life": half_life,
            "teams": {t: {"att": round(att[t], 4), "def": round(dfn[t], 4), "seen": round(seen[t], 2),
                          "league": league.get(t)} for t in sorted(teams)}}


def domestic_extra() -> dict[str, list[dict]]:
    """team -> this season's domestic league, Europa and Conference League games (for rest days)."""
    out: dict[str, list[dict]] = defaultdict(list)
    names = {**DOMESTIC, **{k: v for k, v in EURO.items() if k != "uefa.champions"}}
    for code, name in names.items():
        for r in raw_rows(code):
            if r["s"] == "off" or season_of(r["d"]) < CURRENT_SEASON:
                continue
            sc = {"home": r.get("hg"), "away": r.get("ag")}
            for t, opp, venue in ((r["h"], r["a"], "H"), (r["a"], r["h"], "A")):
                out[t].append({"date": r["d"], "comp": name, "opp": opp, "venue": venue, "code": code, "id": r["id"],
                               "score": sc})
    return {t: sorted(v, key=lambda x: (x["date"], x["id"])) for t, v in sorted(out.items())}


def build(today: date | None = None) -> dict:
    today = today or date.today()
    UCL.mkdir(parents=True, exist_ok=True)
    matches, fixtures = cl_matches_and_fixtures(today)
    strength = fit_strength(strength_rows(today), today)
    (UCL / "matches.json").write_text(json.dumps(matches), encoding="utf-8")
    (UCL / "fixtures.json").write_text(json.dumps(fixtures), encoding="utf-8")
    (UCL / "strength.json").write_text(json.dumps(strength), encoding="utf-8")
    (UCL / "extra.json").write_text(json.dumps(domestic_extra()), encoding="utf-8")
    return {"matches": len(matches), "fixtures": len(fixtures), "strength_teams": len(strength["teams"]),
            "strength_games": strength["games"]}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    t0 = time.perf_counter()
    if cmd == "fetch":
        print(fetch_all())
    elif cmd == "recent":
        print(fetch_recent())
    print(build())
    print(f"done in {time.perf_counter() - t0:.1f}s")
