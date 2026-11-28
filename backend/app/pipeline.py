"""Data pipeline: download free Premier League data and normalise it.

Sources (all free, no key):
  * football-data.co.uk results + match stats, via the public GitHub mirror
    github.com/datasets/football-datasets (2019/20 onwards)
  * openfootball football.json for the current season's fixtures and scores

Run:  python -m app.pipeline         (writes data/matches.json, data/fixtures.json)
"""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import date
from pathlib import Path

import httpx

from .teams import canon

DATA = Path(__file__).resolve().parent.parent / "data"
RAW = DATA / "raw"

HIST_URL = "https://raw.githubusercontent.com/datasets/football-datasets/main/datasets/premier-league/season-{code}.csv"
OPENFOOTBALL_URL = "https://raw.githubusercontent.com/openfootball/football.json/master/{season}/en.1.json"

HIST_SEASONS = [2019, 2020, 2021, 2022, 2023, 2024, 2025]  # season start years
CURRENT_SEASON = 2026

INT_COLS = {
    "FTHG": "hg", "FTAG": "ag", "HTHG": "hthg", "HTAG": "htag",
    "HS": "hs", "AS": "as", "HST": "hst", "AST": "ast", "HF": "hf", "AF": "af",
    "HC": "hc", "AC": "ac", "HY": "hy", "AY": "ay", "HR": "hr", "AR": "ar",
}


def season_code(start: int) -> str:
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def season_label(start: int) -> str:
    return f"{start}/{(start + 1) % 100:02d}"


def _get(url: str) -> str:
    r = httpx.get(url, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.text


def fetch(force: bool = False) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for s in HIST_SEASONS:
        out = RAW / f"E0_{season_code(s)}.csv"
        if force or not out.exists():
            out.write_text(_get(HIST_URL.format(code=season_code(s))), encoding="utf-8")
            print("downloaded", out.name)
    of = RAW / f"openfootball_{season_code(CURRENT_SEASON)}.json"
    # current season changes every week, so always refresh it when online
    try:
        of.write_text(_get(OPENFOOTBALL_URL.format(season=f"{CURRENT_SEASON}-{(CURRENT_SEASON + 1) % 100:02d}")), encoding="utf-8")
        print("downloaded", of.name)
    except Exception as e:  # keep the cached copy
        print("could not refresh current season:", e, file=sys.stderr)


def _parse_date(s: str) -> str:
    s = s.strip()
    if "-" in s:
        return s[:10]
    d, m, y = s.split("/")
    y = int(y)
    if y < 100:
        y += 2000
    return f"{y:04d}-{int(m):02d}-{int(d):02d}"


def build(today: date | None = None) -> tuple[list[dict], list[dict]]:
    today = today or date.today()
    matches: list[dict] = []
    for s in HIST_SEASONS:
        path = RAW / f"E0_{season_code(s)}.csv"
        text = path.read_text(encoding="utf-8-sig")
        for row in csv.DictReader(io.StringIO(text)):
            if not row.get("HomeTeam") or not row.get("FTHG"):
                continue
            m = {
                "date": _parse_date(row["Date"]),
                "season": s,
                "home": canon(row["HomeTeam"]),
                "away": canon(row["AwayTeam"]),
                "has_stats": True,
            }
            for src, dst in INT_COLS.items():
                v = row.get(src, "")
                m[dst] = int(float(v)) if v not in ("", None) else None
            matches.append(m)

    fixtures: list[dict] = []
    of = json.loads((RAW / f"openfootball_{season_code(CURRENT_SEASON)}.json").read_text(encoding="utf-8"))
    for x in of["matches"]:
        home, away = canon(x["team1"]), canon(x["team2"])
        sc = x.get("score")
        if isinstance(sc, dict) and sc.get("ft"):
            m = {
                "date": x["date"], "season": CURRENT_SEASON, "home": home, "away": away,
                "has_stats": False, "hg": sc["ft"][0], "ag": sc["ft"][1],
            }
            if sc.get("ht"):
                m["hthg"], m["htag"] = sc["ht"]
            matches.append(m)
        elif x["date"] >= today.isoformat():
            fixtures.append({
                "id": f"{x['date']}-{home}-{away}".replace(" ", "_").replace("'", ""),
                "date": x["date"], "time": x.get("time", ""), "round": x.get("round", ""),
                "home": home, "away": away,
            })
    # results from the live feed (ESPN / football-data.org) are fresher than openfootball's
    from .live import load_results  # local import: live imports engine, which imports this module
    live = {(r["home"], r["away"]): r for r in load_results()}
    if live:
        matches = [m for m in matches if not (m["season"] == CURRENT_SEASON and (m["home"], m["away"]) in live)]
        for r in live.values():
            matches.append({"season": CURRENT_SEASON, "has_stats": False, **r})
        # keep today's games as fixtures so live views and slips can still find them
        fixtures = [f for f in fixtures if (f["home"], f["away"]) not in live or f["date"] >= today.isoformat()]
    matches.sort(key=lambda m: m["date"])
    fixtures.sort(key=lambda f: (f["date"], f["time"]))
    return matches, fixtures


def rebuild() -> None:
    """Rebuild matches/fixtures from the files already on disk (no downloads)."""
    matches, fixtures = build()
    (DATA / "matches.json").write_text(json.dumps(matches), encoding="utf-8")
    (DATA / "fixtures.json").write_text(json.dumps(fixtures), encoding="utf-8")


def run(force: bool = False) -> None:
    try:
        fetch(force)
    except Exception as e:
        print("fetch failed, using cached raw files:", e, file=sys.stderr)
    matches, fixtures = build()
    DATA.mkdir(exist_ok=True)
    (DATA / "matches.json").write_text(json.dumps(matches), encoding="utf-8")
    (DATA / "fixtures.json").write_text(json.dumps(fixtures), encoding="utf-8")
    print(f"{len(matches)} matches, {len(fixtures)} upcoming fixtures")


if __name__ == "__main__":
    run(force="--force" in sys.argv)
