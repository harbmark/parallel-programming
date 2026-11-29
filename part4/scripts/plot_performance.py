#!/usr/bin/env python3
"""Generate Part 4 performance figures."""

import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

PART4 = Path(__file__).resolve().parents[1]
RESULTS = PART4 / "results"
PLOTS = PART4 / "plots"
PLOTS.mkdir(exist_ok=True)

plt.rcParams.update({
    "font.size": 11,
    "axes.titlesize": 12,
    "axes.labelsize": 11,
    "legend.fontsize": 9,
    "figure.dpi": 150,
    "savefig.dpi": 300,
    "axes.grid": True,
    "grid.alpha": 0.25,
})

COLORS = {
    "strips": "#D97706",
    "blocks": "#2563EB",
}

HOST_COLORS = {
    "matheos": "#2563EB",
    "mark": "#D97706",
    "maroun": "#059669",
}

SIZES = [512, 2048, 8192]

def load(filename):
    with (RESULTS / filename).open() as f:
        return list(csv.DictReader(
            line for line in f
            if line.strip() and not line.startswith("#")
        ))

def num(row, key):
    return float(row[key])

def save(fig, name):
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(
            PLOTS / f"{name}.{ext}",
            bbox_inches="tight"
        )
    plt.close(fig)
    print("Created:", name)

def errorbars(rows):
    y = np.array([num(r, "median_s") for r in rows])
    lo = np.array([num(r, "min_s") for r in rows])
    hi = np.array([num(r, "max_s") for r in rows])
    return y, [y-lo, hi-y]

baseline = load("baseline_summary.csv")
single = load("scaling_summary.csv")
cross = load("crossvm_summary.csv")
flagged = load("crossvm_flagged_runs.csv")

strong = [r for r in cross if r["set"] == "strong"]
weak = [r for r in cross if r["set"] == "weak"]

# 01 and 02: Serial baseline

for field, ylabel, name in [
    ("s_per_step", "Seconds per step",
     "01_serial_runtime"),
    ("ns_per_node_step", "Nanoseconds per node per step",
     "02_serial_compute_cost"),
]:
    fig, ax = plt.subplots(figsize=(8, 5))

    for host in ("matheos", "mark", "maroun"):
        rows = sorted(
            [r for r in baseline
             if r["host"].lower() == host],
            key=lambda r: int(r["N"])
        )

        ax.plot(
            [int(r["N"]) for r in rows],
            [num(r, field) for r in rows],
            marker="o",
            label=host.capitalize(),
            color=HOST_COLORS[host]
        )

    ax.set_xscale("log", base=2)
    ax.set_xticks([512, 1024, 2048, 4096, 8192])
    ax.set_xticklabels([512, 1024, 2048, 4096, 8192])

    if field == "s_per_step":
        ax.set_yscale("log")

    ax.set_xlabel("Grid size N")
    ax.set_ylabel(ylabel)
    ax.set_title("Serial baseline — 500 steps")
    ax.legend()
    save(fig, name)

# 03 and 04: Single-VM scaling

for field, ylabel, name in [
    ("speedup", "Speedup", "03_single_vm_speedup"),
    ("efficiency", "Efficiency (%)",
     "04_single_vm_efficiency"),
]:
    fig, axes = plt.subplots(
        3, 3, figsize=(14, 11), sharex=True
    )

    for i, host in enumerate(
        ("matheos", "mark", "maroun")
    ):
        for j, n in enumerate(SIZES):
            ax = axes[i, j]

            for d in ("strips", "blocks"):
                rows = sorted(
                    [r for r in single
                     if r["host"].lower() == host
                     and r["decomp"] == d
                     and int(r["N"]) == n],
                    key=lambda r: int(r["P"])
                )

                x = [int(r["P"]) for r in rows]
                y = [num(r, field) for r in rows]

                if field == "efficiency":
                    y = [100*v for v in y]

                ax.plot(
                    x, y, marker="o",
                    color=COLORS[d],
                    label=d.capitalize()
                )

            if field == "speedup":
                ax.plot(
                    [1, 2, 4], [1, 2, 4],
                    "--", color="gray", label="Ideal"
                )
            else:
                ax.axhline(
                    100, linestyle="--",
                    color="gray", label="Ideal"
                )

            ax.set_title(f"{host.capitalize()} | N={n}")
            ax.set_xticks([1, 2, 4])
            ax.set_xlabel("MPI ranks")
            ax.set_ylabel(ylabel)

    axes[0, 0].legend()
    fig.suptitle("Single-VM scaling — 500 steps")
    save(fig, name)

# 05 to 08: Strong scaling
# Separate hardware configurations visually.
# Open diamonds identify 2/2/2 vCPU measurements.

