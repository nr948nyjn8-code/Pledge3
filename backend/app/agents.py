"""AI agents (Claude).

* Style profiler: turns a team's computed stats into a readable synopsis.
* Bet analyst: gives a verdict on a bet slip using the model, patterns and odds.

Both only explain and weigh numbers that the engine computed. They never invent
probabilities. With no ANTHROPIC_API_KEY set, a rule-based fallback answers instead.
"""
from __future__ import annotations

import json
import os

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")

_client = None


def enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _get_client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    return _client


def _ask_json(system: str, payload: dict, schema: dict, effort: str = "low", max_tokens: int = 8000) -> dict:
    import anthropic
    client = _get_client()
    try:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": json.dumps(payload, default=str)}],
        )
    except anthropic.RateLimitError as e:
        raise RuntimeError("Claude rate limit hit, try again in a minute") from e
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Claude API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise RuntimeError("Could not reach the Claude API") from e
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request")
    text = next(b.text for b in resp.content if b.type == "text")
    return json.loads(text)


def ask_json(system: str, payload: dict, schema: dict, effort: str = "low") -> dict:
    return _ask_json(system, payload, schema, effort=effort)


def web_brief(system: str, prompt: str, max_searches: int = 6) -> tuple[str, list[dict]]:
    """Let Claude search the web and write a plain-text brief. Returns (brief, sources)."""
    import anthropic
    client = _get_client()
    messages = [{"role": "user", "content": prompt}]
    tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": max_searches}]
    text, sources = [], []
    try:
        for _ in range(4):  # the server pauses long search loops; resend to let it carry on
            resp = client.beta.messages.create(
                model=MODEL, max_tokens=16000, system=system, tools=tools, messages=messages,
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                output_config={"effort": "low"},
            )
            for b in resp.content:
                if b.type == "text":
                    text.append(b.text)
                elif b.type == "web_search_tool_result" and isinstance(b.content, list):
                    for r in b.content:
                        url = getattr(r, "url", None)
                        if url and all(s["url"] != url for s in sources):
                            sources.append({"url": url, "title": getattr(r, "title", "") or url})
            if resp.stop_reason == "refusal":
                raise RuntimeError("Claude declined this request")
            if resp.stop_reason != "pause_turn":
                break
            messages = [messages[0], {"role": "assistant", "content": resp.content}]
    except anthropic.RateLimitError as e:
        raise RuntimeError("Claude rate limit hit, try again in a minute") from e
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Claude API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise RuntimeError("Could not reach the Claude API") from e
    return "\n".join(text).strip() or "No news found.", sources


