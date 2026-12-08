"""Plain-English reasons behind each prediction.

Everything here is derived from the same numbers the model uses, so the text
always matches the probabilities shown. No AI involved: instant and free.
"""
from __future__ import annotations

from .engine import Engine


def _form(e: Engine, team: str, n: int = 10) -> dict:
    rec = e.recent(team, n)
    k = len(rec) or 1
    last5 = rec[-5:]
    return {
        "n": len(rec),
        "btts": sum(r["gf"] > 0 and r["ga"] > 0 for r in rec),
        "cs": sum(r["ga"] == 0 for r in rec),
        "blank": sum(r["gf"] == 0 for r in rec),
        "gf": sum(r["gf"] for r in rec) / k,
        "ga": sum(r["ga"] for r in rec) / k,
        "over": {l: sum(r["total"] > l for r in rec) for l in (0.5, 1.5, 2.5, 3.5, 4.5)},
        "scored_over": {l: sum(r["gf"] > l for r in rec) for l in (0.5, 1.5, 2.5)},
        "pts5": sum(3 if r["result"] == "W" else 1 if r["result"] == "D" else 0 for r in last5),
        "form5": "".join(r["result"] for r in last5),
    }


def _venue(e: Engine, team: str, venue: str, n: int = 8) -> tuple[int, int]:
    rows = [r for r in e.recent(team, 40) if r["venue"] == venue][-n:]
    return sum(r["result"] == "W" for r in rows), len(rows)


def _pct(x: float) -> str:
    return f"{round(100 * x)}%"


def _vs_avg(x: float) -> str:
    d = round((x - 1) * 100)
    if abs(d) < 4:
        return "about average"
    return f"{abs(d)}% {'above' if d > 0 else 'below'} average"


