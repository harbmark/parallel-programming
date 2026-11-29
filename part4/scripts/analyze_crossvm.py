#!/usr/bin/env python3
"""Analyze Part 4 distributed strong and weak scaling."""

import csv
import statistics as st
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "results"
FACTOR = 10.0
STEPS = 50

SOURCES = {
    "crossvm_strong_steps50_safe.csv": "4/4/4",
    "crossvm_strong_steps50_safe_all2cpu.csv": "2/2/2",
    "crossvm_weak_steps50_safe_all2cpu.csv": "2/2/2",
}

cells = defaultdict(list)

for filename, config in SOURCES.items():
    with (ROOT / filename).open() as f:
        reader = csv.DictReader(
            line for line in f
            if line.strip() and not line.startswith("#")
        )

        for row in reader:
            row["N"] = int(row["N"])
            row["P"] = int(row["P"])
            row["repeat"] = int(row["repeat"])

            for field in (
                "t_total_s", "t_comp_s", "t_comm_s"
            ):
                row[field] = float(row[field])

            row["vcpu_config"] = config
            row["source"] = filename

            key = (
                row["set"],
                row["placement"],
                row["decomp"],
                row["N"],
                row["P"],
                config,
            )

            cells[key].append(row)

summary = []
flagged = []

for key, runs in sorted(cells.items()):
    good = []

    assert sorted(r["repeat"] for r in runs) == [1, 2, 3]

    for i, row in enumerate(runs):
        others = [
            r["t_total_s"]
            for j, r in enumerate(runs)
            if i != j
        ]

        ratio = row["t_total_s"] / st.median(others)

        if ratio > FACTOR:
            flagged.append({
                **row,
                "stall_ratio": ratio,
                "reason": "runtime_above_10x_other_median",
            })
        else:
            good.append(row)

    assert good, f"No valid runs: {key}"

    raw = [r["t_total_s"] for r in runs]
    valid = [r["t_total_s"] for r in good]

    median = st.median(valid)

    summary.append({
        "set": key[0],
        "placement": key[1],
        "decomp": key[2],
        "N": key[3],
        "P": key[4],
        "vcpu_config": key[5],
        "steps": STEPS,
        "n_runs": len(runs),
        "n_valid": len(good),
        "n_flagged": len(runs) - len(good),
        "raw_median_s": st.median(raw),
        "raw_min_s": min(raw),
        "raw_max_s": max(raw),
        "median_s": median,
        "min_s": min(valid),
        "max_s": max(valid),
        "spread_s": max(valid) - min(valid),
        "seconds_per_step": median / STEPS,
        "comp_s": st.median(
            r["t_comp_s"] for r in good
        ),
        "comm_s": st.median(
            r["t_comm_s"] for r in good
        ),
        "comm_share": st.median(
            r["t_comm_s"] / r["t_total_s"]
            for r in good
        ),
        "direct_checks": sum(
            r["path_mark"] == "direct"
            and r["path_maroun"] == "direct"
            for r in runs
        ),
    })

# Strong scaling uses the corresponding P=1,
# 50-step MPI baseline for each N and decomposition.
strong_t1 = {
    (s["decomp"], s["N"], s["vcpu_config"]): s
    for s in summary
    if s["set"] == "strong" and s["P"] == 1
}

# Weak scaling uses the P=1 weak-scaling baseline.
weak_t1 = {
    (s["decomp"], s["vcpu_config"]): s
    for s in summary
    if s["set"] == "weak" and s["P"] == 1
}

for s in summary:
    s["speedup"] = ""
    s["parallel_efficiency"] = ""
    s["weak_efficiency"] = ""

    if s["set"] == "strong":
        baseline = strong_t1.get((
            s["decomp"], s["N"], s["vcpu_config"]
        ))

        # No matched 2/2/2 strong baseline exists.
        # Use the original baseline, explicitly labeled.
        if baseline is None:
            baseline = strong_t1[(
                s["decomp"], s["N"], "4/4/4"
            )]

        s["speedup"] = (
            baseline["median_s"] / s["median_s"]
        )
        s["parallel_efficiency"] = (
            s["speedup"] / s["P"]
        )

    else:
        baseline = weak_t1[(
            s["decomp"], s["vcpu_config"]
        )]

        s["weak_efficiency"] = (
            baseline["median_s"] / s["median_s"]
        )

    s["baseline_s"] = baseline["median_s"]
    s["baseline_vcpu_config"] = baseline["vcpu_config"]
    s["baseline_matched"] = (
        s["vcpu_config"] == baseline["vcpu_config"]
    )

def write_csv(filename, rows):
    if not rows:
        return

    with (ROOT / filename).open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(rows[0])
        )
        writer.writeheader()
        writer.writerows(rows)

write_csv("crossvm_summary.csv", summary)
write_csv("crossvm_flagged_runs.csv", flagged)

print("=== CROSS-VM ANALYSIS ===")
print("Measurements:", sum(len(r) for r in cells.values()))
print("Experimental cells:", len(summary))
print("Flagged measurements:", len(flagged))
print("Retained measurements:",
      sum(s["n_valid"] for s in summary))
print("Unmatched baseline cells:",
      sum(not s["baseline_matched"] for s in summary))

print("\n=== FLAGGED MEASUREMENTS ===")

for r in flagged:
    print(
        r["set"], r["placement"], r["decomp"],
        f'N={r["N"]}', f'P={r["P"]}',
        f'rep={r["repeat"]}',
        f'time={r["t_total_s"]:.3f}s',
        f'ratio={r["stall_ratio"]:.2f}x'
    )

print("\n=== WEAK SCALING SUMMARY ===")

for s in summary:
    if s["set"] == "weak":
        print(
            s["decomp"],
            f'N={s["N"]}',
            f'P={s["P"]}',
            f'median={s["median_s"]:.6f}s',
            f'efficiency={100*s["weak_efficiency"]:.3f}%',
            f'comm={100*s["comm_share"]:.2f}%'
        )

print("\nCreated:")
print(ROOT / "crossvm_summary.csv")
print(ROOT / "crossvm_flagged_runs.csv")
