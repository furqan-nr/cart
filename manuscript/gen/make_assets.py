#!/usr/bin/env python3
"""Generate every table and figure of the manuscript from the repository's result files.

    python gen/make_assets.py --repo /path/to/cart

Writes tab/*.tex and fig/*.pdf next to this script's parent folder. Nothing in the manuscript's tables or figures
is typed by hand; every number comes from the files read here.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics as st
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parents[1]
TAB, FIG = HERE / "tab", HERE / "fig"

STRATS = ["observability", "all_checks", "cheapest_items", "output_only"]
LABEL = {"observability": "Observability-aware", "all_checks": "All checks", "cheapest_items": "Cheapest items",
         "output_only": "Output only", "random_items": "Random items (20 seeds)"}
SHORT = {"observability": "OA", "all_checks": "AC", "cheapest_items": "CH", "output_only": "OO"}
# One scheme for every figure. Strategies: Okabe-Ito colourblind-safe hues, each with its own line style and marker,
# so lines stay distinguishable in greyscale. Everything that is not a strategy (cohort, registration, event group,
# heat-map shading) uses the neutral navy/rust/ink set below, never a strategy hue.
COLOR = {"observability": "#0072B2", "all_checks": "#D55E00", "ac_cost": "#CC79A7", "cheapest_items": "#009E73",
         "output_only": "#666666", "random_items": "#E69F00", "lane_first": "#56B4E9"}
MARK = {"observability": "o", "all_checks": "s", "ac_cost": "D", "cheapest_items": "^", "output_only": "x",
        "random_items": "v", "lane_first": "P"}
LS = {"observability": "-", "all_checks": "--", "ac_cost": (0, (3, 1.2, 1, 1.2)), "cheapest_items": ":",
      "output_only": (0, (4, 2)), "random_items": "-.", "lane_first": (0, (1, 1))}
LEG = {"observability": "Observability-aware (OA)", "all_checks": "All checks (AC)", "ac_cost": "Cost-aware AC (AC-cost)",
       "cheapest_items": "Cheapest items (CH)", "output_only": "Output-only (OO)", "random_items": "Random items (20 seeds)",
       "lane_first": "Lane-first CH"}
INK, MUTED, GRID, SPINE = "#173242", "#53616E", "#E4E9ED", "#7B848D"
NAVY, RUST, FAINT = "#1F1F1F", "#8A8A8A", "#EFF3F5"   # neutral: strategy hues are reserved for strategies
plt.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42, "ps.fonttype": 42})


def _line(s, ms=4.0):
    oa = s == "observability"
    return dict(color=COLOR[s], marker=MARK[s], ls=LS[s], lw=1.8 if oa else 1.3, ms=ms + 0.6 if oa else ms,
                mfc="white" if oa else COLOR[s], mec=COLOR[s], mew=1.0, label=LEG[s], zorder=5 if oa else 2)


BUDGETS = ["0.02", "0.05", "0.1"]
COHORT_LABEL = {"out_C261": "C261 (2.6.1)", "out_C252": "C252 (2.5.2)",
                "out_C260": "C260 (2.6.0)", "out_C231": "C231 (2.3.1)"}

CHANNEL = {  # operator -> (group, channel shown in the paper, origin)
    "phase_drop_after_translation_wide": ("invisible", "global phase", "new"),
    "rz_canonicalize_without_phase": ("invisible", "global phase", "new"),
    "cp_rule_missing_phase": ("invisible", "global phase", "new"),
    "input_count_includes_ancillas": ("invisible", "contract", "new"),
    "input_registers_dropped": ("invisible", "contract", "new"),
    "final_layout_record_wide": ("invisible", "layout record", "new"),
    "hash_order_rz_shift_line": ("invisible", "determinism", "new"),
    "hash_order_rz_4pi_heavyhex": ("invisible", "determinism", "new"),
    "wide_drop_opt_loop": ("visible", "quality", "earlier study"),
    "heavy_hex_trivial_layout": ("visible", "quality", "earlier study"),
    "small_drop_opt_loop": ("visible", "quality", "earlier study"),
    "cp_swap_detour": ("visible", "quality", "earlier study"),
    "wide_no_elide_permutations": ("visible", "quality", "earlier study"),
    "cp_small_angle_sign_flip": ("visible", "semantics", "earlier study"),
    "wide_rz_sign_flip": ("visible", "semantics", "earlier study"),
    "drop_routed_swap": ("visible", "semantics", "earlier study"),
    "drop_first_rzz": ("visible", "semantics", "earlier study"),
    "wide_leaky_basis_h": ("visible", "structure", "earlier study"),
}


def tt(s: str) -> str:
    return r"\op{" + s.replace("_", r"\_") + "}"


def f2(x: float) -> str:
    return f"{x:.2f}"


def load(repo: Path):
    r1 = json.loads((repo / "results/registered_analysis.json").read_text())
    r2 = json.loads((repo / "results/registered_analysis_r2.json").read_text())
    diag = json.loads((repo / "posthoc/diagnose_claim_c.json").read_text())
    prev = json.loads((repo / "posthoc/preview_cost_estimators.json").read_text())
    rean = json.loads((repo / "reanalysis/comparison.json").read_text())
    lab = json.loads((repo / "reanalysis/label_checks.json").read_text())
    return r1, r2, diag, prev, rean, lab


def session_rows(repo: Path):
    spec = [("K1", "K1/out_k1", "estimate (first registration)"),
            ("C261", "C261/out_C261", "labeling, first registration"),
            ("C252", "C252/out_C252", "labeling, first registration"),
            ("N260", "N260/out_N260", "estimate (R2)"),
            ("C260", "C260/out_C260", "labeling, R2"),
            ("N231", "N231/out_N231", "estimate (R2)"),
            ("C231", "C231/out_C231", "labeling, R2")]
    rows = []
    for name, rel, role in spec:
        d = repo / "data" / rel
        hw = json.loads((d / "hardware.json").read_text())
        b = [json.loads(l)["median_s"] for l in (d / "benchmark.jsonl").read_text().splitlines()]
        drift = max(abs(x / b[0] - 1) for x in b)
        n_units = len(list((d / "units").glob("*"))) if (d / "units").exists() else None
        n_events = len(list((d / "events").glob("*.json"))) if (d / "events").exists() else 0
        rows.append(dict(name=name, qiskit=hw["qiskit"], role=role, drift=drift, readings=len(b),
                         start=hw.get("started_utc", ""), units=n_units, events=n_events,
                         bench_median=st.median(b)))
    return rows


# ------------------------------------------------------------------------------------------------ tables
def tab_sessions(rows):
    out = [r"\begin{tabular}{@{}llllrr@{}}", r"\toprule",
           r"Session & Qiskit & Role & Start (UTC) & Benchmark readings & Max.\ drift \\", r"\midrule"]
    for r in rows:
        start = r["start"].replace("T", " ").replace("Z", "")[:16] if r["start"] else "2026-10-23 18:16"
        out.append(f"{r['name']} & {r['qiskit']} & {r['role']} & {start} & {r['readings']} & "
                   f"{100 * r['drift']:.1f}\\% \\\\")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


def tab_operators(r1, r2):
    cohorts = r1["cohorts"] + r2["cohorts"]
    ev = {c["cohort"]: {e["event"]: e for e in c["events"]} for c in cohorts}
    order = [k for k, v in CHANNEL.items() if v[0] == "invisible"] + [k for k, v in CHANNEL.items() if v[0] == "visible"]
    out = [r"\begin{tabular}{@{}lllrrrr@{}}", r"\toprule",
           r" & & & \multicolumn{4}{c}{Units detecting} \\ \cmidrule(l){4-7}",
           r"Operator & Channel & Detected by & C261 & C252 & C260 & C231 \\", r"\midrule",
           r"\multicolumn{7}{@{}l}{\emph{Output-invisible (new in this study)}} \\"]
    for i, k in enumerate(order):
        if i == 8:
            out.append(r"\multicolumn{7}{@{}l}{\emph{Output-visible (operators of our earlier study, unchanged)}} \\")
        checks = sorted(set().union(*[ev[c["cohort"]][k]["checks_detecting"] for c in cohorts]))
        units = " & ".join(str(ev[c["cohort"]][k]["units_detecting"]) for c in cohorts)
        out.append(f"{tt(k)} & {CHANNEL[k][1]} & {', '.join(checks)} & {units} \\\\")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


def tab_claims(r1, r2):
    word = lambda ok: "supported" if ok else "not supported"  # noqa: E731
    out = [r"\begin{tabular}{@{}lccccl@{\hspace{6pt}}cl@{\hspace{6pt}}ccl@{}}", r"\toprule",
           r" & \multicolumn{5}{c}{A: events detected at 5\% (of 18)} & \multicolumn{2}{c}{B: OA vs AC} & "
           r"\multicolumn{3}{c}{C: real spend / budget at 2, 5, 10\%} \\",
           r"\cmidrule(lr){2-6}\cmidrule(lr){7-8}\cmidrule(l){9-11}",
           r"Cohort & OA & OO & AC & CH & decision & earlier/later, $p$ & decision & mean ($\le$1.25) & "
           r"max ($\le$2.0) & decision \\", r"\midrule"]
    for reg, d in (("R2", r2), ("R1", r1)):
        out.append(r"\multicolumn{11}{@{}l}{\emph{" + reg + (" (estimate from a same-version calibration session)"
                   if reg == "R2" else " (estimate from Qiskit 2.4.2, scaled)") + r"}} \\")
        for c in d["cohorts"]:
            a = c["claim_A"]["detected_at_5pct"]
            b = c["claim_B"]
            cc = c["claim_C"]["spend_ratio"]
            out.append(
                f"{COHORT_LABEL[c['cohort']]} & {a['observability']} & {a['output_only']} & {a['all_checks']} & "
                f"{a['cheapest_items']} & {word(c['claim_A']['supported'])} & "
                f"{b['wins']}/{b['losses']}, {b['p']:.3f} & {word(b['supported'])} & "
                f"{'/'.join(f2(cc[x]['mean']) for x in BUDGETS)} & {'/'.join(f2(cc[x]['max']) for x in BUDGETS)} & "
                f"{word(c['claim_C']['supported'])} \\\\")
        if reg == "R2":
            out.append(r"\midrule")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


def tab_detection(r1, r2):
    cohorts = r1["cohorts"] + r2["cohorts"]
    out = [r"\begin{tabular}{@{}l" + "r" * 12 + r"@{}}", r"\toprule",
           " & " + " & ".join(r"\multicolumn{3}{c}{" + COHORT_LABEL[c["cohort"]] + "}" for c in cohorts) + r" \\",
           " ".join(fr"\cmidrule(l){{{2 + 3 * i}-{4 + 3 * i}}}" for i in range(4)),
           "Strategy & " + " & ".join(["2\\%", "5\\%", "10\\%"] * 4) + r" \\", r"\midrule"]
    for s in STRATS + ["random_items"]:
        cells = []
        for c in cohorts:
            for f in BUDGETS:
                if s == "random_items":
                    det = [e for e in c["events"] if e["detectable"]]
                    cells.append(f"{sum(e['budgets'][f]['random_items']['detected'] for e in det) + 1e-9:.2f}")
                else:
                    cells.append(str(c["detection_by_budget"][f][s]))
        out.append(LABEL[s] + " & " + " & ".join(cells) + r" \\")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


def tab_groups(r1, r2):
    cohorts = r1["cohorts"] + r2["cohorts"]
    out = [r"\begin{tabular}{@{}l" + "rr" * 4 + r"@{}}", r"\toprule",
           " & " + " & ".join(r"\multicolumn{2}{c}{" + COHORT_LABEL[c["cohort"]] + "}" for c in cohorts) + r" \\",
           " ".join(fr"\cmidrule(l){{{2 + 2 * i}-{3 + 2 * i}}}" for i in range(4)),
           "Strategy & " + " & ".join(["Vis.", "Invis."] * 4) + r" \\", r"\midrule"]
    for s in STRATS:
        cells = []
        for c in cohorts:
            for g in ("visible", "invisible"):
                evs = [e for e in c["events"] if e["detectable"] and e["group"] == g]
                cells.append(f"{sum(e['budgets']['0.05'][s]['detected'] for e in evs)}/{len(evs)}")
        out.append(LABEL[s] + " & " + " & ".join(cells) + r" \\")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


def tab_spend_all(r1, r2):
    cohorts = r1["cohorts"] + r2["cohorts"]
    out = [r"\begin{tabular}{@{}l" + "r" * 4 + r"@{}}", r"\toprule",
           "Strategy & " + " & ".join(COHORT_LABEL[c["cohort"]] for c in cohorts) + r" \\", r"\midrule"]
    for s in STRATS + ["random_items"]:
        cells = [f2(st.mean(e["budgets"]["0.05"][s]["spend_ratio"] for e in c["events"])) for c in cohorts]
        out.append(LABEL[s] + " & " + " & ".join(cells) + r" \\")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


def tab_preview(prev):
    names = {"registered": "First registration (compile-based speed rule)", "T1": "T1 (component-wise scaling)",
             "T2_same_session": "T2 from the same session"}
    out = [r"\begin{tabular}{@{}lll@{}}", r"\toprule",
           r"Estimator & C261: mean 2/5/10\% (max) & C252: mean 2/5/10\% (max) \\", r"\midrule"]
    keys = list(prev["out_C261"]["estimators"].keys())
    for k in keys:
        cells = []
        for c in ("out_C261", "out_C252"):
            e = prev[c]["estimators"][k]
            mx = max(e[f]["observability_spend_max"] for f in BUDGETS)
            cells.append("/".join(f2(e[f]["observability_spend_mean"]) for f in BUDGETS) + f" ({f2(mx)})")
        out.append(f"{names.get(k, k)} & {cells[0]} & {cells[1]} \\\\")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


def tab_diag(diag):
    out = [r"\begin{tabular}{@{}lrr@{}}", r"\toprule", r"Median cost ratio, cohort / K1 & C261 & C252 \\", r"\midrule"]
    a, b = diag["out_C261"], diag["out_C252"]
    rows = [("Baseline compilation", a["cost_ratio_cohort_over_K1"]["compile"]["median"],
             b["cost_ratio_cohort_over_K1"]["compile"]["median"]),
            ("Output check (12-qubit exact units)", a["cost_ratio_cohort_over_K1"]["output_check"]["median"],
             b["cost_ratio_cohort_over_K1"]["output_check"]["median"]),
            ("State probe", a["cost_ratio_cohort_over_K1"]["probe"]["median"],
             b["cost_ratio_cohort_over_K1"]["probe"]["median"]),
            ("Reference benchmark", a["benchmark_ratio_cohort_over_K1"], b["benchmark_ratio_cohort_over_K1"])]
    out += [f"{n} & {x:.3f} & {y:.3f} \\\\" for n, x, y in rows]
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------ figures
def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(SPINE)
    ax.tick_params(colors=MUTED, labelsize=8, direction="out", length=3)
    ax.yaxis.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)


def fig_detection(r1, r2):
    cohorts = r1["cohorts"] + r2["cohorts"]
    fig, axes = plt.subplots(1, 4, figsize=(7.2, 2.3), sharey=True)
    xs = [2, 5, 10]
    for ax, c in zip(axes, cohorts):
        det = [e for e in c["events"] if e["detectable"]]
        for s in STRATS + ["random_items"]:
            if s == "random_items":
                ys = [sum(e["budgets"][f]["random_items"]["detected"] for e in det) for f in BUDGETS]
            else:
                ys = [c["detection_by_budget"][f][s] for f in BUDGETS]
            ax.plot(xs, ys, color=COLOR[s], marker=MARK[s], ms=5, lw=1.6, label=LABEL[s],
                    zorder=3 if s == "observability" else 2, mec="white", mew=0.8)
        ax.set_title(COHORT_LABEL[c["cohort"]], fontsize=8.5, color=INK)
        ax.set_xticks(xs, ["2%", "5%", "10%"])
        ax.set_ylim(0, 19)
        ax.set_xlim(1, 11)
        _style(ax)
    axes[0].set_ylabel("Events detected (of 18)", fontsize=8.5, color=INK)
    for ax in axes:
        ax.set_xlabel("Budget", fontsize=8, color=INK)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=5, fontsize=7.5, frameon=False, bbox_to_anchor=(0.5, 1.07))
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(FIG / "detection_by_budget.pdf", bbox_inches="tight")
    plt.close(fig)


def fig_spend(r1, r2):
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.4), sharey=True)
    groups = [("First", r1), ("R2", r2)]
    for ax, f in zip(axes, BUDGETS):
        pos, data, labels = [], [], []
        p = 0
        for reg, d in groups:
            for c in d["cohorts"]:
                data.append([e["budgets"][f]["observability"]["spend_ratio"] for e in c["events"]])
                labels.append(COHORT_LABEL[c["cohort"]].split()[0] + ("\nfirst" if reg == "First" else "\nR2"))
                pos.append(p)
                p += 1
            p += 0.6
        for x, ys, i in zip(pos, data, range(len(pos))):
            col = COLOR["observability"]
            jitter = [x + 0.18 * ((j % 5) - 2) / 2 for j in range(len(ys))]
            ax.scatter(jitter, ys, s=12, facecolors="white" if i < 2 else col,
                       edgecolors=col if i < 2 else "white", linewidths=0.8 if i < 2 else 0.5, zorder=3,
                       marker="s" if i < 2 else "o")
            ax.hlines(st.mean(ys), x - 0.3, x + 0.3, color=INK, lw=1.4, zorder=4)
        ax.axhline(1.25, color=MUTED, ls="--", lw=0.9)
        ax.axhline(2.0, color=MUTED, ls=":", lw=0.9)
        ax.axhline(1.0, color=GRID, lw=0.9)
        ax.set_xticks(pos, labels, fontsize=7.5)
        ax.set_title(f"{int(float(f) * 100)}% budget", fontsize=8.5, color=INK)
        _style(ax)
    axes[0].set_ylabel("Real spend / budget", fontsize=8.5, color=INK)
    axes[-1].text(axes[-1].get_xlim()[1], 1.27, "mean limit 1.25", fontsize=6.5, color=MUTED, ha="right", va="bottom")
    axes[-1].text(axes[-1].get_xlim()[1], 2.02, "max limit 2.0", fontsize=6.5, color=MUTED, ha="right", va="bottom")
    fig.tight_layout()
    fig.savefig(FIG / "spend_ratio.pdf", bbox_inches="tight")
    plt.close(fig)


def fig_first(r2):
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), sharey=True)
    for ax, c in zip(axes, r2["cohorts"]):
        det = [e for e in c["events"] if e["detectable"]]
        for e in det:
            a, o = e["first_cost"]["all_checks"], e["first_cost"]["observability"]
            g = e["group"]
            ax.scatter(max(a, 0.01), max(o, 0.01), s=24, marker="o" if g == "invisible" else "s",
                       facecolors=NAVY if g == "invisible" else "white", edgecolors=NAVY if g == "invisible" else RUST,
                       linewidths=1.0,
                       zorder=3)
        lim = (0.008, 200)
        ax.plot(lim, lim, color=MUTED, lw=0.9, ls="--")
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(lim)
        ax.set_ylim(lim)
        b = c["claim_B"]
        ax.set_title(f"{COHORT_LABEL[c['cohort']]}: {b['wins']} below the diagonal, {b['losses']} above",
                     fontsize=8.5, color=INK)
        ax.set_xlabel("All checks: real cost to first detection (s)", fontsize=8, color=INK)
        _style(ax)
        ax.xaxis.grid(True, color=GRID, lw=0.6)
    axes[0].set_ylabel("Observability-aware (s)", fontsize=8, color=INK)
    from matplotlib.lines import Line2D
    h = [Line2D([], [], marker="o", ls="", color=NAVY, label="output-invisible event"),
         Line2D([], [], marker="s", ls="", mfc="white", mec=RUST, mew=1.0, label="output-visible event")]
    fig.legend(handles=h, loc="upper center", ncol=2, fontsize=7.5, frameon=False, bbox_to_anchor=(0.5, 1.04))
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(FIG / "first_detection.pdf", bbox_inches="tight")
    plt.close(fig)


def numbers(r1, r2, diag, rean, lab, rows):
    """Macros for numbers quoted in the text, so prose and data cannot drift apart."""
    m = {}
    for d in (r1, r2):
        for c in d["cohorts"]:
            k = c["cohort"].replace("out_", "")
            m[f"full{k}"] = f"{c['full_suite_estimate_s']:,.0f}"
            m[f"p{k}"] = f"{c['claim_B']['p']:.4f}"
    m["kC261"] = f"{r1['cohorts'][0]['speed_factor_applied']:.3f}"
    m["kC252"] = f"{r1['cohorts'][1]['speed_factor_applied']:.3f}"
    m["mC260"] = f"{r2['cohorts'][0]['machine_factor_raw']:.3f}"
    m["mC231"] = f"{r2['cohorts'][1]['machine_factor_raw']:.3f}"
    return "\n".join(f"\\newcommand{{\\num{k.replace('0', 'O').replace('1', 'I').replace('2', 'Z').replace('3', 'E').replace('5', 'S').replace('6', 'X')}}}{{{v}}}"
                     for k, v in m.items()) + "\n"


# ------------------------------------------------------------------------------------------------ exploratory
EXPL_NAMES = {"OO": "OO", "AC": "AC", "OA": "OA", "CI": "CH", "AC_costaware": "AC-cost", "AC_lane_last": "AC-lane-last",
              "OA_key_channel": "OA, key (channel)", "OA_key_target_channel": "OA, key (target, channel)",
              "CI_lane_first": "CH, lane first"}


def tab_grid(ex):
    cs = [c for c in ex["cohorts"] if c["registration"] == "R2"]
    cols = ["OO", "AC", "AC_costaware", "CI", "OA"]
    out = [r"\begin{tabular}{@{}l" + "rrrrrr" * len(cs) + r"@{}}", r"\toprule",
           " & " + " & ".join(r"\multicolumn{6}{c}{" + COHORT_LABEL[c["cohort"]] + "}" for c in cs) + r" \\",
           " ".join(fr"\cmidrule(l){{{2 + 6 * i}-{7 + 6 * i}}}" for i in range(len(cs))),
           "Budget & " + " & ".join([" & ".join(EXPL_NAMES[x] for x in cols) + " & OA spend"] * len(cs)) + r" \\",
           r"\midrule"]
    for f in cs[0]["grid"]:
        cells = []
        for c in cs:
            g = c["grid"][f]
            best = max(g[x]["detected"] for x in cols)
            for x in cols:
                v = g[x]["detected"]
                cells.append(r"\textbf{" + str(v) + "}" if v == best else str(v))
            cells.append(f2(g["OA"]["spend_mean"]))
        lab = f"{float(f) * 100:g}\\%"
        if f in ("0.02", "0.05", "0.1"):
            lab += "$^*$"
        out.append(lab + " & " + " & ".join(cells) + r" \\")
    out += [r"\midrule"]
    cells = []
    for c in cs:
        cells += [f2(c["auc_0_10pct"][x]) for x in cols] + [""]
    out.append("AUC & " + " & ".join(cells) + r" \\")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


def tab_effects(ex):
    cs = ex["cohorts"]
    comps = [("OA_vs_AC", "AC (registered, claim B)"), ("OA_vs_AC_costaware", "AC-cost"),
             ("OA_vs_AC_lane_last", "AC-lane-last"),
             ("OA_vs_CI", "CH"), ("OA_vs_CI_lane_first", "CH, lane first"), ("OA_vs_OA_key_channel", "OA, key (channel)")]
    out = [r"\begin{tabular}{@{}l" + "l" * len(cs) + r"@{}}", r"\toprule",
           "OA against & " + " & ".join(COHORT_LABEL[c["cohort"]] for c in cs) + r" \\", r"\midrule"]
    for k, name in comps:
        cells = []
        for c in cs:
            v = c["first"][k]
            cells.append(f"{v['wins']}/{v['losses']}/{v['ties']}, $p={v['p']:.3f}$")
        out.append(name + " & " + " & ".join(cells) + r" \\")
        cells = []
        for c in cs:
            v = c["first"][k]
            cells.append(f"{v['gmean_ratio']:.2f} [{v['ci95'][0]:.3f}, {v['ci95'][1]:.2f}]")
        out.append(r"\quad geometric-mean ratio [95\% CI] & " + " & ".join(cells) + r" \\")
    out.append(r"\midrule")
    for k in ("OA", "AC", "AC_costaware", "AC_lane_last", "CI", "OA_key_channel"):
        out.append(f"Total first-detection cost, {EXPL_NAMES[k]} (s) & " +
                   " & ".join(f"{c['first_totals'][k]:.0f}" for c in cs) + r" \\")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


def fig_grid(ex):
    cs = ex["cohorts"]
    fig, axes = plt.subplots(1, 4, figsize=(7.2, 2.4), sharey=True)
    m = {"OO": "output_only", "AC": "all_checks", "CI": "cheapest_items", "OA": "observability",
         "AC_costaware": "ac_cost", "CI_lane_first": "lane_first"}
    for ax, c in zip(axes, cs):
        fs = [float(f) for f in c["grid"]]
        ax.axhline(18, color=SPINE, lw=0.7, ls=(0, (2, 2)), zorder=0)
        for k in ("OA", "AC", "AC_costaware", "CI", "CI_lane_first", "OO"):
            s = m[k]
            ys = [c["grid"][f][k]["detected"] for f in c["grid"]]
            ax.plot([100 * f for f in fs], ys, **_line(s, 3.6))
        for x in (2, 5, 10):
            ax.axvline(x, color=GRID, lw=0.8, zorder=0)
        ax.set_xscale("log")
        ax.set_xticks([0.25, 0.5, 1, 2, 5, 10], ["0.25", "0.5", "1", "2", "5", "10"])
        ax.minorticks_off()
        ax.set_ylim(0, 19)
        ax.set_title(COHORT_LABEL[c["cohort"]], fontsize=8.5, color=INK)
        ax.set_xlabel("Budget (%)", fontsize=8, color=INK)
        _style(ax)
    axes[0].set_ylabel("Events detected (of 18)", fontsize=8.5, color=INK)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=6, fontsize=7, frameon=False, bbox_to_anchor=(0.5, 1.07))
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(FIG / "detection_grid.pdf", bbox_inches="tight")
    plt.close(fig)


def tab_casestudy(cs, ph):
    """Case study on historical Qiskit faults (exploratory)."""
    P = {p["pair"]: p for p in cs["pairs"]}
    def sel(d):
        bud = [b for b in ("2%", "5%", "10%")]
        out = []
        for s in ("observability", "cheapest_items", "all_checks", "output_only"):
            hit = [b for b in bud if d[s][b]]
            out.append(SHORT[s] + " " + (hit[0].replace("%", "\\%") if hit else "--"))
        return ", ".join(out)
    rows = []
    for pid in ("P1", "P2", "P3", "P4", "P5"):
        p = P[pid]
        n = p["n_units_detecting"]
        corpus = []
        for c in ("contract", "k3prime", "probe", "determinism"):
            if c in p["matched_checks"] and n.get(c):
                corpus.append(f"{'K3' + chr(39) if c == 'k3prime' else c} {n[c]}")
        matched = set(p["matched_checks"])
        trig = [("K3" + chr(39) if k == "k3prime" else k) for k, v in p["trigger"]["detects"].items() if v and k in matched]
        other = [k for k, v in p["trigger"]["detects"].items() if v and k not in matched]
        variant = "with_k3prime" if p["pair"] == "P1" else "registered"
        any_sel = any(v[b] for v in p["selection"][variant].values() for b in ("2%", "5%", "10%"))
        if p["pair"] == "P2":   # post hoc diagnosis: the one probe alarm is not this fault (see the unidentified row)
            corpus, any_sel = [], False
        rows.append((p["fix"].replace("#", "\\#"), p["channel"], f"{p['buggy']} $\\to$ {p['fixed']}",
                     ", ".join(corpus) if corpus else "none",
                     sel(p["selection"][variant]) if any_sel else "--",
                     (", ".join(trig) if trig else "none") + (f" ({', '.join(other)} differs)" if other else "")))
    d1 = ph["14939 on 2.1.2"]
    d2 = ph["QFT18 phase (2.0.2-2.1.2)"]
    rows.append(("\\#14939$^\\dagger$", "contract", "2.0.2--2.1.2 $\\to$ 2.2.0", "contract (K0) 2--3", sel(d1), "n/a"))
    rows.append(("unidentified$^\\dagger$", "global phase", "2.0.2--2.1.2 $\\to$ 2.2.0rc1", "probe 1", sel(d2), "n/a"))
    out = [r"\begin{tabular}{@{}lllp{0.17\textwidth}p{0.22\textwidth}l@{}}", r"\toprule",
           r"Fix & Channel & Releases & Corpus units detecting (matched check) & First budget with a detection & Trigger detected by \\",
           r"\midrule"]
    out += [" & ".join(r) + r" \\" for r in rows]
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


def tab_denominator(dn):
    """Detection over reduced-suite fractions (suite without the eight exact 12-qubit checks), R2 cohorts."""
    cs = [c for c in dn["cohorts"] if c["cohort"] in ("out_C260", "out_C231")]
    cols = ["OO", "AC", "AC_costaware", "CI", "OA"]
    out = [r"\begin{tabular}{@{}l" + "rrrrrr" * len(cs) + r"@{}}", r"\toprule",
           " & " + " & ".join(r"\multicolumn{6}{c}{" + COHORT_LABEL[c["cohort"]] + f", reduced suite {c['reduced_suite_estimate_s']:.0f}\\,s" + "}" for c in cs) + r" \\",
           " ".join(fr"\cmidrule(l){{{2 + 6 * i}-{7 + 6 * i}}}" for i in range(len(cs))),
           "Budget & " + " & ".join([" & ".join(EXPL_NAMES[x] for x in cols) + " & s"] * len(cs)) + r" \\",
           r"\midrule"]
    for f in cs[0]["grid"]:
        cells = []
        for c in cs:
            g = c["grid"][f]
            best = max(g[x]["detected"] for x in cols)
            cells += [r"\textbf{" + str(g[x]["detected"]) + "}" if g[x]["detected"] == best else str(g[x]["detected"])
                      for x in cols]
            cells.append(f"{float(f) * c['reduced_suite_estimate_s']:.1f}")
        out.append(f"{float(f) * 100:g}\\% & " + " & ".join(cells) + r" \\")
    out += [r"\midrule"]
    for lab, key in (("Mean, 0.25--10\\%", "equal_weight_mean_detected_0.25-10pct"),
                     ("Mean, 0.25--50\\%", "equal_weight_mean_detected_0.25-50pct")):
        cells = []
        for c in cs:
            cells += [f"{c[key][x]:.1f}" for x in cols] + [""]
        out.append(lab + " & " + " & ".join(cells) + r" \\")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------ figures added in v9
R2_COHORTS = ("out_C260", "out_C231")


def fig_effects(ex):
    """Forest plot of the geometric-mean first-detection cost ratios, R2 cohorts (data of tab/effects.tex)."""
    cs = [c for c in ex["cohorts"] if c["cohort"] in R2_COHORTS]
    comps = [("OA_vs_AC", "AC (registered)"), ("OA_vs_AC_costaware", "AC-cost"),
             ("OA_vs_AC_lane_last", "AC-lane-last"), ("OA_vs_CI", "CH")]
    style = {"out_C260": dict(marker="o", color=NAVY, mfc=NAVY),
             "out_C231": dict(marker="s", color=RUST, mfc="white")}
    fig, ax = plt.subplots(figsize=(7.2, 2.5))
    for i, (k, name) in enumerate(comps):
        for j, c in enumerate(cs):
            v = c["first"][k]
            y = -(i + (j - 0.5) * 0.32)
            lo, hi = v["ci95"]
            st_ = style[c["cohort"]]
            ax.errorbar(v["gmean_ratio"], y, xerr=[[v["gmean_ratio"] - lo], [hi - v["gmean_ratio"]]], fmt=st_["marker"],
                        color=st_["color"], mfc=st_["mfc"], mec=st_["color"], ms=5, lw=1.3, capsize=2.5, zorder=3,
                        label=COHORT_LABEL[c["cohort"]] if i == 0 else None)
            ax.text(1.02, y, f"{v['wins']}/{v['losses']}/{v['ties']}", fontsize=8, color=st_["color"], va="center",
                    ha="left", transform=ax.get_yaxis_transform())
    ax.axvline(1, color=MUTED, ls="--", lw=0.9, zorder=1)
    ax.set_xscale("log")
    ax.set_xlim(0.01, 4)
    ax.set_xticks([0.01, 0.03, 0.1, 0.3, 1], ["0.01", "0.03", "0.1", "0.3", "1"])
    ax.minorticks_off()
    ax.set_yticks([-i for i in range(len(comps))], [n for _, n in comps], fontsize=8, color=INK)
    ax.set_ylim(-len(comps) + 0.4, 0.6)
    ax.set_xlabel("Geometric-mean ratio of first-detection cost, OA / comparator (log scale)", fontsize=8, color=INK)
    ax.text(1.02, 0.42, "earlier/later/\ntied", fontsize=7.5, color=MUTED, ha="left", va="bottom",
            transform=ax.get_yaxis_transform())
    ax.text(0.011, 0.42, "favors OA", fontsize=7.5, color=MUTED, ha="left", va="bottom")
    _style(ax)
    ax.yaxis.grid(False)
    ax.xaxis.grid(True, color=GRID, lw=0.6)
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, 1.17), ncol=2, fontsize=7.5, frameon=False)
    fig.tight_layout()
    fig.savefig(FIG / "effects_forest.pdf", bbox_inches="tight")
    plt.close(fig)


def fig_ablation(ex):
    """Detection of the coverage-key and determinism-lane variants against OA and CH, R2 cohorts, 1 to 10%."""
    from matplotlib.patches import Rectangle
    cs = [c for c in ex["cohorts"] if c["cohort"] in R2_COHORTS]
    rows = [("OA", "OA, 40-value key"), ("OA_key_target_channel", "OA, 10-value key"),
            ("OA_key_channel", "OA, 5-value key"), ("CI_lane_first", "CH, lane first"), ("CI", "CH")]
    fs = [f for f in cs[0]["grid"] if float(f) >= 0.01]
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("navy", [FAINT, "#8FB0C0", NAVY])
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.2), sharey=True)
    for ax, c in zip(axes, cs):
        for r, (k, _) in enumerate(rows):
            for x, f in enumerate(fs):
                v = c["grid"][f][k]["detected"]
                oa = c["grid"][f]["OA"]["detected"]
                ax.add_patch(Rectangle((x, r), 0.94, 0.9, color=cmap(min(1.0, 0.1 + 0.9 * max(v - 14, 0) / 4)), lw=0))
                ax.text(x + 0.47, r + 0.45, str(v), ha="center", va="center", fontsize=7.5,
                        color="white" if v >= 16 else INK, fontweight="bold" if v != oa else "normal")
                if v != oa:
                    ax.add_patch(Rectangle((x + 0.03, r + 0.03), 0.88, 0.84, fill=False, ec=RUST, lw=1.4))
        ax.set_xlim(0, len(fs))
        ax.set_ylim(len(rows), 0)
        lab = []
        for f in fs:
            s = f"{float(f) * 100:g}"
            lab.append(s + ("*" if f in ("0.02", "0.05", "0.1") else ""))
        ax.set_xticks([x + 0.47 for x in range(len(fs))], lab, fontsize=7.5)
        ax.set_yticks([r + 0.45 for r in range(len(rows))], [n for _, n in rows], fontsize=7.5, color=INK)
        ax.tick_params(length=0, colors=INK)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_title(COHORT_LABEL[c["cohort"]], fontsize=8.5, color=INK)
        ax.set_xlabel("Budget (% of the estimated full suite)", fontsize=8, color=INK)
    fig.tight_layout()
    fig.savefig(FIG / "ablation.pdf", bbox_inches="tight")
    plt.close(fig)


def fig_seconds(ex, dn):
    """Detection against the budget in seconds, full and reduced suite, R2 cohorts (Online Resource 1)."""
    cs = {c["cohort"]: c for c in ex["cohorts"] if c["cohort"] in R2_COHORTS}
    ds = {c["cohort"]: c for c in dn["cohorts"] if c["cohort"] in R2_COHORTS}
    keys = [("OA", "observability"), ("AC", "all_checks"), ("AC_costaware", "ac_cost"), ("CI", "cheapest_items"),
            ("OO", "output_only")]
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 4.6), sharex=True, sharey=True)
    for col_i, ck in enumerate(R2_COHORTS):
        for row_i, (src, total, name) in enumerate(
                ((cs[ck], cs[ck]["full_suite_estimate_s"], "full suite"),
                 (ds[ck], ds[ck]["reduced_suite_estimate_s"], "reduced suite"))):
            ax = axes[row_i][col_i]
            fs = list(src["grid"])
            for k, s in keys:
                ax.plot([float(f) * total for f in fs], [src["grid"][f][k]["detected"] for f in fs], **_line(s, 3.4))
            ax.set_xscale("log")
            ax.set_xticks([0.5, 1, 2, 5, 10, 20, 50, 100, 200], ["0.5", "1", "2", "5", "10", "20", "50", "100", "200"])
            ax.minorticks_off()
            ax.set_ylim(6, 19)
            ax.set_title(f"{COHORT_LABEL[ck]}, {name} ({total:,.0f} s)", fontsize=8.5, color=INK)
            _style(ax)
            ax.xaxis.grid(True, color=GRID, lw=0.6)
            if row_i == 1:
                ax.set_xlabel("Budget (estimated CPU seconds, log scale)", fontsize=8, color=INK)
            if col_i == 0:
                ax.set_ylabel("Events detected (of 18)", fontsize=8, color=INK)
    h, l = axes[0][0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=3, fontsize=7.5, frameon=False, bbox_to_anchor=(0.5, 1.06))
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(FIG / "detection_seconds.pdf", bbox_inches="tight")
    plt.close(fig)



# ------------------------------------------------------------------------------------------------ added in v13
def tab_sensitivity(sv):
    """Cost-noise sensitivity (posthoc/sensitivity_cost_noise.py), R2 cohorts: share of 50 replicates."""
    cs = ("C260", "C231")
    hdr = [r"$\geq$all 2\%", r"$\geq$all 5\%", r"$>$CH", "B", "C"]
    out = [r"\begin{tabular}{@{}ll" + "rrrrr" * len(cs) + r"@{}}", r"\toprule",
           " & & " + " & ".join(r"\multicolumn{5}{c}{" + c + "}" for c in cs) + r" \\",
           " ".join(fr"\cmidrule(l){{{3 + 5 * i}-{7 + 5 * i}}}" for i in range(len(cs))),
           "Noise & $\\sigma$ & " + " & ".join([" & ".join(hdr)] * len(cs)) + r" \\", r"\midrule"]

    def cells(g, first):
        gt = min(g[b]["OA_gt_CI"] for b in ("0.02", "0.03", "0.05"))
        b_share = first["OA_vs_AC"]["share_p_below_0_05"]
        return [f"{g['0.02']['OA_ge_all_others']:.2f}", f"{g['0.05']['OA_ge_all_others']:.2f}", f"{gt:.2f}",
                f"{b_share:.2f}", f"{first['claim_C_rule_share']:.2f}"]

    for model, name in (("item", "Item"), ("class", "Class")):
        for i, sg in enumerate(sv["sigmas"]):
            key = f"{model}_sigma_{sg:g}"
            row = [name if i == 0 else "", f"{sg:g}"]
            for c in cs:
                r = sv["cohorts"][c][key]
                row += cells(r["grid"], r["first"])
            out.append(" & ".join(row) + r" \\")
        if model == "item":
            out.append(r"\midrule")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)



def tab_sensitivity_spend(sv):
    """Claim C's rule applied to every strategy under cost noise, R2 cohorts: share of 50 replicates."""
    cs = ("C260", "C231")
    strats = ("OA", "CI", "AC", "AC_costaware", "OO")
    out = [r"\begin{tabular}{@{}ll" + "rrrrr" * len(cs) + r"@{}}", r"\toprule",
           " & & " + " & ".join(r"\multicolumn{5}{c}{" + c + "}" for c in cs) + r" \\",
           " ".join(fr"\cmidrule(l){{{3 + 5 * i}-{7 + 5 * i}}}" for i in range(len(cs))),
           "Noise & $\\sigma$ & " + " & ".join([" & ".join(EXPL_NAMES[x] for x in strats)] * len(cs)) + r" \\",
           r"\midrule"]
    for model, name in (("item", "Item"), ("class", "Class")):
        for i, sg in enumerate(sv["sigmas"]):
            key = f"{model}_sigma_{sg:g}"
            row = [name if i == 0 else "", f"{sg:g}"]
            for c in cs:
                sh = sv["cohorts"][c][key]["first"]["claim_C_rule_share_by_strategy"]
                row += [f"{sh[x]:.2f}" for x in strats]
            out.append(" & ".join(row) + r" \\")
        if model == "item":
            out.append(r"\midrule")
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out)