def explain(e: Engine, f: dict, lam_h: float, lam_a: float, pat: dict, probs: dict) -> dict:
    H, A = f["home"], f["away"]
    fh, fa = _form(e, H), _form(e, A)
    att_h, att_a = e.att.get(H, 0.8), e.att.get(A, 0.8)
    def_h, def_a = e.dfn.get(H, 1.2), e.dfn.get(A, 1.2)
    lg = pat["league"]
    buckets = {b["id"]: b for b in pat["patterns"] if b.get("n")}
    bh = buckets.get("home_style_vs_away_tier")
    ba = buckets.get("away_style_vs_home_tier")
    hw, hn = _venue(e, H, "H")
    aw, an = _venue(e, A, "A")
    total = lam_h + lam_a

    # ---------------------------------------------------------------- match-level factors
    factors = []
    factors.append({
        "label": "Team strength",
        "lean": "home" if att_h / def_h > att_a / def_a else "away",
        "text": (f"{H}'s attack is {_vs_avg(att_h)} and their defence concedes {_vs_avg(def_h).replace('above', 'more than').replace('below', 'less than')}. "
                 f"{A}'s attack is {_vs_avg(att_a)}, defence {_vs_avg(def_a).replace('above', 'leakier than').replace('below', 'tighter than')}."),
    })
    factors.append({
        "label": "Home advantage",
        "lean": "home",
        "text": f"Home sides have scored {lg['home_goals']:.2f} a game to {lg['away_goals']:.2f} for away sides since 2019, and the model builds that in.",
    })
    if bh or ba:
        parts = []
        if bh:
            parts.append(f"{pat['home_style']} sides at home to {pat['away_tier'].lower()} teams won {_pct(bh['home_win'])} (league {_pct(lg['home_win'])}) over {bh['n']} games")
        if ba:
            parts.append(f"{pat['away_style']} sides away at {pat['home_tier'].lower()} teams won {_pct(ba['away_win'])} (league {_pct(lg['away_win'])}) over {ba['n']} games")
        adj = []
        if abs(pat["adj_home"] - 1) >= 0.02:
            adj.append(f"{H} {'+' if pat['adj_home'] > 1 else ''}{round((pat['adj_home'] - 1) * 100)}%")
        if abs(pat["adj_away"] - 1) >= 0.02:
            adj.append(f"{A} {'+' if pat['adj_away'] > 1 else ''}{round((pat['adj_away'] - 1) * 100)}%")
        factors.append({
            "label": "Play-style matchup",
            "lean": "home" if pat["adj_home"] > pat["adj_away"] else ("away" if pat["adj_away"] > pat["adj_home"] else "neutral"),
            "text": "; ".join(parts) + (f". Expected goals nudged: {', '.join(adj)}." if adj else ". No meaningful nudge."),
        })
    ph, pa = pat["phase_home"], pat["phase_away"]
    if ph.get("n") and pa.get("n"):
        def phase_line(team, p):
            d = p["points"] - p["season_points"]
            if abs(d) < 0.15:
                return f"{team} are steady in this phase ({p['points']:.2f} pts a game)"
            return f"{team} {'pick up' if d > 0 else 'drop off'} here ({p['points']:.2f} pts a game vs {p['season_points']:.2f} overall)"
        factors.append({
            "label": pat["phase"]["label"],
            "lean": "home" if (ph["points"] - ph["season_points"]) > (pa["points"] - pa["season_points"]) else "away",
            "text": f"{phase_line(H, ph)}; {phase_line(A, pa)}. Last three seasons.",
        })
    factors.append({
        "label": "Recent form",
        "lean": "home" if fh["pts5"] > fa["pts5"] else ("away" if fa["pts5"] > fh["pts5"] else "neutral"),
        "text": f"{H} {fh['form5']} ({fh['pts5']} pts from 5), {A} {fa['form5']} ({fa['pts5']} pts from 5). Recent games carry the most weight in the ratings.",
    })
    # form weighed by who they played, and how that feeds the model (momentum)
    fm = pat.get("form") or {}
    def par_line(t, side):
        f = (fm.get(side) or {}).get("form")
        if not f or not f["n"]:
            return None
        diff = f["pts_diff"]
        tone = "above" if diff > 0.5 else "below" if diff < -0.5 else "about"
        return (f"{t} took {f['pts']} pts from {f['n']}, {tone} the {f['exp_pts']:.1f} expected against those opponents "
                f"(average table place {f['avg_opp_pos']}); goals {f['gf']}-{f['ga']} vs {f['exp_gf']:.1f}-{f['exp_ga']:.1f} expected.")
    lines = [x for x in (par_line(H, "home"), par_line(A, "away")) if x]
    if lines:
        dh = ((fm.get("home") or {}).get("form") or {}).get("pts_diff", 0)
        da = ((fm.get("away") or {}).get("form") or {}).get("pts_diff", 0)
        mh, ma = (fm.get("home") or {}).get("mult", 1), (fm.get("away") or {}).get("mult", 1)
        mom = (e.effects or {}).get("momentum") or {}
        note = (f" In past seasons a hot or cold run carried on only a little (about {mom.get('att', 0):.2f} goals per goal of "
                f"over-performance), so momentum moves the expected goals by {round(100 * (mh - 1)):+d}% and {round(100 * (ma - 1)):+d}% including rest.") if mom else ""
        factors.append({
            "label": "Form against who they played",
            "lean": "home" if dh - da > 1 else ("away" if da - dh > 1 else "neutral"),
            "text": " ".join(lines) + note,
        })
    rest_bits = []
    for t, side in ((H, "home"), (A, "away")):
        r = (fm.get(side) or {}).get("rest") or {}
        if r.get("days") is not None and r["days"] <= 30:
            bit = f"{t}: {r['days']} days since their last game ({r['last_comp']})"
            if r.get("games_8d", 0) >= 2:
                bit += f", {r['games_8d']} games in the last 8 days"
            if r.get("next_extra") and r["next_extra"]["days"] <= 4:
                bit += f", {r['next_extra']['comp']} in {r['next_extra']['days']} days"
            rest_bits.append(bit)
    if rest_bits:
        rh = ((fm.get("home") or {}).get("rest") or {}).get("days") or 99
        ra = ((fm.get("away") or {}).get("rest") or {}).get("days") or 99
        factors.append({
            "label": "Rest and schedule",
            "lean": "home" if ra <= 3 < rh else ("away" if rh <= 3 < ra else "neutral"),
            "text": "; ".join(rest_bits) + ". In past seasons short rest between league games made little difference, so this only nudges the numbers slightly.",
        })
    h2h = e.h2h(H, A, 6)
    if len(h2h) >= 3:
        w_h = sum((m["hg"] > m["ag"]) if m["home"] == H else (m["ag"] > m["hg"]) for m in h2h)
        w_a = sum((m["hg"] > m["ag"]) if m["home"] == A else (m["ag"] > m["hg"]) for m in h2h)
        goals = sum(m["hg"] + m["ag"] for m in h2h) / len(h2h)
        factors.append({
            "label": "Head to head",
            "lean": "home" if w_h > w_a else ("away" if w_a > w_h else "neutral"),
            "text": f"Last {len(h2h)} meetings: {H} {w_h} wins, {A} {w_a}, {len(h2h) - w_h - w_a} draws, {goals:.1f} goals a game. Shown for context, not used directly.",
        })
    cautions = []
    for t in (H, A):
        if e.current_style(t)[0].startswith("Unknown"):
            cautions.append(f"{t} were promoted with no Premier League history, so their numbers lean on a cautious prior.")
    if hasattr(e, "comp_cautions"):
        cautions += e.comp_cautions(H, A, f)

    p1 = probs["1x2"]
    fav = max(p1, key=p1.get)
    fav_name = {"home": H, "away": A, "draw": "a draw"}[fav]
    summary = (f"The model expects {H} {lam_h:.1f} – {lam_a:.1f} {A} and makes {fav_name} the most likely result at "
               f"{_pct(p1[fav])}. {'A high-scoring' if total >= 3.0 else 'A low-scoring' if total <= 2.4 else 'An average-scoring'} "
               f"game is expected ({total:.1f} goals vs the league's {lg['goals']:.1f}).")

    # ---------------------------------------------------------------- per-selection reasons
    def bucket_rate(key, label):
        b = bh or ba
        if not b:
            return ""
        return f" {_pct(b[key])} of {b['n']} similar matchups {label} (league {_pct(lg[key])})."

    why: dict[str, dict[str, str]] = {}
    why["1x2"] = {
        "home": f"{H} expect {lam_h:.1f} goals to {lam_a:.1f}." + (f" {pat['home_style']} sides at home to {pat['away_tier'].lower()} teams won {_pct(bh['home_win'])}." if bh else "")
                + (f" {H} won {hw} of their last {hn} at home." if hn else ""),
        "draw": f"Expected goals are {abs(lam_h - lam_a):.1f} apart; draws get likelier as that gap shrinks and in low-scoring games ({total:.1f} expected)."
                + bucket_rate("draw", "were drawn"),
        "away": f"{A} expect {lam_a:.1f} goals to {lam_h:.1f}." + (f" {pat['away_style']} sides away at {pat['home_tier'].lower()} teams won {_pct(ba['away_win'])}." if ba else "")
                + (f" {A} won {aw} of their last {an} away." if an else ""),
    }
    why["double_chance"] = {
        "home_draw": f"Wins if {H} win ({_pct(p1['home'])}) or draw ({_pct(p1['draw'])}). Safer, shorter price.",
        "draw_away": f"Wins if {A} win ({_pct(p1['away'])}) or draw ({_pct(p1['draw'])}). Safer, shorter price.",
        "home_away": f"Wins unless it's a draw ({_pct(p1['draw'])} chance).",
    }
    why["btts"] = {
        "yes": f"Both sides expect at least a goal-ish ({lam_h:.1f} and {lam_a:.1f}). BTTS landed in {fh['btts']}/{fh['n']} of {H}'s and {fa['btts']}/{fa['n']} of {A}'s last games."
               + bucket_rate("btts", "saw both score"),
        "no": f"Needs one side to blank. {H} kept {fh['cs']} and {A} kept {fa['cs']} clean sheets in their last {fh['n']}; {H} failed to score {fh['blank']} times, {A} {fa['blank']}.",
    }
    for line in (0.5, 1.5, 2.5, 3.5, 4.5):
        k = f"total_{line}"
        o = f"Expected total {total:.1f} goals (league {lg['goals']:.1f}). Over {line} hit in {fh['over'][line]}/{fh['n']} of {H}'s and {fa['over'][line]}/{fa['n']} of {A}'s last games."
        if line == 2.5:
            o += bucket_rate("over25", "went over 2.5")
        u = f"Expected total {total:.1f} goals. Under {line} landed in {fh['n'] - fh['over'][line]}/{fh['n']} of {H}'s and {fa['n'] - fa['over'][line]}/{fa['n']} of {A}'s last games."
        why[k] = {"over": o, "under": u}
    for side, team, lam, fm, opp in (("home", H, lam_h, fh, A), ("away", A, lam_a, fa, H)):
        for line in (0.5, 1.5, 2.5):
            k = f"{side}_goals_{line}"
            why[k] = {
                "over": f"{team} expect {lam:.1f} goals here. They scored more than {line} in {fm['scored_over'][line]}/{fm['n']} recent games.",
                "under": f"{team} expect {lam:.1f} goals here. They stayed under {line} in {fm['n'] - fm['scored_over'][line]}/{fm['n']} recent games.",
            }
    why["clean_sheet"] = {
        "home": f"{A} expect {lam_a:.1f} goals. {H} kept {fh['cs']} clean sheets and {A} blanked {fa['blank']} times in their last {fh['n']}.",
        "away": f"{H} expect {lam_h:.1f} goals. {A} kept {fa['cs']} clean sheets and {H} blanked {fh['blank']} times in their last {fa['n']}.",
    }
    why["win_to_nil"] = {
        "home": f"Needs {H} to win and keep a clean sheet: harder than either alone. {H} expect {lam_h:.1f}, {A} {lam_a:.1f}.",
        "away": f"Needs {A} to win and keep a clean sheet: harder than either alone. {A} expect {lam_a:.1f}, {H} {lam_h:.1f}.",
    }
    return {"summary": summary, "factors": factors, "cautions": cautions, "why": why}
