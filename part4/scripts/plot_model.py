#!/usr/bin/env python3
"""Plot analytical predictions against measurements."""

import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

PART4 = Path(__file__).resolve().parents[1]
RESULTS = PART4 / "results"
PLOTS = PART4 / "plots"

PLOTS.mkdir(exist_ok=True)

def load(name):
    with (RESULTS / name).open() as f:
        return list(csv.DictReader(f))

def save(fig, name):
    fig.tight_layout()

    for ext in ("png", "pdf"):
        fig.savefig(
            PLOTS / f"{name}.{ext}",
            dpi=300,
            bbox_inches="tight"
        )

    plt.close(fig)
    print("Created:", name)

pred = load("model_predictions.csv")
low = load("low_latency_predictions.csv")

colors = {
    "strips": "#D97706",
    "blocks": "#2563EB"
}

plt.rcParams.update({
    "font.size": 11,
    "axes.grid": True,
    "grid.alpha": 0.25,
})

# 13: Predicted versus measured runtime.

fig, axes = plt.subplots(
    1, 3, figsize=(16, 5)
)

for ax, n in zip(axes, (512, 2048, 8192)):
    for d in ("strips", "blocks"):
        for placement in ("node", "slot"):
            rows = sorted(
                [r for r in pred
                 if r["set"] == "strong"
                 and int(r["N"]) == n
                 and r["decomp"] == d
                 and r["placement"] == placement],
                key=lambda r: int(r["P"])
            )

            if placement == "slot":
                rows = [
                    r for r in pred
                    if r["set"] == "strong"
                    and int(r["N"]) == n
                    and r["decomp"] == d
                    and int(r["P"]) == 1
                ] + rows

            for config in ("4/4/4", "2/2/2"):
                group = [
                    r for r in rows
                    if r["vcpu_config"] == config
                ]

                if not group:
                    continue

                x = [int(r["P"]) for r in group]
                marker = (
                    "D" if config == "2/2/2"
                    else "o" if placement == "node"
                    else "s"
                )

                label = (
                    f"{d} {placement}"
                    if config == "4/4/4"
                    else "_nolegend_"
                )

                ax.plot(
                    x,
                    [float(r["measured_total_s"])
                     for r in group],
                    color=colors[d],
                    marker=marker,
                    linestyle=(
                        "-" if placement == "node"
                        else "--"
                    ),
                    markerfacecolor=(
                        "none" if config == "2/2/2"
                        else colors[d]
                    ),
                    label=label
                )

                ax.plot(
                    x,
                    [float(r["pred_total_s"])
                     for r in group],
                    color=colors[d],
                    marker=marker,
                    markerfacecolor="none",
                    linestyle=":",
                    alpha=0.7
                )

    ax.set_title(f"N = {n}")
    ax.set_xlabel("MPI ranks")
    ax.set_ylabel("Runtime (s)")
    ax.set_xticks([1, 2, 4, 6])
    ax.set_yscale("log")

axes[0].legend(fontsize=8)

fig.suptitle(
    "Predicted versus measured strong scaling\n"
    "Dotted: model; solid/dashed: measured; "
    "diamonds: 2/2/2 vCPUs",
    fontsize=11
)

save(fig, "13_model_vs_measured")

# 14: Strips versus blocks runtime ratio.

fig, axes = plt.subplots(
    1, 2, figsize=(12, 5)
)

for ax, placement in zip(axes, ("node", "slot")):
    for n in (512, 2048, 8192):
        pairs = {}

        for r in pred:
            if (
                r["set"] == "strong"
                and int(r["N"]) == n
                and r["placement"] == placement
            ):
                pairs.setdefault(
                    int(r["P"]), {}
                )[r["decomp"]] = r

        for config in ("4/4/4", "2/2/2"):
            ps = sorted(
                p for p, pair in pairs.items()
                if len(pair) == 2
                and pair["strips"]["vcpu_config"]
                    == config
            )

            if not ps:
                continue

            actual = [
                float(pairs[p]["strips"]
                      ["measured_total_s"]) /
                float(pairs[p]["blocks"]
                      ["measured_total_s"])
                for p in ps
            ]

            theoretical = [
                float(pairs[p]["strips"]
                      ["pred_total_s"]) /
                float(pairs[p]["blocks"]
                      ["pred_total_s"])
                for p in ps
            ]

            line, = ax.plot(
                ps, actual,
                marker="D" if config == "2/2/2"
                else "o",
                label=f"N={n}, {config}"
            )

            ax.plot(
                ps, theoretical,
                linestyle=":",
                marker="x",
                color=line.get_color()
            )

    ax.axhline(1, color="gray", linestyle="--")
    ax.set_yscale("log")
    ax.set_xticks([1, 2, 4, 6])
    ax.set_xlabel("MPI ranks")
    ax.set_ylabel("Strips runtime / blocks runtime")
    ax.set_title(placement.capitalize())
    ax.legend(fontsize=8)

fig.suptitle(
    "Decomposition comparison\n"
    "Above 1: blocks faster; dotted: theoretical"
)

save(fig, "14_strips_vs_blocks")

# 15: Hypothetical reduction in remote startup latency.

fig, axes = plt.subplots(
    1, 3, figsize=(15, 5)
)

for ax, n in zip(axes, (512, 2048, 8192)):
    for d in ("strips", "blocks"):
        rows = sorted(
            [r for r in low
             if int(r["N"]) == n
             and r["decomp"] == d
             and r["placement"] == "node"],
            key=lambda r: int(r["P"])
        )

        x = [int(r["P"]) for r in rows]

        ax.plot(
            x,
            [float(r["current_model_s"])
             for r in rows],
            color=colors[d],
            marker="o",
            label=f"{d}: measured network"
        )

        ax.plot(
            x,
            [float(r["low_latency_model_s"])
             for r in rows],
            color=colors[d],
            linestyle="--",
            marker="s",
            label=f"{d}: 1 us startup"
        )

    ax.set_yscale("log")
    ax.set_xticks([1, 2, 4, 6, 8, 12])
    ax.set_xlabel("MPI ranks")
    ax.set_ylabel("Predicted runtime (s)")
    ax.set_title(f"N = {n}")

axes[0].legend(fontsize=8)

fig.suptitle(
    "Hypothetical low-latency network\n"
    "Four slots per VM; bandwidth unchanged; "
    "all curves theoretical"
)

save(fig, "15_low_latency_prediction")

# 16: Weak scaling model comparison.

fig, ax = plt.subplots(figsize=(8, 5))

for d in ("strips", "blocks"):
    rows = sorted(
        [r for r in pred
         if r["set"] == "weak"
         and r["decomp"] == d],
        key=lambda r: int(r["P"])
    )

    x = [int(r["P"]) for r in rows]

    ax.plot(
        x,
        [float(r["measured_total_s"])
         for r in rows],
        marker="o",
        color=colors[d],
        label=f"{d}: measured"
    )

    ax.plot(
        x,
        [float(r["pred_total_s"])
         for r in rows],
        marker="s",
        linestyle=":",
        color=colors[d],
        label=f"{d}: predicted"
    )

ax.set_yscale("log")
ax.set_xticks([1, 2, 4, 6])
ax.set_xlabel("MPI ranks")
ax.set_ylabel("Runtime (s)")
ax.set_title("Weak scaling: predicted versus measured")
ax.legend()

save(fig, "16_weak_model_comparison")

print("\n=== MODEL PLOTS COMPLETE ===")
print("PNG files:", len(list(PLOTS.glob("*.png"))))
print("PDF files:", len(list(PLOTS.glob("*.pdf"))))