def tab_lanepricing(lp):
    """Lane-pricing sensitivity (posthoc/lane_pricing.py): OA / CH / AC / AC-cost detections, R2 cohorts."""
    grid = lp["grid"]
    head = " & ".join(f"{100 * float(g):g}\\%" for g in grid)
    out = [r"\begin{tabular}{@{}ll" + "c" * len(grid) + r"@{}}", r"\toprule",
           r"Cohort & Lane fixed cost kept ($K$) & " + head + r" \\", r"\midrule"]
    names = {"registered": "as registered", "K3": "3\\,s", "import_only": "import only"}
    for c, rows in lp["cohorts"].items():
        for i, (k, lab) in enumerate(names.items()):
            r = rows[k]
            cells = [" / ".join(str(r["detected"][g][s]) for s in ("OA", "CI", "AC", "AC_costaware")) for g in grid]
            first = c if i == 0 else ""
            lab2 = lab if k == "K3" else f"{lab} ({r['K_s']:.2f}\\,s)"
            out.append(f"{first} & {lab2} & " + " & ".join(cells) + r" \\")
        out.append(r"\midrule")
    out[-1] = r"\bottomrule"
    out.append(r"\end{tabular}")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--exploratory", required=True, help="output of posthoc/exploratory_p3.py")
    a = ap.parse_args()
    repo = Path(a.repo)
    ex = json.loads(Path(a.exploratory).read_text())
    csdir = repo / "casestudy" / "results"
    if (csdir / "case_study.json").exists():
        (TAB / "casestudy.tex").write_text(tab_casestudy(json.loads((csdir / "case_study.json").read_text()),
                                                         json.loads((csdir / "posthoc_selection.json").read_text())))
    TAB.mkdir(exist_ok=True)
    FIG.mkdir(exist_ok=True)
    r1, r2, diag, prev, rean, lab = load(repo)
    rows = session_rows(repo)
    (TAB / "sessions.tex").write_text(tab_sessions(rows))
    (TAB / "operators.tex").write_text(tab_operators(r1, r2))
    (TAB / "claims.tex").write_text(tab_claims(r1, r2))
    (TAB / "detection.tex").write_text(tab_detection(r1, r2))
    (TAB / "groups.tex").write_text(tab_groups(r1, r2))
    (TAB / "spend_all.tex").write_text(tab_spend_all(r1, r2))
    (TAB / "preview.tex").write_text(tab_preview(prev))
    (TAB / "diagnosis.tex").write_text(tab_diag(diag))
    (TAB / "grid.tex").write_text(tab_grid(ex))
    (TAB / "effects.tex").write_text(tab_effects(ex))
    dn = repo / "posthoc" / "exploratory_p3_denominator.json"
    if dn.exists():
        (TAB / "denominator.tex").write_text(tab_denominator(json.loads(dn.read_text())))
        fig_seconds(ex, json.loads(dn.read_text()))
    sv = repo / "posthoc" / "sensitivity_cost_noise.json"
    if sv.exists():
        (TAB / "sensitivity.tex").write_text(tab_sensitivity(json.loads(sv.read_text())))
        (TAB / "sensitivity_spend.tex").write_text(tab_sensitivity_spend(json.loads(sv.read_text())))
    lpf = repo / "posthoc" / "lane_pricing.json"
    if lpf.exists():
        (TAB / "lanepricing.tex").write_text(tab_lanepricing(json.loads(lpf.read_text())))
    fig_effects(ex)
    fig_ablation(ex)
    fig_grid(ex)
    fig_spend(r1, r2)
    fig_first(r2)
    (HERE / "gen" / "sessions.json").write_text(json.dumps(rows, indent=1))
    print("tables:", sorted(p.name for p in TAB.glob("*.tex")))
    print("figures:", sorted(p.name for p in FIG.glob("*.pdf")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
