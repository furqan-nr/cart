#!/usr/bin/env python3
"""Sensitivity of R2 detection to how the determinism lane's fixed cost is priced (exploratory, NOT registered).

Run from the repository root:

    python posthoc/lane_pricing.py > posthoc/lane_pricing.json

The lane's measured fixed cost (launch CPU minus timed compilations) contains interpreter start-up and imports, and
also the building and fingerprinting of every unit in the batch. A lane that runs only the selected units would pay
less of it. This script keeps K seconds of the estimated fixed cost as fixed and charges the rest evenly to the 116
determinism items, re-runs the frozen strategies against the re-priced estimate, and counts detected events. Labels
and real costs are unchanged. K takes three values per cohort: the registered value, 3 s, and the three launches'
import time only.
"""
from __future__ import annotations

import importlib.util
import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path.cwd()
_spec = importlib.util.spec_from_file_location("exploratory_p3", ROOT / "posthoc" / "exploratory_p3.py")
ex = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ex)          # puts the frozen packages on sys.path and loads analyze_p3 as ex.an

from obsaware.cost_model import cost_table, load_session, units_from_session  # noqa: E402
from obsaware.selection import CostTable  # noqa: E402

GRID = (0.01, 0.015, 0.02, 0.03, 0.05)
STRATS = ("OA", "CI", "AC", "AC_costaware", "CI_lane_first")


def reprice(ct: CostTable, keep: float, n_units: int) -> CostTable:
    extra = (ct.det_fixed_s - keep) / n_units
    cs = {it: v + (extra if it[1] == "determinism" else 0.0) for it, v in ct.check_s.items()}
    return CostTable(compile_s=ct.compile_s, check_s=cs, det_fixed_s=keep, applicable=ct.applicable)


def main() -> int:
    out = {"note": "exploratory, not registered", "grid": [f"{g:g}" for g in GRID], "cohorts": {}}
    for n, c in (("N260", "C260"), ("N231", "C231")):
        es = load_session(ROOT / f"data/{n}/out_{n}")
        cdir = ROOT / f"data/{c}/out_{c}"
        cur = load_session(cdir)
        units = units_from_session(es)
        est0 = cost_table(es, k=1.0)
        full = est0.total()
        imp = st.median(es["det"]["import_s"]) * len(es["det"]["import_s"])
        events = [json.loads(p.read_text()) for p in sorted((cdir / "events").glob("*.json"))]
        tables = [ex.an.event_tables(ev, est0, cur) for ev in events]
        res = {}
        for name, keep in (("registered", est0.det_fixed_s), ("K3", 3.0), ("import_only", imp)):
            est = reprice(est0, keep, len(units))
            res[name] = {"K_s": keep, "detected": {
                f"{f:g}": {s: sum(any(d.get(i, False) for i in ex.VARIANTS[s](units, est, f * full))
                                  for d, _ in tables) for s in STRATS} for f in GRID}}
        out["cohorts"][c] = res
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
