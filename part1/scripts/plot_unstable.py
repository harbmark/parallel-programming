import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
N = 64
Ks = [50, 150, 300, 500]
fig, axes = plt.subplots(1, len(Ks), figsize=(16, 4))
for ax, K in zip(axes, Ks):
    u = np.fromfile(f"part1/results/unstable_{K}.bin", dtype="<f8").reshape(N + 1, N + 1)
    im = ax.imshow(u, origin="lower", cmap="coolwarm")
    ax.set_title(f"step {K}\nmax|u| = {np.abs(u).max():.2e}")
    fig.colorbar(im, ax=ax, fraction=0.046)
    print(K, np.abs(u).max())
plt.tight_layout()
plt.savefig("part1/results/unstable_snapshots.png", dpi=200)
