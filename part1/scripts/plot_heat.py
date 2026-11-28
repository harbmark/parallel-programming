
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

project = Path.home() / "heat-mpi"
results = project / "part1" / "results"

fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))

for ax, case, title in zip(
    axes,
    ["1", "2"],
    ["Case 1: Four Hot Edges", "Case 2: Hot Top and Bottom"]
):
    u = np.fromfile(
        results / f"heat_case{case}.bin",
        dtype="<f8"
    ).reshape(65, 65)

    im = ax.imshow(
        u,
        origin="lower",
        extent=[0, 1, 0, 1],
        cmap="inferno",
        vmin=0,
        vmax=1
    )

    ax.set_title(title)
    ax.set_xlabel("x")
    ax.set_ylabel("y")
    fig.colorbar(im, ax=ax, label="Temperature")

plt.tight_layout()

output = results / "heat_cases.png"
plt.savefig(output, dpi=200)

print(f"Heatmap saved to: {output}")
