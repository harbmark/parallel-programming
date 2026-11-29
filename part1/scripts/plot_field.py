#!/usr/bin/env python3
"""Heat map of a field file written with --out (any N, any program).

The file holds the full (N+1) x (N+1) grid of little-endian doubles, row j = 0
(y = 0) first, so N is found from the file size.

Usage:
    python3 part1/scripts/plot_field.py FIELD.bin [MORE.bin ...] [--save out.png]

Live demo, e.g. Case 1 on the three VMs:
    mpirun --hostfile docs/hosts_safe -np 6 --mca btl tcp,self \
        --mca btl_tcp_if_include tailscale0 \
        ./heat_mpi_2d --case 1 --N 256 --r 0.2 --steps 2000 --out /tmp/c1.bin
    python3 part1/scripts/plot_field.py /tmp/c1.bin --save /tmp/c1.png
"""
import sys, math, argparse
import numpy as np
import matplotlib
import matplotlib.pyplot as plt

ap = argparse.ArgumentParser()
ap.add_argument("files", nargs="+")
ap.add_argument("--save", help="write a PNG instead of opening a window")
a = ap.parse_args()
if a.save:
    matplotlib.use("Agg")

fig, axes = plt.subplots(1, len(a.files), figsize=(5.2 * len(a.files), 4.6), squeeze=False)
for ax, f in zip(axes[0], a.files):
    u = np.fromfile(f, dtype="<f8")
    side = math.isqrt(u.size)
    if side * side != u.size:
        sys.exit(f"{f}: {u.size} values is not a square grid")
    u = u.reshape(side, side)
    im = ax.imshow(u, origin="lower", extent=[0, 1, 0, 1], cmap="inferno", vmin=0, vmax=max(1.0, u.max()))
    ax.set_title(f"{f.split('/')[-1]}  (N = {side - 1})")
    ax.set_xlabel("x"); ax.set_ylabel("y")
    fig.colorbar(im, ax=ax, label="u")
fig.tight_layout()
if a.save:
    fig.savefig(a.save, dpi=150); print("wrote", a.save)
else:
    plt.show()