# ---------------------------------------------------------------- profiler
PROFILE_SCHEMA = {
    "type": "object",
    "properties": {
        "synopsis": {"type": "string"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "weaknesses": {"type": "array", "items": {"type": "string"}},
        "betting_angles": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["synopsis", "strengths", "weaknesses", "betting_angles"],
    "additionalProperties": False,
}

PROFILE_SYSTEM = """You are the play-style profiler in a Premier League betting helper.
You get one team's computed data: style label, traits, per-game stats by season, z-scores
against the league (0 = average, +1 = one standard deviation above), season-phase splits,
record against top 6 / mid table / bottom 6, and recent results.

Write for a casual bettor on a phone:
- synopsis: 3 to 4 short sentences on how the team plays and how that has changed across seasons.
- strengths, weaknesses: 2 to 3 short items each.
- betting_angles: 2 to 3 concrete angles that follow from the data (for example goals markets,
  BTTS, how they fare against a tier, a season phase where they dip).
Only use numbers present in the data. If the team was promoted with no Premier League stats, say so
plainly and keep it brief. No guarantees, no hype."""


def profile_team(profile: dict) -> dict:
    slim = {k: profile[k] for k in ("name", "style", "style_description", "traits", "style_season", "tier",
                                    "rating", "current", "history", "phases", "style_record", "recent")}
    if not enabled():
        return {**fallback_profile(profile), "source": "rules"}
    try:
        return {**_ask_json(PROFILE_SYSTEM, slim, PROFILE_SCHEMA), "source": "claude", "model": MODEL}
    except Exception as e:
        return {**fallback_profile(profile), "source": "rules", "error": str(e)}


def _ord(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def fallback_profile(p: dict) -> dict:
    name, style = p["name"], p["style"]
    hist = [h for h in p["history"] if h.get("style")]
    if not hist:
        cur = p.get("current") or {}
        return {
            "synopsis": f"{name} are newly promoted, so there is no Premier League shot or style data yet. "
                        f"So far this season: {cur.get('w', 0)}W {cur.get('d', 0)}D {cur.get('l', 0)}L, "
                        f"{cur.get('gf', 0)} scored and {cur.get('ga', 0)} conceded.",
            "strengths": [], "weaknesses": ["Unproven at this level"],
            "betting_angles": ["Treat early-season numbers with caution: samples are tiny."],
        }
    last = hist[-1]
    pg = last["per_game"]
    styles = [h["style"] for h in hist[-3:]]
    change = "consistent" if len(set(styles)) == 1 else f"shifting ({' to '.join(styles)})"
    syn = (f"{name} profile as {style.lower()} in {last['season']}: {pg.get('shots_for', '?')} shots a game for and "
           f"{pg.get('shots_against', '?')} against, {pg['goals_for']} goals scored and {pg['goals_against']} conceded per game. "
           f"Their style over the last three seasons has been {change}. They finished {_ord(last['position'])} in {last['season']}.")
    z = last["z"]
    strengths, weaknesses = [], []
    if z.get("shots_for", 0) > 0.5:
        strengths.append("High shot volume")
    if z.get("shots_against", 0) < -0.5:
        strengths.append("Restricts opponents' shots")
    if z.get("conversion", 0) > 0.5:
        strengths.append("Efficient finishing")
    if z.get("shots_for", 0) < -0.5:
        weaknesses.append("Creates few chances")
    if z.get("shots_against", 0) > 0.5:
        weaknesses.append("Allows lots of shots")
    if z.get("conversion", 0) < -0.5:
        weaknesses.append("Wasteful finishing")
    angles = []
    for r in p.get("style_record", []):
        if r["played"] >= 4:
            angles.append(f"vs {r['tier'].lower()}: {r['w']}W {r['d']}D {r['l']}L in {r['season']} ({r['gf']}-{r['ga']})")
    return {"synopsis": syn, "strengths": strengths or ["No standout strength"],
            "weaknesses": weaknesses or ["No standout weakness"], "betting_angles": angles[:3]}


# ---------------------------------------------------------------- bet analyst
VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "overall_verdict": {"type": "string", "enum": ["back", "lean", "avoid"]},
        "overall_confidence": {"type": "integer"},
        "headline": {"type": "string"},
        "summary": {"type": "string"},
        "picks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "pick_id": {"type": "string"},
                    "verdict": {"type": "string", "enum": ["back", "lean", "avoid"]},
                    "confidence": {"type": "integer"},
                    "reasoning": {"type": "string"},
                },
                "required": ["pick_id", "verdict", "confidence", "reasoning"],
                "additionalProperties": False,
            },
        },
        "risks": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["overall_verdict", "overall_confidence", "headline", "summary", "picks", "risks"],
    "additionalProperties": False,
}

VERDICT_SYSTEM = """You are the bet analyst in a Premier League betting helper app.
You receive a bet slip. Each pick has: the match, market, selection, decimal odds and bookmaker,
the model probability (from a Poisson goals model adjusted for play-style matchups and season phase),
the bookmaker's implied probability (1/odds) and the edge (model minus implied, percentage points).
You also get, per match: both teams' play styles and table tiers, historical pattern buckets
(how sides with this style did against this tier), season-phase splits, insight cards and recent form.

Return a verdict for each pick and for the slip as a whole:
- back = clear positive edge supported by the patterns; lean = small edge or mixed signals; avoid = negative edge or the patterns argue against it.
- confidence 0 to 100. Keep it honest: football is noisy, so above 75 should be rare.
- reasoning: 2 to 3 sentences per pick that cite the specific numbers given (edge, pattern rates, form). Plain English.
- Each pick carries model_reason (why the model rates it) and recent_hit_rate_pct; use them.
- The combined model probability already accounts for correlation between picks in the same match (it is computed
  from the joint scoreline distribution); same_game_detail shows joint vs naive. Bookmakers price same-game builders
  with their own adjustment, so the multiplied odds shown may be higher than a real builder price: say so when relevant.
  Note that a long accumulator compounds the bookmaker margin.
- Each match may carry team_news: injuries and suspensions (from the Fantasy Premier League feed, weighed by how
  much each player matters), headlines, manager changes and fixture congestion, plus news_vs_rules notes and,
  if run, an ai_news_read. Read it like a trader reads the news: say plainly when news undermines a pick (a missing
  main striker on an over, a missing keeper on an under) or backs it up. model_prob already includes the small
  injury nudge (stats_only_prob_pct is the number before it). The user's own rules (rules_backing) are their method:
  never tell them to drop a rule, only say where the news argues against it this week.
- risks: 1 to 3 short items (small samples, stale data, promoted teams with no history, etc.).
Use only the numbers provided. Never promise a win. Remind gently about staking responsibly in the summary only if the slip is a long accumulator."""


