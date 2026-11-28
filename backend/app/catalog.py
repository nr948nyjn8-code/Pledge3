"""Market catalogue: labels, bet-card families and recent hit tracking."""
from __future__ import annotations

from .engine import PRED

TOTAL_LINES = [0.5, 1.5, 2.5, 3.5, 4.5]
TEAM_LINES = [0.5, 1.5, 2.5]


def label(market: str, sel: str, home: str, away: str) -> tuple[str, str]:
    """(market name, selection label) for any supported market key."""
    if market == "1x2":
        return "Match result", {"home": f"{home} to win", "draw": "Draw", "away": f"{away} to win"}[sel]
    if market == "double_chance":
        return "Double chance", {"home_draw": f"{home} or draw", "draw_away": f"{away} or draw",
                                 "home_away": f"{home} or {away}"}[sel]
    if market == "btts":
        return "Both teams to score", {"yes": "Both teams to score", "no": "Not both to score"}[sel]
    if market.startswith("total_"):
        line = market.split("_")[1]
        return f"Total goals", f"{sel.title()} {line} goals"
    if market.startswith("home_goals_") or market.startswith("away_goals_"):
        side, _, line = market.split("_")
        team = home if side == "home" else away
        return f"{team} goals", f"{team} {sel} {line} goals"
    if market == "clean_sheet":
        return "Clean sheet", f"{home if sel == 'home' else away} clean sheet"
    if market == "win_to_nil":
        return "Win to nil", f"{home if sel == 'home' else away} to win to nil"
    raise KeyError(market)


def valid(market: str, sel: str) -> bool:
    return market in PRED and sel in PRED[market]


# Bet-card families shown in the feed. "lines" means the card has a line picker.
FAMILIES = [
    {"family": "result", "title": "Match result", "group": "Result", "lines": None,
     "market": lambda l: "1x2", "options": ["home", "draw", "away"]},
    {"family": "double_chance", "title": "Double chance", "group": "Result", "lines": None,
     "market": lambda l: "double_chance", "options": ["home_draw", "draw_away", "home_away"]},
    {"family": "total", "title": "Total goals", "group": "Goals", "lines": TOTAL_LINES,
     "market": lambda l: f"total_{l}", "options": ["over", "under"]},
    {"family": "btts", "title": "Both teams to score", "group": "Goals", "lines": None,
     "market": lambda l: "btts", "options": ["yes", "no"]},
    {"family": "home_goals", "title": "{home} goals", "group": "Team goals", "lines": TEAM_LINES,
     "market": lambda l: f"home_goals_{l}", "options": ["over", "under"]},
    {"family": "away_goals", "title": "{away} goals", "group": "Team goals", "lines": TEAM_LINES,
     "market": lambda l: f"away_goals_{l}", "options": ["over", "under"]},
    {"family": "clean_sheet", "title": "Clean sheet", "group": "Defence", "lines": None,
     "market": lambda l: "clean_sheet", "options": ["home", "away"]},
    {"family": "win_to_nil", "title": "Win to nil", "group": "Defence", "lines": None,
     "market": lambda l: "win_to_nil", "options": ["home", "away"]},
]
GROUPS = ["Result", "Goals", "Team goals", "Defence"]


def option_label(family: str, opt: str, home_short: str, away_short: str) -> str:
    if opt in ("home", "away") and family in ("result", "clean_sheet", "win_to_nil"):
        return home_short if opt == "home" else away_short
    return {
        "draw": "Draw", "home_draw": f"{home_short}/X", "draw_away": f"X/{away_short}",
        "home_away": f"{home_short}/{away_short}", "over": "Over", "under": "Under", "yes": "Yes", "no": "No",
    }.get(opt, opt)


def team_hits(recent: list[dict], market: str, sel: str, as_home: bool) -> list[bool]:
    """Would this selection have landed in each of a team's recent games?

    The team's own games are re-oriented so the team plays the side it plays in
    this fixture (home team -> i = their goals; away team -> j = their goals).
    """
    f = PRED[market][sel]
    return [bool(f(r["gf"], r["ga"]) if as_home else f(r["ga"], r["gf"])) for r in recent]


def relevant_sides(market: str, sel: str) -> tuple[bool, bool]:
    """Which team's history speaks to this selection: (home, away)."""
    if market.startswith("home_goals_"):
        return True, False
    if market.startswith("away_goals_"):
        return False, True
    return True, True
