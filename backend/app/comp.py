"""Which competition a request is about: the Premier League (default) or the Champions League.

Every request runs with one competition "switched on" (set from the `comp` query parameter, or from a
fixture id that starts with "UCL-"). Code that has to behave differently per competition asks `cfg()`.
Background threads and anything that doesn't say otherwise get the Premier League, exactly as before.
"""
from __future__ import annotations

import contextvars
from contextlib import contextmanager

COMPS: dict[str, dict] = {
    "PL": {
        "id": "PL", "name": "Premier League", "short": "PL", "espn": "eng.1", "fd": "PL",
        "games": 38, "min_table": 18, "odds": True, "desperate_left": 10,
        # dead-rubber lines (context.motivation): can't reach this place / far above that one
        "dead_top": 7, "dead_bottom": 18,
        "need_labels": ("title/Europe race", "relegation fight"),
        "dead_text": "safe and out of the European race",
    },
    "UCL": {
        "id": "UCL", "name": "Champions League", "short": "UCL", "espn": "uefa.champions", "fd": "CL",
        "games": 8, "min_table": 18, "odds": False, "desperate_left": 2,   # free plan: no Champions League odds calls
        "dead_top": 8, "dead_bottom": 25, "dead_left": 2, "dead_left_min": 0,
        "need_labels": ("top-8 race", "fight to stay in"),
        "dead_text": "through to the play-offs and out of the top-8 race",
        "fid_prefix": "UCL-",
    },
}
DEFAULT = "PL"

_cur: contextvars.ContextVar[str] = contextvars.ContextVar("pl_edge_comp", default=DEFAULT)


def normalise(c: str | None) -> str:
    c = (c or "").strip().upper()
    if c in ("CL", "UCL", "CHAMPIONS", "CHAMPIONS-LEAGUE"):
        return "UCL"
    return DEFAULT


def current() -> str:
    return _cur.get()


def cfg() -> dict:
    return COMPS[_cur.get()]


def is_pl() -> bool:
    return _cur.get() == "PL"


def of_fixture(fid: str) -> str:
    return "UCL" if str(fid).startswith("UCL-") else DEFAULT


@contextmanager
def use(c: str):
    tok = _cur.set(c if c in COMPS else DEFAULT)
    try:
        yield
    finally:
        _cur.reset(tok)


def set_current(c: str):
    """Set for the rest of this request (the ASGI middleware does this once per request)."""
    return _cur.set(c if c in COMPS else DEFAULT)
