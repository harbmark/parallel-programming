#!/usr/bin/env python3
"""Part 4 single-VM scaling: medians, stall flags, speed-up, efficiency, comm share."""
import csv, glob, statistics as st
from collections import defaultdict
FACTOR = 10.0  # a run is a stall if t_total > FACTOR x median of the other runs in its cell

def load(path):
    rows = []
    for line in open(path):
        if line.startswith("#") or line.startswith("host,"): continue
        h, d, n, p, r, tt, tc, tm = line.strip().split(",")
        rows.append(dict(host=h, decomp=d, N=int(n), P=int(p), rep=int(r), tt=float(tt), tc=float(tc), tm=float(tm)))
    return rows

cells = defaultdict(list)
for f in sorted(f for f in glob.glob("part4/results/scaling_*.csv") if not f.endswith(("summary.csv", "flagged_runs.csv"))):
    for r in load(f):
        cells[(r["host"], r["decomp"], r["N"], r["P"])].append(r)

def good_runs(runs):
    ok, bad = [], []
    for r in runs:
        others = [x["tt"] for x in runs if x is not r]
        (bad if others and r["tt"] > FACTOR * st.median(others) else ok).append(r)
    return ok, bad

summary, flagged = [], []
for key in sorted(cells):
    ok, bad = good_runs(cells[key])
    if not ok: ok = cells[key]
    flagged += bad
    tt = [r["tt"] for r in ok]
    summary.append(dict(host=key[0], decomp=key[1], N=key[2], P=key[3],
        n_runs=len(cells[key]), n_flagged=len(bad),
        median_s=st.median(tt), min_s=min(tt), max_s=max(tt),
        comm_s=st.median([r["tm"] for r in ok])))
t1 = {(s["host"], s["decomp"], s["N"]): s["median_s"] for s in summary if s["P"] == 1}
for s in summary:
    t = t1[(s["host"], s["decomp"], s["N"])]
    s["speedup"] = t / s["median_s"]
    s["efficiency"] = s["speedup"] / s["P"]
    s["comm_share"] = s["comm_s"] / s["median_s"]

def write(path, rows, cols):
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow(cols)
        for r in rows: w.writerow([f"{r[c]:.6g}" if isinstance(r[c], float) else r[c] for c in cols])
write("part4/results/scaling_summary.csv", summary, ["host","decomp","N","P","n_runs","n_flagged","median_s","min_s","max_s","comm_s","comm_share","speedup","efficiency"])
write("part4/results/scaling_flagged_runs.csv", flagged, ["host","decomp","N","P","rep","tt","tc","tm"])
print(f"{len(summary)} cells, {len(flagged)} flagged runs")
for r in flagged: print("flagged:", r["host"], r["decomp"], r["N"], r["P"], "rep", r["rep"], f'{r["tt"]:.3f}s')
