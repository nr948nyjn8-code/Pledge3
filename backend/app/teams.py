"""Canonical team names, short codes and colours.

football-data.co.uk names are the canonical form. openfootball and The Odds API
use longer names, so they are mapped here.
"""

ALIASES = {
    # openfootball
    "AFC Bournemouth": "Bournemouth",
    "Arsenal FC": "Arsenal",
    "Aston Villa FC": "Aston Villa",
    "Brentford FC": "Brentford",
    "Brighton & Hove Albion FC": "Brighton",
    "Burnley FC": "Burnley",
    "Chelsea FC": "Chelsea",
    "Coventry City FC": "Coventry",
    "Crystal Palace FC": "Crystal Palace",
    "Everton FC": "Everton",
    "Fulham FC": "Fulham",
    "Hull City AFC": "Hull",
    "Ipswich Town FC": "Ipswich",
    "Leeds United FC": "Leeds",
    "Leicester City FC": "Leicester",
    "Liverpool FC": "Liverpool",
    "Manchester City FC": "Man City",
    "Manchester United FC": "Man United",
    "Newcastle United FC": "Newcastle",
    "Nottingham Forest FC": "Nott'm Forest",
    "Sheffield United FC": "Sheffield United",
    "Southampton FC": "Southampton",
    "Sunderland AFC": "Sunderland",
    "Tottenham Hotspur FC": "Tottenham",
    "West Ham United FC": "West Ham",
    "Wolverhampton Wanderers FC": "Wolves",
    "Watford FC": "Watford",
    "Norwich City FC": "Norwich",
    "Luton Town FC": "Luton",
    "West Bromwich Albion FC": "West Brom",
    # The Odds API
    "Brighton and Hove Albion": "Brighton",
    "Coventry City": "Coventry",
    "Hull City": "Hull",
    "Ipswich Town": "Ipswich",
    "Leeds United": "Leeds",
    "Leicester City": "Leicester",
    "Manchester City": "Man City",
    "Manchester United": "Man United",
    "Newcastle United": "Newcastle",
    "Nottingham Forest": "Nott'm Forest",
    "Tottenham Hotspur": "Tottenham",
    "West Ham United": "West Ham",
    "Wolverhampton Wanderers": "Wolves",
    # ESPN / football-data.org short forms
    "Brighton & Hove Albion": "Brighton",
    "Manchester Utd": "Man United",
    "Man Utd": "Man United",
    "Nottm Forest": "Nott'm Forest",
    "Nottingham": "Nott'm Forest",
    "Spurs": "Tottenham",
    "Newcastle Utd": "Newcastle",
    "Sheffield Utd": "Sheffield United",
    "Leeds Utd": "Leeds",
    "West Bromwich Albion": "West Brom",
    "Norwich City": "Norwich",
    "Luton Town": "Luton",
}

SHORT = {
    "Arsenal": "ARS", "Aston Villa": "AVL", "Bournemouth": "BOU", "Brentford": "BRE",
    "Brighton": "BHA", "Burnley": "BUR", "Chelsea": "CHE", "Coventry": "COV",
    "Crystal Palace": "CRY", "Everton": "EVE", "Fulham": "FUL", "Hull": "HUL",
    "Ipswich": "IPS", "Leeds": "LEE", "Leicester": "LEI", "Liverpool": "LIV",
    "Luton": "LUT", "Man City": "MCI", "Man United": "MUN", "Newcastle": "NEW",
    "Norwich": "NOR", "Nott'm Forest": "NFO", "Sheffield United": "SHU",
    "Southampton": "SOU", "Sunderland": "SUN", "Tottenham": "TOT", "Watford": "WAT",
    "West Brom": "WBA", "West Ham": "WHU", "Wolves": "WOL",
}

COLOURS = {
    "Arsenal": "#EF0107", "Aston Villa": "#670E36", "Bournemouth": "#DA291C",
    "Brentford": "#E30613", "Brighton": "#0057B8", "Burnley": "#6C1D45",
    "Chelsea": "#034694", "Coventry": "#59CBE8", "Crystal Palace": "#1B458F",
    "Everton": "#003399", "Fulham": "#231F20", "Hull": "#F5A12D", "Ipswich": "#3A64A3",
    "Leeds": "#FFCD00", "Leicester": "#003090", "Liverpool": "#C8102E",
    "Luton": "#F78F1E", "Man City": "#6CABDD", "Man United": "#DA291C",
    "Newcastle": "#241F20", "Norwich": "#00A650", "Nott'm Forest": "#DD0000",
    "Sheffield United": "#EE2737", "Southampton": "#D71920", "Sunderland": "#EB172B",
    "Tottenham": "#132257", "Watford": "#FBEE23", "West Brom": "#122F67",
    "West Ham": "#7A263A", "Wolves": "#FDB913",
}


def canon(name: str) -> str:
    name = name.strip()
    return ALIASES.get(name, name)


_ucl_teams: dict | None = None


def _ucl_meta(name: str) -> dict | None:
    """ESPN's short code and colour for European clubs (data/ucl/teams.json), loaded once."""
    global _ucl_teams
    if _ucl_teams is None:
        import json
        from pathlib import Path
        p = Path(__file__).resolve().parent.parent / "data" / "ucl" / "teams.json"
        try:
            _ucl_teams = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _ucl_teams = {}
    return _ucl_teams.get(name)


def team_meta(name: str) -> dict:
    if name not in SHORT:
        from . import comp as comp_mod
        if not comp_mod.is_pl() and (u := _ucl_meta(name)):
            colour = u.get("colour") or "#555555"
            if colour.lower() in ("#ffffff", "#fff", "#000000", "#000"):
                colour = "#555555" if colour.lower().startswith("#f") else "#222222"
            return {"name": name, "short": u.get("short") or name[:3].upper(), "colour": colour}
    return {
        "name": name,
        "short": SHORT.get(name, name[:3].upper()),
        "colour": COLOURS.get(name, "#555555"),
    }
