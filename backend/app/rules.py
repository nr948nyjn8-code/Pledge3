"""Andre's betting rulebook as code.

Each rule is turned into a test on this season's numbers (see THRESHOLDS), flags
the matches it applies to, suggests the bets it backs (and any it says to leave
off), and carries two records: Andre's own tally and a backtest of the same test
on every Premier League season since 2019/20, using only the games played
before each match.
"""
from __future__ import annotations

from collections import defaultdict

from . import comp as comp_mod
from .engine import NO_STYLE, PRED
from .form import BANDS, SeasonState, rest_bucket

# Every number the rules use, in one place, so they are easy to tune.
THRESHOLDS = {
    "min_games": 5,              # each side must have played this many league games
    "strong_attack": 1.20,       # scores 20%+ more than the league average
    "not_strong_attack": 1.15,
    "leaky_defence": 1.25,       # concedes 25%+ more than average
    "compact_defence": 0.85,     # concedes 15%+ less than average
    "need_zone_top": 6,          # places 1-6: title and Europe race
    "need_zone_bottom": 16,      # places 16-20: relegation fight
    "need_margin": 3,            # or within this many points of those zones
    "better_side_places": 5,     # rule 4: away side at least 5 places higher...
    "better_side_ppg": 0.4,      # ...and 0.4 points a game better
    "poor_home_ppg": 1.0,        # genuinely poor at home: at most a point a game at home
    "poor_home_win_rate": 0.25,  # and wins no more than a quarter of home games (patchy sides don't count)
    "poor_home_min": 4,          # home games needed to judge
    "strong_home_ppg": 2.0,
    "chaotic_home_total": 3.2,   # average goals in their home games
    "chaotic_home_btts": 0.6,
    "coin_flip_top": 0.45,       # favourite under 45%, or...
    "coin_flip_gap": 0.08,       # ...top two outcomes within 8 points
    "star_style_gap": 0.04,      # style nudge favouring the underdog by 4%+
    "damage_places": 8,          # damage limitation: away side 8+ places lower...
    "damage_ppg": 0.8,           # ...and 0.8+ points a game worse than the home side
    "patchy_home_ppg_lo": 1.0,   # patchy home side: more than a point a game at home...
    "patchy_home_ppg_hi": 1.6,   # ...but under 1.6, and
    "patchy_home_win_hi": 0.45,  # wins under 45% of home games (so not genuinely poor, not strong)
}
T = THRESHOLDS

# Champions League: same rules, with the table-place numbers scaled to a 36-team league phase
# (top 8 go straight through, 25th and below are out). Every other number is the Premier League one.
UCL_THRESHOLDS = {
    **THRESHOLDS,
    "need_zone_top": 8,          # places 1-8: race for the automatic last-16 spots
    "need_zone_bottom": 23,      # places 23-36: fight to stay in (25th and below are out)
    "better_side_places": 9,     # 5 of 20 places, scaled to 36 teams
    "damage_places": 14,         # 8 of 20 places, scaled to 36 teams
}


def thresholds() -> dict:
    """The rule numbers for the competition this request is about."""
    return THRESHOLDS if comp_mod.is_pl() else UCL_THRESHOLDS

TIER_INFO = {
    "banker": ("BANKER", "Biggest stakes"),
    "rule": ("RULE", "Filed rule"),
    "star": ("★", "Style points against the odds or table"),
    "weigh": ("WEIGH", "Weigh, not a rule yet"),
    "watch": ("WATCH", "Watch list"),
    "warn": ("CAUTION", "Keep off the slip"),
}