for field, ylabel, name in [
    ("median_s", "Runtime (s)",
     "05_strong_runtime"),
    ("speedup", "Speedup",
     "06_strong_speedup"),
    ("parallel_efficiency", "Efficiency (%)",
     "07_strong_efficiency"),
    ("comm_share", "Communication fraction (%)",
     "08_strong_communication"),
]:
    fig, axes = plt.subplots(
        1, 3, figsize=(16, 5)
    )

    for ax, n in zip(axes, SIZES):

        for d in ("strips", "blocks"):
            for placement in ("node", "slot"):

                rows = sorted(
                    [r for r in strong
                     if int(r["N"]) == n
                     and r["decomp"] == d
                     and r["placement"] == placement],
                    key=lambda r: int(r["P"])
                )

                # P=1 has identical placement semantics.
                if placement == "slot":
                    rows = [
                        r for r in strong
                        if int(r["N"]) == n
                        and r["decomp"] == d
                        and int(r["P"]) == 1
                    ] + rows

                normal = [
                    r for r in rows
                    if r["vcpu_config"] == "4/4/4"
                ]

                changed = [
                    r for r in rows
                    if r["vcpu_config"] == "2/2/2"
                ]

                scale = 100 if field in (
                    "parallel_efficiency", "comm_share"
                ) else 1

                style = "-" if placement == "node" else "--"
                marker = "o" if placement == "node" else "s"

                label = f"{d.capitalize()} / {placement}"

                if normal:
                    x = [int(r["P"]) for r in normal]
                    y = [
                        scale*num(r, field)
                        for r in normal
                    ]

                    if field == "median_s":
                        _, err = errorbars(normal)
                        ax.errorbar(
                            x, y, yerr=err,
                            marker=marker,
                            linestyle=style,
                            color=COLORS[d],
                            capsize=3,
                            label=label
                        )
                    else:
                        ax.plot(
                            x, y,
                            marker=marker,
                            linestyle=style,
                            color=COLORS[d],
                            label=label
                        )

                for r in changed:
                    x = int(r["P"])
                    y = scale*num(r, field)

                    # Offset overlapping node/slot markers.
                    x += -0.07 if placement == "node" else 0.07

                    ax.scatter(
                        x, y, marker="D", s=65,
                        facecolors="none",
                        edgecolors=COLORS[d],
                        linewidths=1.8,
                        zorder=5
                    )

                    if field == "median_s":
                        ax.errorbar(
                            x, y,
                            yerr=[
                                [y-num(r, "min_s")],
                                [num(r, "max_s")-y]
                            ],
                            fmt="none",
                            color=COLORS[d],
                            capsize=3
                        )

        if field == "speedup":
            ax.plot(
                [1, 2, 4, 6], [1, 2, 4, 6],
                ":", color="gray", label="Ideal"
            )

        if field == "parallel_efficiency":
            ax.axhline(
                100, linestyle=":",
                color="gray", label="Ideal"
            )

        if field != "comm_share":
            ax.set_yscale("log")
        else:
            ax.set_ylim(0, 105)

        ax.set_title(f"N = {n}")
        ax.set_xlabel("MPI ranks")
        ax.set_ylabel(ylabel)
        ax.set_xticks([1, 2, 4, 6])

    axes[0].legend(loc="best")

    note = (
        "Open diamonds: 2/2/2 vCPUs; "
        "other points: 4/4/4 vCPUs."
    )

    if field in ("speedup", "parallel_efficiency"):
        note += " Diamond values use unmatched baselines."

    fig.suptitle(
        "Strong scaling — 50 steps\n" + note,
        fontsize=11
    )

    save(fig, name)

# 09 to 11: Weak scaling

for field, ylabel, name in [
    ("median_s", "Runtime (s)",
     "09_weak_runtime"),
    ("weak_efficiency", "Weak efficiency (%)",
     "10_weak_efficiency"),
    ("comm_share", "Communication fraction (%)",
     "11_weak_communication"),
]:
    fig, ax = plt.subplots(figsize=(8, 5))

    for d in ("strips", "blocks"):
        rows = sorted(
            [r for r in weak if r["decomp"] == d],
            key=lambda r: int(r["P"])
        )

        x = [int(r["P"]) for r in rows]

        if field == "median_s":
            y, err = errorbars(rows)

            ax.errorbar(
                x, y, yerr=err,
                color=COLORS[d],
                marker="o",
                capsize=4,
                label=d.capitalize()
            )

            ax.axhline(
                y[0], linestyle=":",
                color=COLORS[d], alpha=0.6
            )
        else:
            ax.plot(
                x,
                [100*num(r, field) for r in rows],
                color=COLORS[d],
                marker="o",
                label=d.capitalize()
            )

    if field == "weak_efficiency":
        ax.axhline(
            100, color="gray",
            linestyle="--", label="Ideal"
        )

    if field != "comm_share":
        ax.set_yscale("log")
    else:
        ax.set_ylim(0, 105)

    ax.set_xticks([1, 2, 4, 6])
    ax.set_xlabel("MPI ranks")
    ax.set_ylabel(ylabel)
    ax.set_title(
        "Weak scaling — 50 steps, 2/2/2 vCPUs"
    )
    ax.legend()

    save(fig, name)

# 12: Flagged runs compared with other repetitions

fig, ax = plt.subplots(figsize=(10, 5))

labels = [
    f'{r["set"]}\n{r["placement"]}\n'
    f'N={r["N"]}, P={r["P"]}'
    for r in flagged
]

times = [
    num(r, "t_total_s") for r in flagged
]

reference = [
    num(r, "t_total_s") / num(r, "stall_ratio")
    for r in flagged
]

x = np.arange(len(flagged))
width = 0.36

ax.bar(
    x-width/2, reference, width,
    label="Median of other repetitions",
    color="#2563EB"
)

ax.bar(
    x+width/2, times, width,
    label="Flagged repetition",
    color="#DC2626"
)

ax.set_xticks(x)
ax.set_xticklabels(labels)
ax.set_ylabel("Runtime (s)")
ax.set_yscale("log")
ax.set_title("Abnormal runtimes — 10x exclusion rule")
ax.legend()

save(fig, "12_flagged_runs")

print("\n=== PLOT GENERATION COMPLETE ===")
print("PNG files:", len(list(PLOTS.glob("*.png"))))
print("PDF files:", len(list(PLOTS.glob("*.pdf"))))
