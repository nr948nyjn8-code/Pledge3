"""Before/after check: proves a code change did not alter any prediction, rule or bet output.

It starts the app in-process (no server needed) in a fixed, offline mode, calls every endpoint the app uses
for every upcoming fixture, and saves the exact JSON bytes. Run it once on the OLD code ("save"), change the
code, then run it on the NEW code ("check"). "IDENTICAL" means every response is byte-for-byte the same.

Usage (from the backend folder):
    python tools/compare_outputs.py save            # writes tools/baseline_outputs.json.gz
    python tools/compare_outputs.py check           # compares against it

Offline mode = a fixed date, no news / live scores / odds keys, and all internet calls blocked, so the
numbers depend only on the code and the data files (matches.json, fixtures.json, season CSVs). The app runs
on a temporary copy of the backend folder, so your real data folder is never touched.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
DEFAULT_BASELINE = BACKEND / "tools" / "baseline_outputs.json.gz"
# caches the app writes at run time; removed from the temporary copy so every run starts the same way
RUNTIME_FILES = ["rules_backtest.json", "synopses.json", "news_ai.json", "lineups_cache.json", "odds_seen.json",
                 "raw/other_comps.json", "raw/live_results.json"]


def _data_hash() -> str:
    h = hashlib.sha256()
    for p in sorted((BACKEND / "data").glob("*.json")) + sorted((BACKEND / "data" / "raw").glob("E0_*.csv")):
        if p.name in RUNTIME_FILES:
            continue
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def _setup(today: str) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="pledge_compare_"))
    shutil.copytree(BACKEND, tmp / "backend",
                    ignore=shutil.ignore_patterns("__pycache__", "web", "tools", ".env", "*.pyc"))
    for f in RUNTIME_FILES:
        (tmp / "backend" / "data" / f).unlink(missing_ok=True)
    os.environ.update({"TODAY": today, "NEWS": "0", "ESPN_LIVE": "0"})
    for k in ("ODDS_API_KEY", "ANTHROPIC_API_KEY", "FOOTBALL_DATA_KEY", "APP_PASSWORD", "WEB_DIR"):
        os.environ.pop(k, None)
    # block the internet: any call fails at once, exactly as if the feed were down
    import httpx

    def _no_net(self, request, *a, **k):
        raise httpx.ConnectError("network disabled by compare_outputs.py", request=request)
    httpx.HTTPTransport.handle_request = _no_net
    sys.path.insert(0, str(tmp / "backend"))
    return tmp


def collect(today: str) -> dict[str, dict]:
    tmp = _setup(today)
    try:
        from fastapi.testclient import TestClient
        import app.main as M
        c = TestClient(M.app)  # no "with": the start-up feed sync (internet) is not run
        out: dict[str, dict] = {}

        def call(method: str, url: str, body=None):
            r = c.request(method, url, json=body)
            out[f"{method} {url}" + (f" {json.dumps(body, sort_keys=True)}" if body is not None else "")] = {
                "status": r.status_code, "body": r.content.decode("utf-8", "replace")}
            return r

        call("GET", "/api/status")
        fx = call("GET", "/api/fixtures?days=400").json()
        call("GET", "/api/fixtures")
        call("GET", "/api/fixtures?days=10")
        ids = [f["id"] for f in fx]
        teams = sorted({t for f in fx for t in (f["home"]["name"], f["away"]["name"])})
        for q in ["", "?days=400", "?sort=value&days=400", "?sort=odds&days=400", "?sort=kickoff&days=400",
                  "?sort=rules&days=400", "?rules=true&days=400", "?tiers=banker&days=400", "?tiers=star&days=400",
                  "?min_prob=0.6&days=400", "?groups=Goals,Defence&days=400", "?drop=btts,total&days=400",
                  "?min_prob=0.7&sort=value&limit=20"]:
            call("GET", "/api/cards" + q)
        for fid in ids:
            call("GET", f"/api/matches/{fid}")
            call("GET", f"/api/cards?fixtures={fid}&sort=kickoff&days=400")
        for fid in ids[:5]:
            call("GET", f"/api/matches/{fid}/news")
            call("GET", f"/api/live/{fid}")
        call("GET", "/api/matches/does-not-exist")
        for q in ["", "?days=400"]:
            call("GET", "/api/rules" + q)
            call("GET", "/api/diary/suggestions" + q)
        for q in ["", "?days=400", f"?days=30&drop=btts&number_one={teams[0]},{teams[1]}"]:
            call("GET", "/api/plan" + q)
        call("GET", "/api/teams")
        call("GET", "/api/styles")
        call("GET", "/api/live")
        for t in teams:
            call("GET", f"/api/teams/{t}")
        markets = [("1x2", "home"), ("1x2", "draw"), ("1x2", "away"), ("btts", "yes"), ("total_2.5", "over"),
                   ("total_4.5", "under"), ("double_chance", "draw_away"), ("home_goals_0.5", "over"),
                   ("clean_sheet", "home"), ("win_to_nil", "away")]
        for i, fid in enumerate(ids):
            m1, m2 = markets[i % len(markets)], markets[(i * 3 + 1) % len(markets)]
            legs = [{"fixture_id": fid, "market": m1[0], "selection": m1[1]},
                    {"fixture_id": ids[(i + 7) % len(ids)], "market": m2[0], "selection": m2[1], "bookmaker": "bet365"}]
            if i % 4 == 0:
                legs.append({"fixture_id": fid, "market": "total_3.5", "selection": "under", "odds": 1.4})
            call("POST", "/api/slip/price", {"legs": legs, "stake": 10 if i % 2 else None})
        call("POST", "/api/slip/analyse", {"legs": [{"fixture_id": ids[0], "market": "1x2", "selection": "home"},
                                                     {"fixture_id": ids[1], "market": "btts", "selection": "yes"}]})
        for body in [{"target_odds": 3, "legs": 2}, {"target_odds": 5, "legs": 3}, {"target_odds": 20, "legs": 6, "days": 30},
                     {"target_odds": 2, "legs": 2, "tiers": ["banker"], "days": 60},
                     {"target_odds": 4, "legs": 3, "rules_only": True, "days": 60},
                     {"target_odds": 3, "legs": 3, "min_prob": 0.7, "groups": ["Goals"]},
                     {"target_odds": 6, "legs": 4, "drop_families": ["btts", "total"], "days": 30}]:
            call("POST", "/api/slip/auto", body)
        past = [m for m in M.engine().matches][-40:]
        call("POST", "/api/settle", {"legs": [{"fixture_id": "x", "date": m["date"], "home": m["home"], "away": m["away"],
                                               "market": mk, "selection": s}
                                              for m, (mk, s) in zip(past, markets * 4)]})
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def first_diff(a, b, path="$"):
    if type(a) is not type(b):
        return f"{path}: {json.dumps(a)[:120]}  ->  {json.dumps(b)[:120]}"
    if isinstance(a, dict):
        if list(a) != list(b):
            return f"{path}: keys {list(a)[:12]} -> {list(b)[:12]}"
        for k in a:
            d = first_diff(a[k], b[k], f"{path}.{k}")
            if d:
                return d
        return None
    if isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: length {len(a)} -> {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            d = first_diff(x, y, f"{path}[{i}]")
            if d:
                return d
        return None
    return None if a == b else f"{path}: {json.dumps(a)[:120]}  ->  {json.dumps(b)[:120]}"


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in ("save", "check"):
        print(__doc__)
        return 2
    mode = sys.argv[1]
    path = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_BASELINE
    t0 = time.perf_counter()
    if mode == "save":
        today = os.environ.get("COMPARE_TODAY") or date.today().isoformat()
        res = collect(today)
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump({"today": today, "data_hash": _data_hash(), "responses": res}, fh)
        print(f"Saved {len(res)} responses (date {today}) to {path} in {time.perf_counter() - t0:.1f}s")
        return 0
    if not path.exists():
        print(f"No baseline at {path}. Run 'python tools/compare_outputs.py save' on the OLD code first.")
        return 2
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        base = json.load(fh)
    if base["data_hash"] != _data_hash():
        print("WARNING: the data files changed since the baseline was saved, so differences may come from the data, "
              "not the code. Save a new baseline on the old code with the same data.")
    res = collect(base["today"])
    old = base["responses"]
    missing = sorted(set(old) - set(res))
    extra = sorted(set(res) - set(old))
    diffs = []
    for k in sorted(set(old) & set(res)):
        a, b = old[k], res[k]
        if a["status"] != b["status"] or a["body"] != b["body"]:
            try:
                why = first_diff(json.loads(a["body"]), json.loads(b["body"])) or "same JSON, different bytes"
            except ValueError:
                why = "non-JSON body differs"
            diffs.append((k, a["status"], b["status"], why))
    print(f"Compared {len(set(old) & set(res))} responses (date {base['today']}) in {time.perf_counter() - t0:.1f}s")
    for k in missing:
        print("  MISSING in new run:", k)
    for k in extra:
        print("  NEW in this run (not in baseline):", k)
    for k, s1, s2, why in diffs[:25]:
        print(f"  DIFFERENT: {k[:110]}  (status {s1} -> {s2})\n      first difference at {why}")
    if len(diffs) > 25:
        print(f"  ... and {len(diffs) - 25} more")
    if diffs or missing:
        print(f"RESULT: DIFFERENT ({len(diffs)} responses changed, {len(missing)} missing)")
        return 1
    print("RESULT: IDENTICAL - every prediction, rule and bet output is byte-for-byte the same.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