RULES = [
    # PROPOSAL (changes picks): downgraded from banker. Backtest 2020/21-2025/26: Under 4.5 landed 85.8% (548 bets)
    # against 83.2% for every game, and at the usual short prices that loses about 2-3%. See tools/backtest.py.
    {"id": "banker_under45", "tier": "rule", "title": "Under 4.5 in both-need-it games",
     "desc": "Both sides need the points and neither has a strong attack. Leave Over 1.5 off these. "
             "Backtest: only slightly better than an average game, so no longer a banker.",
     "your_record": "10/10",
     "test": "Both sides in places 1-6 or 16-20 (or within 3 points of them), and neither scores 15%+ more than average."},
    {"id": "banker_rule4", "tier": "banker", "title": "Rule 4: better side away at a genuinely poor home side",
     "desc": "Back the away side's win or draw and low goals. Patchy home sides don't count.",
     "your_record": None,
     "test": "Away side 5+ places higher and 0.4+ points a game better; home side takes at most a point a game at home and wins a quarter or fewer of home games (4+ played)."},
    {"id": "rule_strong_home_compact", "tier": "rule", "title": "Strong home side v compact away defence",
     "desc": "Back goals, not the result.", "your_record": None,
     "test": "Home side takes 2+ points a game at home; away side concedes 15%+ less than average."},
    # PROPOSAL (changes picks): moved to the watch list. Backtest: Over 2.5 lost 13% at Bet365 (308 bets), in both halves.
    {"id": "rule_chaotic_home", "tier": "watch", "title": "Chaotic home side",
     "desc": "Back goals in their home games, even against strong teams.", "your_record": None,
     "test": "Their home games average 3.2+ goals and both teams score in 60%+ of them (4+ home games)."},
    {"id": "rule_safe_under", "tier": "rule", "title": "Safe under",
     "desc": "Under 4.5 is the standard under line.", "your_record": None,
     "test": "Shown on every Under 4.5 pick."},
    {"id": "star", "tier": "star", "title": "★ Style against the odds",
     "desc": "The play-style matchup points the other way to the odds or the table.", "your_record": "3/3 (small sample)",
     "test": "The style nudge favours the side the odds (or the table) make the underdog by 4%+."},
    {"id": "coin_flip", "tier": "warn", "title": "Coin flip",
     "desc": "Keep coin flips off the wins slip.", "your_record": None,
     "test": "Favourite under 45%, or the top two results within 8 points."},
    {"id": "weigh_striker", "tier": "weigh", "title": "Missing main striker",
     "desc": "Weakens the goals markets (Galatasaray without Osimhen finished 1-0).", "your_record": None,
     "test": "Automatic from injury news: the side's top expected-goals player (20%+ of their xG) is injured, suspended or 50%+ likely to miss out (Fantasy Premier League feed). Line-ups about an hour before kick-off in the Live view confirm it."},
    {"id": "weigh_motivation", "tier": "weigh", "title": "Motivation",
     "desc": "Trying not to get battered (fewer goals), evenly matched and needing it (tight), or desperate (open).",
     "your_record": None, "test": "Read from the table, the gap in quality and recent results."},
    {"id": "weigh_same_style", "tier": "weigh", "title": "Two teams of similar style",
     "desc": "Factor that in.", "your_record": None, "test": "Both sides have the same play-style tag."},
    {"id": "watch_attack_v_leaky", "tier": "watch", "title": "Strong attack v leaky defence: back goals",
     "desc": "Over 2.5.", "your_record": "3/4 (Como missed)",
     "test": "One side scores 20%+ more than average and the other concedes 25%+ more."},
    {"id": "watch_two_attacking", "tier": "watch", "title": "Two attacking sides: Over 2.5",
     "desc": "", "your_record": "0/1 (Arsenal v Dortmund missed)",
     "test": "Both sides score 20%+ more than average."},
    {"id": "watch_damage_limitation", "tier": "watch", "title": "Damage-limitation away side: fewer goals",
     "desc": "A clearly weaker side away at a strong one sets up not to get battered. Under 3.5.", "your_record": None,
     "test": "Away side 8+ places lower and 0.8+ points a game worse than the home side."},
    {"id": "watch_patchy_home", "tier": "watch", "title": "Better side away at a patchy home side",
     "desc": "Rule 4 leaves patchy home sides out. This tracks whether the away win or draw still works there.",
     "your_record": None,
     "test": "Rule 4's away-side test, but the home side takes 1.0 to 1.6 points a game at home and wins under 45% (4+ played)."},
    {"id": "watch_new_manager", "tier": "watch", "title": "New-manager lift",
     "desc": "", "your_record": "1 for (Lyon), 3 against (Pochettino, Lens, Palace)",
     "test": "From the news: a manager-change headline about the side in the last 6 weeks (BBC Sport, Google News). Check it is a real new appointment."},
]
RULE_BY_ID = {r["id"]: r for r in RULES}

