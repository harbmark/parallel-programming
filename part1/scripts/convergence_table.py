import subprocess, math, csv
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

Ns = [16, 32, 64, 128, 256]
rows = []
for N in Ns:
    out = subprocess.run(["./heat", "--case", "V", "--N", str(N), "--r", "0.2",
                          "--T", "0.05", "--decomp", "serial"],
                         capture_output=True, text=True, check=True).stdout
    d = dict(kv.split("=") for kv in out.split())
    rows.append((N, 1.0 / N, int(d["steps"]), float(d["err_inf"]), float(d["err_l2h"])))

print(f"{'N':>5} {'h':>10} {'steps':>7} {'err_inf':>14} {'err_l2h':>14} {'p_obs':>7}")
with open("part1/results/convergence_task72.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["N", "h", "steps", "err_inf", "err_l2h", "p_obs"])
    for k, (N, h, steps, einf, el2) in enumerate(rows):
        p = "" if k == 0 else f"{math.log2(rows[k-1][4] / el2):.3f}"
        print(f"{N:5d} {h:10.5f} {steps:7d} {einf:14.6e} {el2:14.6e} {p:>7}")
        w.writerow([N, h, steps, einf, el2, p])

hs = [r[1] for r in rows]; e2 = [r[4] for r in rows]
plt.loglog(hs, e2, "o-", label="||e||_2,h")
plt.loglog(hs, [e2[0] * (h / hs[0]) ** 2 for h in hs], "--", label="slope 2")
plt.xlabel("h"); plt.ylabel("error"); plt.legend(); plt.grid(True, which="both")
plt.savefig("part1/results/convergence_task72.png", dpi=200)
