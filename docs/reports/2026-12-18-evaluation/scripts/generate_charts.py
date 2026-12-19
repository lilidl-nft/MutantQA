"""Generate 5 publication-grade executive charts and exact summary stats from Tracks 1-4 JSON."""

import json
import shutil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

EVAL_DIR = Path(__file__).resolve().parent
RES_DIR = EVAL_DIR / "results"
CHART_DIR = EVAL_DIR / "charts"
ARTIFACT_DIR = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/7b590e20-7563-4625-8e31-584363b7147c")

# Cohesive executive color palette (colorblind-friendly, crisp on white)
C_PRIMARY = "#0F766E"    # Deep teal (MutantQA no-share / best MutantQA)
C_TEAL_LT = "#14B8A6"    # Teal (MutantQA default)
C_INDIGO = "#4338CA"     # Indigo (Hypothesis)
C_INDIGO_LT = "#818CF8"  # Light indigo (Hypothesis 10)
C_AMBER = "#D97706"      # Amber (Random10 / alert)
C_CORAL = "#DC2626"      # Red/Coral (regression / Pynguin / baseline slow)
C_SLATE = "#475569"      # Slate (Matched / neutral)
C_GRAY = "#94A3B8"       # Light slate
C_BG = "#FFFFFF"
C_GRID = "#E2E8F0"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.8,
    "figure.facecolor": C_BG,
    "axes.facecolor": C_BG,
    "savefig.dpi": 200,
    "savefig.bbox": "tight",
})


def load_all():
    e1 = json.loads((RES_DIR / "exp1_checkout.json").read_text())
    e2 = json.loads((RES_DIR / "exp2_quixbugs.json").read_text())
    e3a = json.loads((RES_DIR / "exp3a_bugsinpy_dev.json").read_text())
    e3b = json.loads((RES_DIR / "exp3b_bugsinpy_heldout.json").read_text())
    e4 = json.loads((RES_DIR / "exp4_engines.json").read_text())
    return e1, e2, e3a, e3b, e4


