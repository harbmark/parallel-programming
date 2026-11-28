
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

N = 64
steps = 500
results = Path.home() / "heat-mpi" / "part1" / "results"

def simulate(r):
    u = np.zeros((N + 1, N + 1))
    u[0, :] = u[-1, :] = 1.0
    u[:, 0] = u[:, -1] = 1.0

    for _ in range(steps):
        new = u.copy()
        new[1:-1, 1:-1] = u[1:-1, 1:-1] + r * (
            u[:-2, 1:-1] + u[2:, 1:-1]
            + u[1:-1, :-2] + u[1:-1, 2:]
            - 4 * u[1:-1, 1:-1]
        )
        u = new

    return u

fig, axes = plt.subplots(1, 2, figsize=(11, 4))

for ax, r in zip(axes, [0.2, 0.3]):
    u = simulate(r)
    im = ax.imshow(u, origin="lower", cmap="coolwarm")
    ax.set_title(f"r = {r}\nmax |u| = {np.max(np.abs(u)):.2e}")
    fig.colorbar(im, ax=ax)

plt.tight_layout()
output = results / "stability_experiment.png"
plt.savefig(output, dpi=200)

print("Stable maximum:", np.max(np.abs(simulate(0.2))))
print("Unstable maximum:", np.max(np.abs(simulate(0.3))))
print("Saved:", output)
