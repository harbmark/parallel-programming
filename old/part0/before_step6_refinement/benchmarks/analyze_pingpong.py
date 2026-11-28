import csv
from pathlib import Path
import numpy as np

base = Path.home() / "heat-mpi" / "part0" / "results"

files = {
    "Local": "pingpong_local.csv",
    "Matheos-Mark": "pingpong_matheos_mark.csv",
    "Matheos-Maroun": "pingpong_matheos_maroun.csv",
    "Mark-Maroun": "pingpong_mark_maroun.csv",
}

print(f"{'Pair':<18} {'ts (ms)':>12} {'tw (ns/byte)':>15} {'BW (MB/s)':>14}")

for pair, filename in files.items():
    with open(base / filename, newline="") as f:
        rows = list(csv.DictReader(f))

    selected = [
        row for row in rows
        if 65536 <= int(row["bytes"]) <= 8388608
    ]

    sizes = np.array([int(r["bytes"]) for r in selected], dtype=float)
    times = np.array([float(r["latency_us"]) * 1e-6 for r in selected])

    tw, ts = np.polyfit(sizes, times, 1)
    bw = 1 / tw / 1e6 if tw > 0 else float("nan")

    print(f"{pair:<18} {ts*1e3:12.3f} {tw*1e9:15.3f} {bw:14.3f}")