def make_chart1(e1):
    """Chart 1: Wall-clock speedup & ablation on checkout.py."""
    s = e1["summary"]
    items = [
        ("CUR + isolate-process\n(sin pool, con sharing)", s["CUR_anneal_isolate"]["median_wall_s"], C_CORAL),
        ("B1 (0c22598)\n(baseline previo)", s["B1_anneal"]["median_wall_s"], C_AMBER),
        ("B0 (338e2b7)\n(control histórico)", s["B0_anneal"]["median_wall_s"], C_AMBER),
        ("CUR --jobs 4\n(4 workers, archivo chico)", s["CUR_anneal_jobs4"]["median_wall_s"], C_GRAY),
        ("CUR + operators all\n(36 mutantes)", s["CUR_anneal_ops_all"]["median_wall_s"], C_TEAL_LT),
        ("CUR --no-witness-sharing\n(pool sin compartir)", s["CUR_anneal_no_share"]["median_wall_s"], C_PRIMARY),
        ("CUR default (0473a80)\n(pool + cache + sharing)", s["CUR_anneal"]["median_wall_s"], C_PRIMARY),
        ("CUR --no-cache\n(pool + sharing)", s["CUR_anneal_no_cache"]["median_wall_s"], C_TEAL_LT),
    ]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.2), gridspec_kw={"width_ratios": [1.35, 1]})
    labels = [x[0] for x in items][::-1]
    vals = [x[1] for x in items][::-1]
    colors = [x[2] for x in items][::-1]

    bars = ax1.barh(labels, vals, color=colors, height=0.62, edgecolor="none")
    ax1.set_xlabel("Tiempo mediano de reloj (segundos, menor es mejor)")
    ax1.set_title("A. Aceleración y ablación de latencia (checkout.py, 3 semillas)")
    ax1.grid(axis="x", color=C_GRID, linestyle="--", linewidth=0.7)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.set_xlim(0, max(vals) * 1.22)

    b1_t = s["B1_anneal"]["median_wall_s"]
    for bar, v in zip(bars, vals):
        speedup = b1_t / v
        tag = f"{v:.2f} s ({speedup:.1f}×)" if v < 2.0 else f"{v:.2f} s"
        ax1.text(v + 0.2, bar.get_y() + bar.get_height() / 2, tag, va="center", fontsize=9, fontweight="bold", color="#1E293B")

    # Right panel: Kills & Suite Size across search modes and operators
    modes = [
        ("Solo existentes\n(none)", s["CUR_none"]["median_killed_after"], s["CUR_none"]["mutants"], s["CUR_none"]["median_generated"]),
        ("Búsqueda\naleatoria", s["CUR_random"]["median_killed_after"], s["CUR_random"]["mutants"], s["CUR_random"]["median_generated"]),
        ("Genética\n(CUR)", s["CUR_genetic"]["median_killed_after"], s["CUR_genetic"]["mutants"], s["CUR_genetic"]["median_generated"]),
        ("Anneal default\n(con sharing)", s["CUR_anneal"]["median_killed_after"], s["CUR_anneal"]["mutants"], s["CUR_anneal"]["median_generated"]),
        ("Anneal\n--no-share", s["CUR_anneal_no_share"]["median_killed_after"], s["CUR_anneal_no_share"]["mutants"], s["CUR_anneal_no_share"]["median_generated"]),
        ("Anneal\n--ops all", s["CUR_anneal_ops_all"]["median_killed_after"], s["CUR_anneal_ops_all"]["mutants"], s["CUR_anneal_ops_all"]["median_generated"]),
    ]
    x = np.arange(len(modes))
    kill_pct = [100.0 * m[1] / m[2] for m in modes]
    gen_cnt = [m[3] for m in modes]

    b_bars = ax2.bar(x, kill_pct, width=0.55, color=[C_GRAY, C_AMBER, C_TEAL_LT, C_PRIMARY, C_PRIMARY, C_INDIGO])
    ax2.set_xticks(x)
    ax2.set_xticklabels([m[0] for m in modes], fontsize=8.5)
    ax2.set_ylabel("Mutantes eliminados (%)")
    ax2.set_ylim(0, 114)
    ax2.set_title("B. Eficacia de mutación y tamaño generado")
    ax2.grid(axis="y", color=C_GRID, linestyle="--", linewidth=0.7)
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    for bar, m, pct in zip(b_bars, modes, kill_pct):
        ax2.text(
            bar.get_x() + bar.get_width() / 2,
            pct + 2.2,
            f"{int(m[1])}/{m[2]}\n(+{int(m[3])} tests)",
            ha="center", va="bottom", fontsize=8.3, fontweight="bold", color="#1E293B",
        )

    fig.suptitle("Track 1 · Control interno y ablación de ADR-011–014 (MutantQA 0473a80 vs. B0/B1)", fontsize=13.5, fontweight="bold", y=1.02)
    plt.tight_layout()
    out = CHART_DIR / "chart1_speedup_ablation.png"
    plt.savefig(out)
    plt.close(fig)
    return out


