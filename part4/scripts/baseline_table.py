#!/usr/bin/env python3
"""Part 4 baseline: median serial time, time per step and per grid node ((N+1)^2 nodes)."""
import csv, statistics as st
from collections import defaultdict
STEPS = 500
rows = []
for host in ["mark", "matheos", "Maroun"]:
    runs = defaultdict(list)
    for line in open(f"part4/results/baseline_{host}.csv"):
        if line.startswith("#") or line.startswith("host,"): continue
        h, n, steps, rep, tt, tc = line.strip().split(",")
        runs[int(n)].append(float(tt))
    for n in sorted(runs):
        t = st.median(runs[n])
        rows.append([host, n, STEPS, len(runs[n]), t, min(runs[n]), max(runs[n]), t / STEPS, t / STEPS / (n + 1) ** 2 * 1e9])
with open("part4/results/baseline_summary.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["host","N","steps","repeats","median_s","min_s","max_s","s_per_step","ns_per_node_step"])
    for r in rows: w.writerow([f"{x:.6g}" if isinstance(x, float) else x for x in r])
print(f"{len(rows)} rows written")
