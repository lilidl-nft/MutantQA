"""Generate Chart 6 for Track 5 (Live Agentic DeepSeek Reasoner Evaluation)."""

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

C_PRIMARY = "#0F766E"
C_INDIGO = "#4338CA"
C_AMBER = "#D97706"
C_CORAL = "#DC2626"
C_SLATE = "#475569"
C_GRID = "#E2E8F0"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 11.8,
    "axes.titleweight": "bold",
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.8,
    "savefig.dpi": 200,
    "savefig.bbox": "tight",
})


def main():
    d = json.loads((RES_DIR / "exp5_agentic_deepseek.json").read_text())
    s = d["summary"]

    arms = [
        ("Agente +\npytest solo", "Agent_pytest", C_PRIMARY),
        ("Agente +\nmutmut 3.10", "Agent_mutmut", C_AMBER),
        ("Agente +\nHypothesis", "Agent_Hypothesis", C_INDIGO),
        ("Agente +\nMutantQA (10 t.)", "Agent_MutantQA", C_CORAL),
    ]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.8, 5.2), gridspec_kw={"width_ratios": [1.1, 1.15]})

    # Panel A: Real-defect hits & valid suites (out of 6 tasks, 10-turn budget)
    x = np.arange(len(arms))
    hits_pct = [100.0 * s[k]["hits"] / s[k]["tasks_run"] for _, k, _ in arms]
    cols = [c for _, _, c in arms]
    bars = ax1.bar(x, hits_pct, width=0.55, color=cols)
    ax1.set_xticks(x)
    ax1.set_xticklabels([a[0] for a in arms], fontsize=9.2)
    ax1.set_ylabel("Defectos reales detectados (%)")
    ax1.set_ylim(0, 122)
    ax1.set_title("A. Detección real en vivo (6 bugs · tope 10 turnos)")
    ax1.grid(axis="y", color=C_GRID, linestyle="--", linewidth=0.7)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    for bar, (_, k, _) in zip(bars, arms):
        h = bar.get_height()
        row = s[k]
        sub = f"{row['hits']}/6 ({h:.0f}%)\n${row['total_cost_usd']:.3f} · {row['median_wall_s']:.0f}s"
        ax1.text(bar.get_x() + bar.get_width() / 2, h + 2.2, sub, ha="center", va="bottom", fontsize=8.4, fontweight="bold", color="#1E293B")

    ax1.text(
        0.98, 0.96,
        "Diagnóstico en kth (15 turnos):\nMutantQA mató 11/12 mutantes en T9,\npero gastó 5 turnos leyendo SKILL.md\ny 4 parseando JSON → HIT en T15.",
        transform=ax1.transAxes, ha="right", va="top", fontsize=8.0,
        bbox=dict(boxstyle="round,pad=0.4", facecolor="#FEF2F2", edgecolor="#FCA5A5"),
        color="#991B1B",
    )

    # Panel B: Cost & Friction breakdown (Median tokens & Adapter LOC vs Suite LOC)
    med_k_tok = [s[k]["median_tokens"] / 1000.0 for _, k, _ in arms]
    med_adap = [s[k]["median_adapter_lines"] for _, k, _ in arms]
    med_suite = [s[k]["median_suite_lines"] for _, k, _ in arms]

    w = 0.34
    b_tok = ax2.bar(x - w / 2, med_k_tok, width=w, color="#0284C7", label="Mediana tokens totales (miles)")
    ax2_r = ax2.twinx()
    b_adap = ax2_r.bar(x + w / 2, med_adap, width=w, color=C_CORAL, alpha=0.88, label="Mediana LOC de adaptador (fricción)")

    ax2.set_xticks(x)
    ax2.set_xticklabels([a[0] for a in arms], fontsize=9.2)
    ax2.set_ylabel("Tokens totales por tarea (miles)", color="#0369A1")
    ax2_r.set_ylabel("Líneas de código de adaptador (LOC)", color="#B91C1C")
    ax2.set_ylim(0, max(med_k_tok) * 1.28)
    ax2_r.set_ylim(0, max(max(med_adap), 10) * 1.35)
    ax2.set_title("B. Consumo de tokens y sobrecarga de adaptador")
    ax2.grid(axis="y", color=C_GRID, linestyle="--", linewidth=0.7)
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2_r.spines["top"].set_visible(False)

    for bar, v in zip(b_tok, med_k_tok):
        ax2.text(bar.get_x() + bar.get_width() / 2, v + 2.5, f"{v:.1f}k", ha="center", va="bottom", fontsize=8.3, fontweight="bold", color="#0369A1")
    for bar, v in zip(b_adap, med_adap):
        ax2_r.text(bar.get_x() + bar.get_width() / 2, v + 2.0, f"{v:.0f} L", ha="center", va="bottom", fontsize=8.3, fontweight="bold", color="#B91C1C")

    # Combined legend
    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = ax2_r.get_legend_handles_labels()
    ax2.legend(h1 + h2, l1 + l2, loc="upper left", frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1", fontsize=8.2)

    fig.suptitle("Track 5 · Comparativa agéntica en vivo con DeepSeek Reasoner (mismo modelo, 6 defectos reales, doble replay)", fontsize=12.4, fontweight="bold", y=1.02)
    plt.tight_layout()
    out = CHART_DIR / "chart6_agentic_track5.png"
    plt.savefig(out)
    plt.close(fig)
    shutil.copyfile(out, ARTIFACT_DIR / out.name)
    print(f"Saved and copied {out.name}")


if __name__ == "__main__":
    main()
