"""Champions League backtest (goals-based markets only). Offline: uses the committed data/ucl files.

    cd backend
    python tools/backtest_ucl.py

1. Andre's rules, point-in-time, on the 36-team league-phase seasons (2024/25, 2025/26; knockouts too),
   split by league phase and knockouts, against how often each pick landed in every eligible game.
2. The model's own goals picks (totals, both teams to score, team to score), with team strength re-fitted
   before every matchday from the games played up to then. "Safe" = model 72%+, "medium" = 55-72%, as in My plan.
3. Is the cross-league strength any better than rating teams on Champions League games alone?

There are no odds in this backtest (no free Champions League odds history), so it says nothing about profit.
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import comp as comp_mod  # noqa: E402
from app import rules as rules_mod  # noqa: E402
from app import ucl_data as U  # noqa: E402
from app.engine import PRED, Engine  # noqa: E402
from app.form import SeasonState  # noqa: E402

GOALS = [("total_1.5", "over"), ("total_1.5", "under"), ("total_2.5", "over"), ("total_2.5", "under"),
         ("total_3.5", "over"), ("total_3.5", "under"), ("total_4.5", "under"), ("btts", "yes"), ("btts", "no"),
         ("home_goals_0.5", "over"), ("away_goals_0.5", "over"), ("home_goals_1.5", "over"), ("away_goals_1.5", "over")]
KO = {"knockout-round-playoffs", "round-of-16", "quarterfinals", "semifinals", "final"}
GOAL_MARKETS = ("total_", "btts", "home_goals_", "away_goals_")


def pct(h, n):
    return f"{h}/{n} = {100 * h / n:.0f}%" if n else "0/0"


def rules_by_stage(ms):
    rec = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    base = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    with comp_mod.use("UCL"):
        T = rules_mod.thresholds()
        for season in sorted({m["season"] for m in ms}):
            st = SeasonState(season)
            for m in sorted((m for m in ms if m["season"] == season), key=lambda m: m["date"]):
                h, a = m["home"], m["away"]
                part = "knockouts" if m["stage"] in KO else "league phase"
                if st.played(h) >= T["min_games"] and st.played(a) >= T["min_games"]:
                    for mk, sel in GOALS:
                        base[part][(mk, sel)][0] += PRED[mk][sel](m["hg"], m["ag"])
                        base[part][(mk, sel)][1] += 1
                    for r in rules_mod.evaluate(st, h, a):
                        if r["tier"] == "weigh":
                            continue
                        for mk, sel in r["picks"]:
                            if not mk.startswith(GOAL_MARKETS):
                                continue
                            k = (r["id"], mk, sel)
                            rec[part][k][0] += PRED[mk][sel](m["hg"], m["ag"])
                            rec[part][k][1] += 1
                st.add(m)
    return rec, base


def probs(lh, la):
    g = Engine.grid(lh, la)
    return {(mk, sel): Engine.joint(g, [PRED[mk][sel]]) for mk, sel in GOALS + [("1x2", "home"), ("1x2", "draw"), ("1x2", "away")]}


def model_backtest(ms, allrows, seasons):
    cl_rows = [r for r in allrows if r[5] == "uefa.champions"]
    test = sorted((m for m in ms if m["season"] in seasons and m["stage"] != "group-stage"), key=lambda m: m["date"])
    fits, last, out = {}, None, []
    for m in test:
        d = m["date"]
        if last is None or (date.fromisoformat(d) - date.fromisoformat(last)).days > 3:
            t = date.fromisoformat(d)
            fits = {"joint": U.fit_strength([r for r in allrows if r[0] < d], t, iters=80),
                    "cl_only": U.fit_strength([r for r in cl_rows if r[0] < d], t, iters=80)}
            w = [(x["hg"], x["ag"], 0.5 ** ((t - date.fromisoformat(x["date"])).days / 180)) for x in ms if x["date"] < d]
            sw = sum(x[2] for x in w)
            muh, mua = sum(x[0] * x[2] for x in w) / sw, sum(x[1] * x[2] for x in w) / sw
            part = {x for y in ms if y["season"] == m["season"] for x in (y["home"], y["away"])}
            last = d
        row = {"m": m}
        for k, fit in fits.items():
            T = fit["teams"]

            def get(team):
                return (T[team]["att"], T[team]["def"]) if team in T else (0.78, 1.25)
            ma = statistics.mean(get(x)[0] for x in part)
            md = statistics.mean(get(x)[1] for x in part)
            lh = muh * get(m["home"])[0] / ma * get(m["away"])[1] / md
            la = mua * get(m["away"])[0] / ma * get(m["home"])[1] / md
            row[k] = probs(lh, la)
        out.append(row)
    return out


def main():
    ms = json.loads((U.UCL / "matches.json").read_text(encoding="utf-8"))
    lp_seasons = [m for m in ms if m["season"] >= 2024]
    print("Champions League backtest (90-minute scores; data/ucl built", json.loads((U.UCL / "strength.json").read_text())["today"], ")\n")

    print("1) Andre's rules (goals picks), point-in-time, 2024/25 and 2025/26 (+ 2026/27 so far)")
    rec, base = rules_by_stage(lp_seasons)
    for part in ("league phase", "knockouts"):
        n_games = max((v[1] for v in base[part].values()), default=0)
        print(f"   {part}: {n_games} eligible games (both sides 5+ games played)")
        for (rid, mk, sel), (h, n) in sorted(rec[part].items(), key=lambda x: -x[1][1]):
            bh, bn = base[part][(mk, sel)]
            print(f"     {rid:28s} {mk}|{sel:6s} {pct(h, n):>16s}   all eligible games {pct(bh, bn)}")
    tot = defaultdict(lambda: [0, 0])
    for part in rec:
        for (rid, mk, sel), (h, n) in rec[part].items():
            tot[(mk, sel)][0] += h
            tot[(mk, sel)][1] += n
    allb = defaultdict(lambda: [0, 0])
    for part in base:
        for k, (h, n) in base[part].items():
            allb[k][0] += h
            allb[k][1] += n
    h = sum(v[0] for v in tot.values())
    n = sum(v[1] for v in tot.values())
    exp = sum(v[1] * allb[k][0] / allb[k][1] for k, v in tot.items() if allb[k][1])
    print(f"   ALL rule goals picks: {pct(h, n)}; the same picks in every eligible game would have landed {100 * exp / max(n, 1):.0f}%")

    print("\n2) The model's goals picks (strength re-fitted before every matchday)")
    allrows = U.strength_rows(date(2100, 1, 1))
    rows = model_backtest(ms, allrows, {2024, 2025, 2026})
    for label, lo, hi in (("safe (72%+)", 0.72, 1.01), ("medium (55-72%)", 0.55, 0.72)):
        for part in ("league phase", "knockouts", "all"):
            hits = n = 0
            ps = []
            for r in rows:
                m = r["m"]
                if part != "all" and ((m["stage"] in KO) != (part == "knockouts")):
                    continue
                for k in GOALS:
                    p = r["joint"][k]
                    if lo <= p < hi:
                        n += 1
                        ps.append(p)
                        hits += PRED[k[0]][k[1]](m["hg"], m["ag"])
            print(f"   {label:16s} {part:13s} {pct(hits, n):>18s}  (model said {100 * statistics.mean(ps) if ps else 0:.0f}% on average)")
    print("   by market (all games, model 55%+):")
    for k in GOALS:
        hits = n = 0
        ps = []
        for r in rows:
            p = r["joint"][k]
            if p >= 0.55:
                n += 1
                ps.append(p)
                hits += PRED[k[0]][k[1]](r["m"]["hg"], r["m"]["ag"])
        if n:
            print(f"     {k[0] + '|' + k[1]:22s} {pct(hits, n):>16s}  (model {100 * statistics.mean(ps):.0f}%)")

    print("\n3) Cross-league strength vs Champions League games alone (lower log loss = better)")
    for part in ("league phase", "knockouts", "all"):
        sel = [r for r in rows if part == "all" or ((r["m"]["stage"] in KO) == (part == "knockouts"))]
        if not sel:
            continue
        res = {}
        for k in ("joint", "cl_only"):
            ll1 = ll25 = 0.0
            for r in sel:
                m = r["m"]
                out = "home" if m["hg"] > m["ag"] else "draw" if m["hg"] == m["ag"] else "away"
                ll1 -= math.log(max(r[k][("1x2", out)], 1e-9))
                o = m["hg"] + m["ag"] > 2.5
                p = r[k][("total_2.5", "over")]
                ll25 -= math.log(max(p if o else 1 - p, 1e-9))
            res[k] = (ll1 / len(sel), ll25 / len(sel))
        print(f"   {part:13s} {len(sel):4d} games   result: cross-league {res['joint'][0]:.3f} vs CL-only {res['cl_only'][0]:.3f}"
              f"   over 2.5: cross-league {res['joint'][1]:.3f} vs CL-only {res['cl_only'][1]:.3f}")


if __name__ == "__main__":
    main()
