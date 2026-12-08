"""Build-time warm-up: run once while Docker builds the image (see Dockerfile).

Works out the rules' backtest record (about 2 seconds of maths on a PC, much longer on Render's small free
instance) and saves it to data/rules_backtest.json, so a freshly woken server can skip it. The app checks
the saved file still matches the data, and recomputes it exactly as before if it doesn't.

Run:  python -m app.warm
"""
from __future__ import annotations

import json
import time

from .pipeline import DATA


def main() -> None:
    t = time.perf_counter()
    from .main import backtest_cached
    matches = json.loads((DATA / "matches.json").read_text(encoding="utf-8"))
    backtest_cached(matches)
    print(f"rules backtest cached in {time.perf_counter() - t:.1f}s")
    # Champions League: the same, for its own record (data/ucl/rules_backtest.json)
    t = time.perf_counter()
    try:
        import os
        from datetime import date

        from . import comp, ucl
        today = date.fromisoformat(os.environ["TODAY"]) if os.environ.get("TODAY") else date.today()
        e, _ = ucl.build_engine(today)
        with comp.use("UCL"):
            ucl.backtest_cached(e.matches)
        print(f"Champions League rules backtest cached in {time.perf_counter() - t:.1f}s")
    except Exception as ex:  # noqa: BLE001  (the app works it out on first use instead)
        print("Champions League warm-up skipped:", ex)


if __name__ == "__main__":
    main()