# the bets each rule backs (market, selection), and any it says to leave off
PICKS = {
    "banker_under45": ([("total_4.5", "under")], [("total_1.5", "over")]),
    # PROPOSAL (changes picks): Under 3.5 dropped from Rule 4. Backtest: it landed 64% vs 67% for every game
    # (estimated -8%), while the away-or-draw leg made +4.3% at Bet365 (223 bets, +4.7% / +3.9% in each half).
    "banker_rule4": ([("double_chance", "draw_away")], []),
    "rule_strong_home_compact": ([("total_1.5", "over"), ("home_goals_0.5", "over")], [("1x2", "home")]),
    "rule_chaotic_home": ([("total_2.5", "over"), ("btts", "yes")], []),
    "watch_attack_v_leaky": ([("total_2.5", "over")], []),
    "watch_two_attacking": ([("total_2.5", "over")], []),
    "watch_damage_limitation": ([("total_3.5", "under")], []),
    "watch_patchy_home": ([("double_chance", "draw_away")], []),
}


def _need(st: SeasonState, t: str) -> str | None:
    """Why a side needs the points: 'title/Europe race' or 'relegation fight', else None."""
    pos, tb = st.pos(t), st.table()
    c = comp_mod.cfg()
    if not pos or len(tb) < c["min_table"]:
        return None
    if not comp_mod.is_pl() and st.played(t) >= c["games"]:
        return None  # Champions League league phase finished: no table race left
    pts = tb[pos - 1]["pts"]
    top_line = st.pts_at(thresholds()["need_zone_top"])
    bottom_line = st.pts_at(thresholds()["need_zone_bottom"])
    if pos <= thresholds()["need_zone_top"] or (top_line is not None and pts >= top_line - thresholds()["need_margin"]):
        return c["need_labels"][0]
    if pos >= thresholds()["need_zone_bottom"] or (bottom_line is not None and pts <= bottom_line + thresholds()["need_margin"]):
        return c["need_labels"][1]
    return None


def _ord(n: int | None) -> str:
    if n is None:
        return "?"
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{round(100 * x)}%"