def make_chart2(e2, e3a, e3b):
    """Chart 2: Pareto frontier — Real-defect recall vs. median runtime & suite size."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.0, 5.6))

    # Panel A: QuixBugs (36 trials, 12 programs)
    s2 = e2["summary"]
    pts_q = [
        ("MutantQA default", s2["MutantQA_CUR_anneal"], C_TEAL_LT, (24, -12), True),
        ("MutantQA --no-share", s2["MutantQA_CUR_no_share"], C_PRIMARY, (24, 10), True),
        ("MutantQA +sup novel", s2["MutantQA_CUR_sup_novel"], "#0D9488", (-105, -24), True),
        ("MutantQA +ops all", s2["MutantQA_CUR_ops_all"], "#115E59", (-98, -44), True),
        ("Matched (3c)", s2["Matched"], C_SLATE, (10, -4), False),
        ("Random10", s2["Random10"], C_AMBER, (10, -6), False),
        ("Hypothesis 10", s2["Hypothesis_10"], C_INDIGO_LT, (-82, -26), True),
        ("Hypothesis 50", s2["Hypothesis_50"], C_INDIGO, (-105, 8), True),
        ("Pynguin 0.48", s2["Pynguin_0.48"], C_CORAL, (-84, 12), True),
    ]
    for label, row, col, offset, arrow in pts_q:
        t = max(0.002, row["median_wall_s"])
        y = 100.0 * row["trial_hits"] / row["trials"]
        sz = max(48, row["median_cases"] * 11)
        ax1.scatter(t, y, s=sz, color=col, alpha=0.88, edgecolors="#0F172A", linewidth=0.9, zorder=4)
        kw = dict(arrowprops=dict(arrowstyle="-", color="#94A3B8", lw=0.8)) if arrow else {}
        ax1.annotate(
            f"{label}\n({row['trial_hits']}/36 · {row['median_cases']:.0f}c)",
            xy=(t, y), xytext=offset, textcoords="offset points",
            fontsize=8, fontweight="bold", color="#1E293B", **kw,
        )
    ax1.set_xscale("log")
    ax1.set_xlim(0.001, 22)
    ax1.set_ylim(-10, 118)
    ax1.set_xlabel("Tiempo mediano por ejecución (segundos, escala log)")
    ax1.set_ylabel("Tasa de detección en ensayos (%)")
    ax1.set_title("A. QuixBugs (12 programas × 3 semillas = 36 ensayos)")
    ax1.grid(True, which="major", color=C_GRID, linestyle="--", linewidth=0.7)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # Panel B: Combined BugsInPy Real Historical Defects (Dev 24 + Held-out 21 = 45 trials)
    s3a, s3b = e3a["summary"], e3b["summary"]
    arms_b = [
        ("MutantQA default", "MutantQA_CUR_anneal", C_TEAL_LT, (-108, -28), True),
        ("MutantQA --no-share", "MutantQA_CUR_no_share", C_PRIMARY, (-118, 12), True),
        ("MutantQA +sup novel", "MutantQA_CUR_sup_novel", "#0D9488", (22, 16), True),
        ("MQA +novel+no-share", "MutantQA_CUR_sup_novel_noshare", "#065F46", (-118, 22), True),
        ("MutantQA +ops all", "MutantQA_CUR_ops_all", "#115E59", (22, -18), True),
        ("Matched", "Matched", C_SLATE, (10, -4), False),
        ("Random10", "Random10", C_AMBER, (10, -4), False),
        ("Hypothesis 10", "Hypothesis_10", C_INDIGO_LT, (10, -4), False),
        ("Hypothesis 50", "Hypothesis_50", C_INDIGO, (18, 4), False),
    ]
    for label, key, col, offset, arrow in arms_b:
        hits = s3a[key]["trial_hits"] + s3b[key]["trial_hits"]
        tot = s3a[key]["trials"] + s3b[key]["trials"]
        cases_avg = (s3a[key]["total_cases"] + s3b[key]["total_cases"]) / tot
        med_t = max(0.002, (s3a[key]["median_wall_s"] + s3b[key]["median_wall_s"]) / 2)
        y = 100.0 * hits / tot
        sz = max(48, cases_avg * 11)
        ax2.scatter(med_t, y, s=sz, color=col, alpha=0.88, edgecolors="#0F172A", linewidth=0.9, zorder=4)
        kw = dict(arrowprops=dict(arrowstyle="-", color="#94A3B8", lw=0.8)) if arrow else {}
        ax2.annotate(
            f"{label}\n({hits}/{tot} · {cases_avg:.1f}c)",
            xy=(med_t, y), xytext=offset, textcoords="offset points",
            fontsize=8, fontweight="bold", color="#1E293B", **kw,
        )
    ax2.set_xscale("log")
    ax2.set_xlim(0.001, 22)
    ax2.set_ylim(32, 92)
    ax2.set_xlabel("Tiempo mediano por ejecución (segundos, escala log)")
    ax2.set_ylabel("Tasa de detección en ensayos (%)")
    ax2.set_title("B. BugsInPy real (Dev 24 + Inéditos 21 = 45 ensayos)")
    ax2.grid(True, which="major", color=C_GRID, linestyle="--", linewidth=0.7)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    fig.suptitle("Curva de costo-beneficio: Detección real vs. latencia y tamaño de suite (tamaño de burbuja = casos/ensayo)", fontsize=12.8, fontweight="bold", y=1.02)
    plt.tight_layout()
    out = CHART_DIR / "chart2_recall_pareto.png"
    plt.savefig(out)
    plt.close(fig)
    return out


def make_chart3(e2, e3a, e3b):
    """Chart 3: Side-by-side detection across QuixBugs, BugsInPy Dev, and BugsInPy Held-out Unseen."""
    arms = [
        ("MutantQA\ndefault", "MutantQA_CUR_anneal"),
        ("MutantQA\n--no-share", "MutantQA_CUR_no_share"),
        ("MutantQA\n+sup novel", "MutantQA_CUR_sup_novel"),
        ("MutantQA\n+ops all", "MutantQA_CUR_ops_all"),
        ("Matched\n(mismo tam.)", "Matched"),
        ("Random10", "Random10"),
        ("Hypothesis\n10", "Hypothesis_10"),
        ("Hypothesis\n50", "Hypothesis_50"),
    ]
    x = np.arange(len(arms))
    w = 0.25

    q_pct = [100.0 * e2["summary"][k]["trial_hits"] / e2["summary"][k]["trials"] for _, k in arms]
    d_pct = [100.0 * e3a["summary"][k]["trial_hits"] / e3a["summary"][k]["trials"] for _, k in arms]
    h_pct = [100.0 * e3b["summary"][k]["trial_hits"] / e3b["summary"][k]["trials"] for _, k in arms]

    q_raw = [f"{e2['summary'][k]['trial_hits']}/36" for _, k in arms]
    d_raw = [f"{e3a['summary'][k]['trial_hits']}/24" for _, k in arms]
    h_raw = [f"{e3b['summary'][k]['trial_hits']}/21" for _, k in arms]

    fig, ax = plt.subplots(figsize=(13.8, 5.6))
    b1 = ax.bar(x - w, q_pct, width=w, label="QuixBugs (12 prog. · 36 ensayos)", color=C_PRIMARY)
    b2 = ax.bar(x, d_pct, width=w, label="BugsInPy Dev: tqdm + youtube-dl (8 bugs · 24 ensayos)", color=C_AMBER)
    b3 = ax.bar(x + w, h_pct, width=w, label="BugsInPy Inéditos: httpie + cookiecutter + thefuck (7 bugs · 21 ensayos)", color=C_INDIGO)

    for bars, raws in ((b1, q_raw), (b2, d_raw), (b3, h_raw)):
        for bar, txt in zip(bars, raws):
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 1.5, txt, ha="center", va="bottom", fontsize=7.9, fontweight="bold", color="#1E293B")

    ax.set_xticks(x)
    ax.set_xticklabels([a[0] for a in arms], fontsize=9)
    ax.set_ylabel("Aciertos por semilla (%)")
    ax.set_ylim(0, 126)
    ax.set_title("Detección real por benchmark: Control (QuixBugs) vs. Desarrollo vs. Proyectos Inéditos (Anti-filtración)")
    ax.legend(loc="upper left", frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1", fontsize=8.8)
    ax.grid(axis="y", color=C_GRID, linestyle="--", linewidth=0.7)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax.text(
        0.99, 0.97,
        "Pynguin 0.48 (con tipos): 0/36 en QuixBugs (13 timeouts, 14 sin tests elegibles, 9 fallos).",
        transform=ax.transAxes, ha="right", va="top", fontsize=8.3,
        bbox=dict(boxstyle="round,pad=0.4", facecolor="#FEF2F2", edgecolor="#FCA5A5"),
        color="#991B1B",
    )

    plt.tight_layout()
    out = CHART_DIR / "chart3_benchmark_comparison.png"
    plt.savefig(out)
    plt.close(fig)
    return out


def make_chart4(e4):
    """Chart 4: Independent Cosmic Ray Hidden Oracle (281 mutants across 5 targets) vs Branch Coverage."""
    targets = [
        ("checkout.py\n(91 mut.)", e4["checkout_cosmic_ray_oracle"]),
        ("is_valid_parens\n(31 mut.)", e4["quixbugs_cosmic_ray_oracle"]["is_valid_parenthesization"]["arms"]),
        ("max_sublist\n(18 mut.)", e4["quixbugs_cosmic_ray_oracle"]["max_sublist_sum"]["arms"]),
        ("find_first\n(97 mut.)", e4["quixbugs_cosmic_ray_oracle"]["find_first_in_sorted"]["arms"]),
        ("quicksort\n(44 mut.)", e4["quixbugs_cosmic_ray_oracle"]["quicksort"]["arms"]),
    ]

    arm_specs = [
        ("MutantQA --no-share", "MutantQA_no_share", C_PRIMARY),
        ("Hypothesis 50", "Hypothesis_50", C_INDIGO),
        ("MutantQA default", "MutantQA_anneal", C_TEAL_LT),
        ("MutantQA +ops all", "MutantQA_ops_all", "#115E59"),
        ("Hypothesis 10", "Hypothesis_10", C_INDIGO_LT),
        ("Random10", "Random10", C_AMBER),
        ("Matched", "Matched", C_SLATE),
    ]

    # Aggregate over all 281 independent Cosmic Ray mutants
    agg = []
    for label, key, col in arm_specs:
        k = sum(t[1][key]["killed"] for t in targets)
        tot = sum(t[1][key]["total"] for t in targets)
        agg.append((label, k, tot, 100.0 * k / tot, col))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.3), gridspec_kw={"width_ratios": [1.05, 1.35]})

    # Left: Aggregate score on 281 hidden mutants
    labels_l = [a[0] for a in agg][::-1]
    pcts_l = [a[3] for a in agg][::-1]
    cols_l = [a[4] for a in agg][::-1]
    raws_l = [f"{a[1]}/{a[2]} ({a[3]:.1f}%)" for a in agg][::-1]

    bars = ax1.barh(labels_l, pcts_l, color=cols_l, height=0.6)
    ax1.set_xlim(0, 118)
    ax1.set_xlabel("Score en oráculo oculto independiente Cosmic Ray (%)")
    ax1.set_title("A. Score agregado (281 mutantes independientes)")
    ax1.grid(axis="x", color=C_GRID, linestyle="--", linewidth=0.7)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    for bar, v, txt in zip(bars, pcts_l, raws_l):
        ax1.text(v + 1.5, bar.get_y() + bar.get_height() / 2, txt, va="center", fontsize=8.8, fontweight="bold", color="#1E293B")

    # Right: Per-target comparison highlighting "100% branch coverage illusion"
    x = np.arange(len(targets))
    w = 0.18
    show_arms = [
        ("MutantQA --no-share", "MutantQA_no_share", C_PRIMARY),
        ("MutantQA default", "MutantQA_anneal", C_TEAL_LT),
        ("Hypothesis 50", "Hypothesis_50", C_INDIGO),
        ("Random10", "Random10", C_AMBER),
        ("Matched", "Matched", C_SLATE),
    ]
    offsets = np.linspace(-2 * w, 2 * w, len(show_arms))
    for (lbl, key, col), off in zip(show_arms, offsets):
        ys = [t[1][key]["score_pct"] for t in targets]
        ax2.bar(x + off, ys, width=w, label=lbl, color=col)

    ax2.set_xticks(x)
    ax2.set_xticklabels([t[0] for t in targets], fontsize=8.8)
    ax2.set_ylabel("Mutantes eliminados en Cosmic Ray (%)")
    ax2.set_ylim(0, 114)
    ax2.set_title("B. Desglose por objetivo (ilusión del 100% de cobertura)")
    ax2.legend(loc="lower right", frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1", fontsize=8)
    ax2.grid(axis="y", color=C_GRID, linestyle="--", linewidth=0.7)
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    ax2.annotate(
        "100% cobertura de ramas,\npero solo 29% en oráculo oculto",
        xy=(1 + offsets[3], 29.5), xytext=(0.45, 48),
        arrowprops=dict(arrowstyle="->", color=C_CORAL, lw=1.2),
        fontsize=8, fontweight="bold", color=C_CORAL,
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#FEF2F2", edgecolor="#FECACA"),
    )

    fig.suptitle("Track 4 · Evaluación independiente con Cosmic Ray (denominador común oculto) y concordancia 32/32 con mutmut", fontsize=12.6, fontweight="bold", y=1.02)
    plt.tight_layout()
    out = CHART_DIR / "chart4_hidden_oracle_and_coverage.png"
    plt.savefig(out)
    plt.close(fig)
    return out


def make_chart5(e2, e3a, e3b):
    """Chart 5: Combined Jaccard similarity heatmap (81 real-defect trials) + tqdm #9 locality control."""
    arm_keys = [
        ("MQA default", "MutantQA_CUR_anneal"),
        ("MQA --no-share", "MutantQA_CUR_no_share"),
        ("MQA +sup novel", "MutantQA_CUR_sup_novel"),
        ("MQA +ops all", "MutantQA_CUR_ops_all"),
        ("Matched", "Matched"),
        ("Random10", "Random10"),
        ("Hypothesis 10", "Hypothesis_10"),
        ("Hypothesis 50", "Hypothesis_50"),
    ]

    hit_sets = {}
    for label, key in arm_keys:
        s = set()
        for r in e2["rows"]:
            if r["arm"] == key and r["hit"]:
                s.add(("Q", r["task"], r["seed"]))
        for r in e3a["rows"]:
            if r["arm"] == key and r["hit"]:
                s.add(("D", r["task"], r["seed"]))
        for r in e3b["rows"]:
            if r["arm"] == key and r["hit"]:
                s.add(("H", r["task"], r["seed"]))
        hit_sets[label] = s

    n = len(arm_keys)
    mat = np.zeros((n, n))
    for i, (la, _) in enumerate(arm_keys):
        for j, (lb, _) in enumerate(arm_keys):
            u = hit_sets[la] | hit_sets[lb]
            mat[i, j] = len(hit_sets[la] & hit_sets[lb]) / len(u) if u else 0.0

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.4), gridspec_kw={"width_ratios": [1.25, 1.0]})

    im = ax1.imshow(mat, cmap="YlGnBu", vmin=0.45, vmax=1.0)
    lbls = [a[0] for a in arm_keys]
    ax1.set_xticks(range(n))
    ax1.set_yticks(range(n))
    ax1.set_xticklabels(lbls, rotation=35, ha="right", fontsize=8.5)
    ax1.set_yticklabels(lbls, fontsize=8.5)
    ax1.set_title("A. Matriz de similitud de Jaccard (81 ensayos reales)")
    for i in range(n):
        for j in range(n):
            v = mat[i, j]
            tc = "white" if v > 0.78 else "#0F172A"
            ax1.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=8.2, fontweight="bold", color=tc)
    plt.colorbar(im, ax=ax1, fraction=0.046, pad=0.04, label="Similitud de Jaccard")

    # Right panel: tqdm #9 Locality Control (budget 500, narrow boundary 9995..9999 / 10000)
    loc = e3a["locality_control_tqdm9"]
    loc_specs = [
        ("Random10\n(sin búsqueda)", 0, C_AMBER),
        ("Hypothesis 50\n(50 ejemplos)", 0, C_INDIGO),
        ("MutantQA anneal\n(mutate=resample)", sum(r["hit"] for r in loc if r["arm"] == "resampling_anneal"), C_GRAY),
        ("MutantQA genetic\n(mutate=resample)", sum(r["hit"] for r in loc if r["arm"] == "resampling_genetic"), C_GRAY),
        ("MutantQA random\n(mutate=local)", sum(r["hit"] for r in loc if r["arm"] == "local_random"), C_TEAL_LT),
        ("MutantQA anneal\n(mutate=local)", sum(r["hit"] for r in loc if r["arm"] == "local_anneal"), C_TEAL_LT),
        ("MutantQA genetic\n(mutate=local)", sum(r["hit"] for r in loc if r["arm"] == "local_genetic"), C_PRIMARY),
    ]
    l_lbls = [x[0] for x in loc_specs]
    l_vals = [100.0 * x[1] / 3.0 for x in loc_specs]
    l_cols = [x[2] for x in loc_specs]

    bars = ax2.barh(l_lbls, l_vals, color=l_cols, height=0.58)
    ax2.set_xlim(0, 118)
    ax2.set_xlabel("Detecciones en tqdm #9 (%, sobre 3 semillas)")
    ax2.set_title("B. Control de localidad: Frontera estrecha (tqdm #9)")
    ax2.grid(axis="x", color=C_GRID, linestyle="--", linewidth=0.7)
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    for bar, x_item, v in zip(bars, loc_specs, l_vals):
        ax2.text(v + 2, bar.get_y() + bar.get_height() / 2, f"{x_item[1]}/3 ({v:.0f}%)", va="center", fontsize=8.8, fontweight="bold", color="#1E293B")

    fig.suptitle("Solapamiento de hallazgos entre herramientas y condición necesaria para que la búsqueda guiada gane", fontsize=12.6, fontweight="bold", y=1.02)
    plt.tight_layout()
    out = CHART_DIR / "chart5_jaccard_and_locality.png"
    plt.savefig(out)
    plt.close(fig)
    return out, hit_sets