def analyse_slip(slip: dict) -> dict:
    if not enabled():
        return {**fallback_verdict(slip), "source": "rules"}
    try:
        return {**_ask_json(VERDICT_SYSTEM, slip, VERDICT_SCHEMA, effort="medium"), "source": "claude", "model": MODEL}
    except Exception as e:
        return {**fallback_verdict(slip), "source": "rules", "error": str(e)}


def fallback_verdict(slip: dict) -> dict:
    """The model's own verdict (no AI key): game by game, in plain words, naming each match."""
    by_match = {m["match"]: m for m in slip.get("matches", [])}
    picks = []
    for p in slip["picks"]:
        edge, mp, ip = p["edge_pct"], p["model_prob_pct"], p["implied_prob_pct"]
        if edge >= 3:
            v, c = "back", min(75, 50 + int(edge * 2))
            value = "That is good value: the bookmaker is paying more than it should."
        elif edge >= 0:
            v, c = "lean", 45 + int(edge * 2)
            value = "The price is about fair, with a little value."
        else:
            v, c = "avoid", max(15, 40 + int(edge * 2))
            value = "The price is a bit short, so there is no value in it."
        bits = [f"Our model gives {p['selection']} a {mp:.0f}% chance; the bookmaker's price suggests {ip:.0f}%. {value}"]
        if p.get("recent_hit_rate_pct") is not None:
            bits.append(f"It would have won {p['recent_hit_rate_pct']:.0f}% of the teams' recent games.")
        m = by_match.get(p["match"], {})
        backing = [r["rule"] for r in m.get("rules_backing", [])]
        if backing:
            bits.append(f"Your rule '{backing[0]}' backs this game.")
        flags = (m.get("team_news") or {}).get("flags") or []
        if flags:
            bits.append(f"Team news: {flags[0]}")
        picks.append({"pick_id": p["pick_id"], "verdict": v, "confidence": c, "reasoning": " ".join(bits)})

    comb = slip["combined"]
    edge, n = comb["edge_pct"], len(picks)
    overall = "back" if edge >= 3 and all(x["verdict"] != "avoid" for x in picks) else ("lean" if edge >= 0 else "avoid")
    headline = {"back": "Good value: worth backing",
                "lean": "Fair price: a small stake at most",
                "avoid": "Poor value: the price is too short"}[overall]
    one_in = round(100 / comb["model_prob_pct"]) if comb["model_prob_pct"] > 0 else None
    summary = (f"This is a {n}-game slip, so every pick has to win. " if n > 1 else "") + \
        f"Our model gives it a {comb['model_prob_pct']:.0f}% chance" + \
        (f" (about 1 in {one_in})" if one_in and one_in > 1 else "") + \
        f", and the price suggests {comb['implied_prob_pct']:.0f}%."
    if n > 1:
        ranked = sorted(slip["picks"], key=lambda p: p["model_prob_pct"] + p["edge_pct"])
        weak, strong = ranked[0], ranked[-1]
        summary += (f" Strongest pick: {strong['selection']} in {strong['match']}."
                    f" Weakest: {weak['selection']} in {weak['match']}.")
        weak_v = next(x for x in picks if x["pick_id"] == weak["pick_id"])
        if weak_v["verdict"] == "avoid":
            summary += " Think about dropping that one."
    risks = []
    shaky = [p for p in slip["picks"] if p["model_prob_pct"] < 50]
    if shaky:
        risks.append("Close to a coin flip: " + ", ".join(f"{p['selection']} ({p['match']})" for p in shaky) + ".")
    if comb.get("same_match_picks"):
        risks.append("Some picks are from the same match, so they win or lose together more often than separate games.")
    if n >= 4:
        risks.append("The more games you add, the more the bookmaker's cut stacks up against you.")
    return {
        "overall_verdict": overall,
        "overall_confidence": int(sum(x["confidence"] for x in picks) / max(n, 1)),
        "headline": headline, "summary": summary, "picks": picks, "risks": risks,
    }