def evaluate(st: SeasonState, home: str, away: str, ctx: dict | None = None) -> list[dict]:
    """Rules that fire for this match. ctx (optional, live only): probs, best, patterns, styles."""
    ctx = ctx or {}
    out: list[dict] = []
    if st.played(home) < thresholds()["min_games"] or st.played(away) < thresholds()["min_games"]:
        return out

    def fire(rid: str, text: str, **extra):
        picks, avoid = PICKS.get(rid, ([], []))
        out.append({"id": rid, "tier": RULE_BY_ID[rid]["tier"], "title": RULE_BY_ID[rid]["title"],
                    "text": text, "picks": [list(p) for p in picks], "avoid": [list(a) for a in avoid], **extra})

    ah, aa, dh, da = st.att(home), st.att(away), st.dfn(home), st.dfn(away)
    ph, pa = st.pos(home), st.pos(away)
    hr, ar = st.rec(home), st.rec(away)
    hh, aw = st.rec(home, "H"), st.rec(away, "A")

    # banker 1
    nh, na = _need(st, home), _need(st, away)
    if nh and na and ah < thresholds()["not_strong_attack"] and aa < thresholds()["not_strong_attack"]:
        fire("banker_under45",
             f"Both need it ({home} {_ord(ph)}, {nh}; {away} {_ord(pa)}, {na}) and neither attack is strong "
             f"({hr['gfpg']} and {ar['gfpg']} goals a game). Leave Over 1.5 off.")

    # banker 2: rule 4
    if (ph - pa >= thresholds()["better_side_places"] and (ar["ppg"] or 0) - (hr["ppg"] or 0) >= thresholds()["better_side_ppg"]
            and hh["p"] >= thresholds()["poor_home_min"] and (hh["ppg"] or 0) <= thresholds()["poor_home_ppg"]
            and hh["w"] / hh["p"] <= thresholds()["poor_home_win_rate"]):
        fire("banker_rule4",
             f"{away} ({_ord(pa)}, {ar['ppg']} pts a game) visit {home} ({_ord(ph)}), who are genuinely poor at home: "
             f"{hh['w']}W {hh['d']}D {hh['l']}L, {hh['ppg']} pts a game, {hh['gf']}-{hh['ga']} goals.")

    # watch list: damage limitation and patchy home sides
    if pa - ph >= thresholds()["damage_places"] and (hr["ppg"] or 0) - (ar["ppg"] or 0) >= thresholds()["damage_ppg"]:
        fire("watch_damage_limitation",
             f"{away} ({_ord(pa)}, {ar['ppg']} pts a game) visit {home} ({_ord(ph)}, {hr['ppg']}): expect them to sit deep.")
    if (ph - pa >= thresholds()["better_side_places"] and (ar["ppg"] or 0) - (hr["ppg"] or 0) >= thresholds()["better_side_ppg"]
            and hh["p"] >= thresholds()["poor_home_min"] and thresholds()["patchy_home_ppg_lo"] < (hh["ppg"] or 0) < thresholds()["patchy_home_ppg_hi"]
            and hh["w"] / hh["p"] < thresholds()["patchy_home_win_hi"]):
        fire("watch_patchy_home",
             f"{away} ({_ord(pa)}) visit {home} ({_ord(ph)}), who are patchy at home: {hh['w']}W {hh['d']}D {hh['l']}L, "
             f"{hh['ppg']} pts a game. Not a Rule 4 banker; tracked to see if it works anyway.")

    # filed rule 4: strong home v compact away defence
    if hh["p"] >= 3 and (hh["ppg"] or 0) >= thresholds()["strong_home_ppg"] and da <= thresholds()["compact_defence"]:
        fire("rule_strong_home_compact",
             f"{home} take {hh['ppg']} pts a game at home; {away} concede only {ar['gapg']} a game. "
             f"Back goals, skip the result.")

    # filed rule 5: chaotic home side
    if hh["p"] >= thresholds()["poor_home_min"] and (hh["avg_total"] or 0) >= thresholds()["chaotic_home_total"] and (hh["btts"] or 0) >= thresholds()["chaotic_home_btts"]:
        fire("rule_chaotic_home",
             f"{home}'s home games average {hh['avg_total']} goals and both teams scored in {_pct(hh['btts'])} of them.")

    # watch list
    if (ah >= thresholds()["strong_attack"] and da >= thresholds()["leaky_defence"]) or (aa >= thresholds()["strong_attack"] and dh >= thresholds()["leaky_defence"]):
        a, d = (home, away) if ah >= thresholds()["strong_attack"] and da >= thresholds()["leaky_defence"] else (away, home)
        fire("watch_attack_v_leaky", f"{a} score {st.rec(a)['gfpg']} a game; {d} concede {st.rec(d)['gapg']} a game.")
    if ah >= thresholds()["strong_attack"] and aa >= thresholds()["strong_attack"]:
        fire("watch_two_attacking", f"Both attack well: {hr['gfpg']} and {ar['gfpg']} goals a game.")

    # live-only checks need the model / odds / styles
    probs = ctx.get("probs")
    if probs:
        p = probs["1x2"]
        top = sorted(p.values(), reverse=True)
        if top[0] < thresholds()["coin_flip_top"] or top[0] - top[1] < thresholds()["coin_flip_gap"]:
            fire("coin_flip", f"Too close to call: {home} {_pct(p['home'])}, draw {_pct(p['draw'])}, {away} {_pct(p['away'])}. "
                              f"Keep the result off the wins slip.", avoid_markets=["1x2"])

    pat = ctx.get("patterns")
    if pat:
        best = ctx.get("best") or {}
        if best.get("home") and best.get("away"):
            fav = "home" if best["home"]["price"] < best["away"]["price"] else "away"
            by = "odds"
        else:
            fav = "home" if ph < pa else "away"
            by = "table"
        dog = "away" if fav == "home" else "home"
        nudge = {"home": pat.get("adj_home", 1.0), "away": pat.get("adj_away", 1.0)}
        if nudge[dog] - nudge[fav] >= thresholds()["star_style_gap"]:
            dname, fname = (home, away) if dog == "home" else (away, home)
            fire("star", f"The {by} favour {fname}, but the style matchup leans {dname} "
                         f"({pat['home_style'] if dog == 'home' else pat['away_style']} sides do "
                         f"{round(100 * (nudge[dog] - 1)):+d}% better than expected in this matchup).",
                 side=dog)
        if pat.get("home_style") and pat["home_style"] == pat.get("away_style") and pat["home_style"] not in NO_STYLE:
            same = next((x for x in pat.get("patterns", []) if x["id"] == "style_vs_style"), None)
            extra = (f" When these styles have met: {same['avg_goals']} goals a game, both scored {_pct(same['btts'])}."
                     if same and same.get("n") else "")
            fire("weigh_same_style", f"Both are {pat['home_style']}.{extra}")

    # motivation read (weigh only)
    mot = motivation(st, home, away, probs)
    if mot:
        fire("weigh_motivation", mot)
    return out