def main():
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    e1, e2, e3a, e3b, e4 = load_all()
    c1 = make_chart1(e1)
    c2 = make_chart2(e2, e3a, e3b)
    c3 = make_chart3(e2, e3a, e3b)
    c4 = make_chart4(e4)
    c5, hit_sets = make_chart5(e2, e3a, e3b)

    for p in (c1, c2, c3, c4, c5):
        dst = ARTIFACT_DIR / p.name
        shutil.copyfile(p, dst)
        print(f"Copied {p.name} -> {dst}")

    # Print exact exclusive detections and combined Jaccard for report precision
    print("\n=== COMBINED 81-TRIAL REAL DEFECT STATS (36 QuixBugs + 24 Dev + 21 Held-out) ===")
    for k, s in hit_sets.items():
        print(f"  {k:16s}: {len(s):2d}/81 ({100*len(s)/81:.1f}%)")
    mqa_ns = hit_sets["MQA --no-share"]
    r10 = hit_sets["Random10"]
    h10 = hit_sets["Hypothesis 10"]
    h50 = hit_sets["Hypothesis 50"]
    print("  Exclusive MQA --no-share vs Random10:", sorted(mqa_ns - r10))
    print("  Exclusive Random10 vs MQA --no-share:", sorted(r10 - mqa_ns))
    print("  Exclusive MQA --no-share vs Hypothesis 10:", sorted(mqa_ns - h10))
    print("  Exclusive MQA --no-share vs Hypothesis 50:", sorted(mqa_ns - h50))
    print("  Union MQA --no-share | Random10:", len(mqa_ns | r10), "/ 81")
    print("  Union MQA --no-share | Hypothesis 50:", len(mqa_ns | h50), "/ 81")


if __name__ == "__main__":
    main()
