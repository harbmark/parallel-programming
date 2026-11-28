
import csv
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

project = Path.home() / "heat-mpi"
csv_file = project / "results" / "convergence.csv"

with open(csv_file, newline="") as f:
    data = list(csv.DictReader(f))

N = np.array([int(row["N"]) for row in data])
err_inf = np.array([float(row["err_inf"]) for row in data])
err_l2 = np.array([float(row["err_l2h"]) for row in data])

h = 1.0 / N

order_inf = np.polyfit(np.log(h), np.log(err_inf), 1)[0]
order_l2 = np.polyfit(np.log(h), np.log(err_l2), 1)[0]

plt.figure(figsize=(8, 5))
plt.loglog(h, err_inf, "o-", label=f"Maximum error (order {order_inf:.3f})")
plt.loglog(h, err_l2, "s-", label=f"L2 error (order {order_l2:.3f})")
plt.loglog(h, err_inf[0] * (h / h[0])**2,
           "--", label="Reference: second order")

plt.xlabel("Grid spacing h = 1/N")
plt.ylabel("Numerical error")
plt.title("Serial Heat Solver — Convergence Study")
plt.grid(True, which="both", linestyle=":")
plt.legend()
plt.tight_layout()

output = project / "results" / "convergence.png"
plt.savefig(output, dpi=200)

print(f"Maximum error convergence order: {order_inf:.4f}")
print(f"L2 error convergence order: {order_l2:.4f}")
print(f"Plot saved to: {output}")