def motivation(st: SeasonState, home: str, away: str, probs: dict | None) -> str | None:
    bits = []
    nh, na = _need(st, home), _need(st, away)
    left = comp_mod.cfg()["games"] - max(st.played(home), st.played(away))
    for t, need in ((home, nh), (away, na)):
        r = st.rec(t, last=6)
        if need == comp_mod.cfg()["need_labels"][1] and (left <= comp_mod.cfg()["desperate_left"] or "W" not in r["results"]):
            bits.append(f"{t} look desperate ({_ord(st.pos(t))}, {r['results'] or 'no'} in their last {r['p']}): expect them to open up.")
    if probs:
        p = probs["1x2"]
        if p["away"] < 0.2:
            bits.append(f"{away} are big outsiders and may set up not to get battered: fewer goals.")
        elif p["home"] < 0.2:
            bits.append(f"{home} are big outsiders at home and may sit deep: fewer goals.")
        elif nh and na and abs(p["home"] - p["away"]) < 0.12:
            bits.append("Evenly matched and both need it: likely tight.")
    return " ".join(bits) or None


def annotate(rules_fired: list[dict], market: str, sel: str) -> list[dict]:
    """Rules backing (or warning against) one selection, for bet-card chips."""
    out = []
    for r in rules_fired:
        if [market, sel] in r["picks"]:
            out.append({"id": r["id"], "tier": r["tier"], "label": TIER_INFO[r["tier"]][0], "title": r["title"], "against": False})
        elif [market, sel] in r["avoid"] or market in r.get("avoid_markets", []):
            out.append({"id": r["id"], "tier": r["tier"], "label": "LEAVE OFF" if r["tier"] != "warn" else "COIN FLIP",
                        "title": r["title"], "against": True})
        elif r["id"] == "star" and market in ("1x2", "double_chance"):
            side = r.get("side")
            if (market == "1x2" and sel == side) or (market == "double_chance" and side in sel.split("_")):
                out.append({"id": "star", "tier": "star", "label": "★", "title": r["title"], "against": False})
    if market == "total_4.5" and sel == "under":
        out.append({"id": "rule_safe_under", "tier": "rule", "label": "SAFE UNDER", "title": "Safe under", "against": False})
    return out


