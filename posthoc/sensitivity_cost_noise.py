#!/usr/bin/env python3
"""Cost-noise sensitivity of the selection results (exploratory, NOT registered; changes no registered decision).

Run from the repository root (it imports the frozen code and the exploratory helpers, and reads only data/):

    python posthoc/sensitivity_cost_noise.py > posthoc/sensitivity_cost_noise.json

Question: do the R2 results depend on the estimate being as accurate as R2's same-version calibration table?
For each R2 cohort (C260 with N260's estimate, C231 with N231's), every replicate multiplies the estimated costs
by random factors and re-runs the frozen strategies against the PERTURBED estimate. Budgets stay fixed in seconds
(the fraction f of the UNPERTURBED estimated full suite), so a perturbation changes what each strategy selects,
not the budget it is given. Detection and real spend are scored on the registered labeling data, unchanged.

Noise models (factor = exp(N(0, sigma^2)), median 1):
  item  - an independent factor for every unit compile cost, every (unit, check) cost and the lane's fixed cost;
  class - one common factor per cost class (compile, output, quality, probe, contract, determinism item,
          lane fixed cost), i.e. a whole class of checks mispriced together, as in R1's cross-version estimate.
sigma in {0.1, 0.2, 0.3, 0.5}; 50 replicates per (cohort, model, sigma); fixed seeds.
"""
from __future__ import annotations

import importlib.util
import json
import math
import random
import statistics as st
import sys
from pathlib import Path

ROOT = Path.cwd()
_spec = importlib.util.spec_from_file_location("exploratory_p3", ROOT / "posthoc" / "exploratory_p3.py")
ex = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ex)          # also puts the frozen packages on sys.path and loads analyze_p3 as ex.an

from obsaware.cost_model import cost_table, load_session, units_from_session  # noqa: E402
from obsaware.selection import CostTable, real_spend  # noqa: E402

GRID = (0.005, 0.0075, 0.01, 0.015, 0.02, 0.03, 0.05, 0.075, 0.10)
SIGMAS = (0.1, 0.2, 0.3, 0.5)
REPS = 50
STRATS = ("OA", "CI", "AC", "AC_costaware", "OO", "CI_lane_first")
CLASSES = ("compile", "output", "quality", "probe", "contract", "determinism", "lane")


def perturb(est: CostTable, model: str, sigma: float, rng: random.Random) -> CostTable:
    f = (lambda: math.exp(rng.gauss(0.0, sigma)))
    if model == "class":
        cf = {c: f() for c in CLASSES}
        comp = {t: v * cf["compile"] for t, v in est.compile_s.items()}
        chk = {it: v * cf[it[1]] for it, v in est.check_s.items()}
        lane = est.det_fixed_s * cf["lane"]
    else:
        comp = {t: v * f() for t, v in sorted(est.compile_s.items())}
        chk = {it: v * f() for it, v in sorted(est.check_s.items())}
        lane = est.det_fixed_s * f()
    return CostTable(compile_s=comp, check_s=chk, det_fixed_s=lane, applicable=est.applicable)


def score(units, est, full0, tables):
    """Per budget: events detected and each strategy's real spend / budget; plus first-detection wins of OA."""
    row = {}
    for fr in GRID:
        b = fr * full0
        r = {}
        for s in STRATS:
            sel = ex.VARIANTS[s](units, est, b)
            r[s] = sum(any(d.get(it, False) for it in sel) for _, _, d, _ in tables)
            sp = [real_spend(sel, real) / b for _, _, _, real in tables]
            r[f"{s}_spend_mean"], r[f"{s}_spend_max"] = st.mean(sp), max(sp)
            if s == "OA":
                r["OA_lane_open"] = any(k == "determinism" for _, k in sel)
        row[f"{fr:g}"] = r
    fc = {s: [ex.an.first_cost(ex.VARIANTS[s](units, est, math.inf), d, real) for _, _, d, real in tables]
          for s in ("OA", "AC", "CI")}
    first = {}
    for other in ("AC", "CI"):
        a, o = fc["OA"], fc[other]
        w = sum(x < y - 1e-9 for x, y in zip(a, o)); l = sum(x > y + 1e-9 for x, y in zip(a, o))
        first[f"OA_vs_{other}"] = dict(wins=w, losses=l, p=ex.sign_p(w, l))
    return row, first


def summarise(reps):
    out = {}
    for fr in GRID:
        k = f"{fr:g}"
        rows = [r[0][k] for r in reps]
        d = {s: dict(mean=st.mean(x[s] for x in rows), min=min(x[s] for x in rows), max=max(x[s] for x in rows))
             for s in STRATS}
        base = ("CI", "AC", "AC_costaware", "OO")          # comparators of the original analysis
        d["OA_ge_all_others"] = sum(all(x["OA"] >= x[s] for s in base) for x in rows) / len(rows)
        # win / tie / loss counts (out of the replicates) against cheapest items and lane-first cheapest items
        for o in ("CI", "CI_lane_first"):
            d[f"OA_vs_{o}_wtl"] = [sum(x["OA"] > x[o] for x in rows), sum(x["OA"] == x[o] for x in rows),
                                   sum(x["OA"] < x[o] for x in rows)]
        d["OA_gt_CI"] = sum(x["OA"] > x["CI"] for x in rows) / len(rows)
        d["OA_lt_CI"] = sum(x["OA"] < x["CI"] for x in rows) / len(rows)
        d["OA_lane_open"] = sum(x["OA_lane_open"] for x in rows) / len(rows)
        d["OA_spend_mean"] = dict(mean=st.mean(x["OA_spend_mean"] for x in rows),
                                  max=max(x["OA_spend_mean"] for x in rows))
        d["OA_spend_max"] = max(x["OA_spend_max"] for x in rows)
        out[k] = d
    reg = ("0.02", "0.05", "0.1")
    claim_c = [all(r[0][g]["OA_spend_mean"] <= 1.25 and r[0][g]["OA_spend_max"] <= 2.0 for g in reg) for r in reps]
    first = {"claim_C_rule_share": sum(claim_c) / len(claim_c)}
    # claim C's rule applied to every strategy, and each strategy's mean spend / budget at the registered budgets
    first["claim_C_rule_share_by_strategy"] = {
        s: sum(all(r[0][g][f"{s}_spend_mean"] <= 1.25 and r[0][g][f"{s}_spend_max"] <= 2.0 for g in reg)
               for r in reps) / len(reps) for s in STRATS}
    first["spend_mean_by_strategy"] = {
        s: {g: st.mean(r[0][g][f"{s}_spend_mean"] for r in reps) for g in reg} for s in STRATS}
    for o in ("AC", "CI"):
        ws = [r[1][f"OA_vs_{o}"] for r in reps]
        first[f"OA_vs_{o}"] = dict(wins_median=st.median(w["wins"] for w in ws),
                                   wins_min=min(w["wins"] for w in ws), wins_max=max(w["wins"] for w in ws),
                                   share_p_below_0_05=sum(w["p"] < 0.05 for w in ws) / len(ws))
    return dict(grid=out, first=first)


def _setup(n, c):
    es = load_session(ROOT / f"data/{n}/out_{n}")
    cdir = ROOT / f"data/{c}/out_{c}"
    cur = load_session(cdir)
    units = units_from_session(es)
    est0 = cost_table(es, k=1.0)
    events = [json.loads(p.read_text()) for p in sorted((cdir / "events").glob("*.json"))]
    tables = [(ev["event"], ev["group"], *ex.an.event_tables(ev, est0, cur)) for ev in events]
    return units, est0, est0.total(), tables


def _run(job):
    n, c, model, sg = job
    units, est0, full0, tables = _setup(n, c)
    if model is None:
        row, first = score(units, est0, full0, tables)
        return c, "unperturbed", dict(grid=row, first=first), full0
    rng = random.Random(f"{c}-{model}-{sg}")
    reps = [score(units, perturb(est0, model, sg, rng), full0, tables) for _ in range(REPS)]
    return c, f"{model}_sigma_{sg:g}", summarise(reps), full0


def main() -> int:
    from multiprocessing import Pool
    cohorts = (("N260", "C260"), ("N231", "C231"))
    jobs = [(n, c, None, None) for n, c in cohorts]
    jobs += [(n, c, m, sg) for n, c in cohorts for m in ("item", "class") for sg in SIGMAS]
    res = {"note": "exploratory, not registered", "grid": [f"{g:g}" for g in GRID], "sigmas": SIGMAS,
           "replicates": REPS, "cohorts": {c: {} for _, c in cohorts}}
    with Pool() as pool:
        for c, key, val, full0 in pool.imap(_run, jobs):
            res["cohorts"][c][key] = val
            res["cohorts"][c]["full_suite_estimate_s"] = full0
            print(f"{c} {key} done", file=sys.stderr, flush=True)
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