# ---------------------------------------------------------------------- backtest
def backtest(matches: list[dict]) -> dict:
    """Run the rules (and estimate schedule and momentum effects) point-in-time over every season.

    Returns {"rules": {id: {...}}, "momentum": {...}, "rest": {...}}.
    """
    by_season = defaultdict(list)
    for m in matches:
        by_season[m["season"]].append(m)
    rec = defaultdict(lambda: {"fired": 0, "picks": defaultdict(lambda: [0, 0]), "avoid": defaultdict(lambda: [0, 0])})
    mom_x, mom_y = {"att": [], "def": []}, {"att": [], "def": []}
    rest = defaultdict(lambda: {"att_a": 0.0, "att_e": 0.0, "def_a": 0.0, "def_e": 0.0, "n": 0})
    tracked = {f"{mk}|{sel}" for ps, avs in PICKS.values() for mk, sel in ps + avs}
    base = defaultdict(lambda: [0, 0])

    for season, ms in sorted(by_season.items()):
        ms = sorted(ms, key=lambda m: m["date"])
        st = SeasonState(season)
        for m in ms:
            h, a = m["home"], m["away"]
            if st.played(h) >= thresholds()["min_games"] and st.played(a) >= thresholds()["min_games"]:
                for k in tracked:
                    mk, sel = k.split("|")
                    base[k][0] += PRED[mk][sel](m["hg"], m["ag"])
                    base[k][1] += 1
                # rules
                for r in evaluate(st, h, a):
                    if r["tier"] == "weigh":
                        continue
                    rec[r["id"]]["fired"] += 1
                    for mk, sel in r["picks"]:
                        hit = PRED[mk][sel](m["hg"], m["ag"])
                        rec[r["id"]]["picks"][f"{mk}|{sel}"][0] += hit
                        rec[r["id"]]["picks"][f"{mk}|{sel}"][1] += 1
                    for mk, sel in r["avoid"]:
                        hit = PRED[mk][sel](m["hg"], m["ag"])
                        rec[r["id"]]["avoid"][f"{mk}|{sel}"][0] += hit
                        rec[r["id"]]["avoid"][f"{mk}|{sel}"][1] += 1
                # momentum: does over/under-performance in the last 6 carry into the next game?
                for t, opp, venue, gf, ga in ((h, a, "H", m["hg"], m["ag"]), (a, h, "A", m["ag"], m["hg"])):
                    f = st.form_vs_par(t, 6)["total"]
                    ef = st.exp_goals(t, opp, venue)
                    ea = st.exp_goals(opp, t, "A" if venue == "H" else "H")
                    mom_x["att"].append(f["gf_diff"] / max(f["n"], 1))
                    mom_y["att"].append(gf - ef)
                    mom_x["def"].append(f["ga_diff"] / max(f["n"], 1))
                    mom_y["def"].append(ga - ea)
                    # rest between league games
                    last = st.last_date(t, m["date"])
                    if last:
                        from datetime import date as _d
                        b = rest_bucket((_d.fromisoformat(m["date"]) - _d.fromisoformat(last)).days)
                        if b:
                            rr = rest[b]
                            rr["att_a"] += gf
                            rr["att_e"] += ef
                            rr["def_a"] += ga
                            rr["def_e"] += ea
                            rr["n"] += 1
            st.add(m)

    def slope(xs, ys):
        n = len(xs)
        if n < 50:
            return 0.0
        mx, my = sum(xs) / n, sum(ys) / n
        var = sum((x - mx) ** 2 for x in xs)
        return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var if var else 0.0

    rules_out = {}
    for rid, r in rec.items():
        rules_out[rid] = {
            "fired": r["fired"],
            "picks": {k: {"hits": v[0], "n": v[1], "rate": round(v[0] / v[1], 3) if v[1] else None} for k, v in r["picks"].items()},
            "avoid": {k: {"hits": v[0], "n": v[1], "rate": round(v[0] / v[1], 3) if v[1] else None} for k, v in r["avoid"].items()},
        }
    rest_out = {}
    for b, r in rest.items():
        rest_out[b] = {"n": r["n"], "att": round(r["att_a"] / r["att_e"], 3) if r["att_e"] else 1.0,
                       "def": round(r["def_a"] / r["def_e"], 3) if r["def_e"] else 1.0}
    return {
        "rules": rules_out, "rest": rest_out,
        "baseline": {k: round(v[0] / v[1], 3) for k, v in base.items() if v[1]},
        "momentum": {"att": round(slope(mom_x["att"], mom_y["att"]), 3), "def": round(slope(mom_x["def"], mom_y["def"]), 3),
                     "n": len(mom_x["att"])},
        "seasons": f"{min(by_season)}/{(min(by_season) + 1) % 100:02d} to {max(by_season)}/{(max(by_season) + 1) % 100:02d}",
    }
