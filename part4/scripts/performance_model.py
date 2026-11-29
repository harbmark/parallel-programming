#!/usr/bin/env python3
"""Part 4: placement-aware analytical performance model."""

import csv
import math
from pathlib import Path
from collections import defaultdict

PART4 = Path(__file__).resolve().parents[1]
RESULTS = PART4 / "results"

NETWORK = PART4 / "inputs" / "network_summary.csv"

HOSTS = ["matheos", "mark", "maroun"]
STEPS = 50

def load(path):
    with path.open() as f:
        return list(csv.DictReader(
            line for line in f
            if line.strip() and not line.startswith("#")
        ))

def write(name, rows):
    with (RESULTS / name).open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(rows[0])
        )
        writer.writeheader()
        writer.writerows(rows)

network = {
    r["configuration"]: (
        float(r["ts_us"]) * 1e-6,
        float(r["tw_ns_per_byte"]) * 1e-9
    )
    for r in load(NETWORK)
}

baseline = defaultdict(list)

for r in load(RESULTS / "baseline_summary.csv"):
    baseline[r["host"].lower()].append((
        int(r["N"]),
        float(r["ns_per_node_step"]) * 1e-9
    ))

for h in HOSTS:
    baseline[h].sort()

def compute_cost(host, n):
    """Interpolate measured serial cost by log grid size."""
    points = baseline[host]

    if n <= points[0][0]:
        return points[0][1]

    if n >= points[-1][0]:
        return points[-1][1]

    for (a, ca), (b, cb) in zip(points, points[1:]):
        if a <= n <= b:
            w = math.log(n/a) / math.log(b/a)
            return ca + w * (cb-ca)

    raise RuntimeError("Interpolation failed")

def pair_key(a, b):
    if a == b:
        return "local_" + a

    return "_".join(
        sorted((a, b), key=HOSTS.index)
    )

def message_time(a, b, size, low_latency=False):
    ts, tw = network[pair_key(a, b)]

    if low_latency and a != b:
        ts = 1e-6

    return ts + size * tw

def placement(p, mapping, slots):
    assert p <= 3 * slots

    if mapping == "node":
        return [HOSTS[i % 3] for i in range(p)]

    return [HOSTS[i // slots] for i in range(p)]

def dimensions(p, decomp):
    if decomp == "strips":
        return p, 1

    px = math.isqrt(p)

    while p % px:
        px -= 1

    return p // px, px

def split(total, parts, coord):
    base, extra = divmod(total, parts)
    return base + int(coord < extra)

def model(n, p, decomp, mapping, slots=2,
          low_latency=False):

    hosts = placement(p, mapping, slots)
    py, px = dimensions(p, decomp)

    rank_nodes = []
    rank_comp = []
    phases = [[], [], [], []]

    for rank in range(p):
        cy, cx = divmod(rank, px)

        ny = split(n-1, py, cy)
        nx = split(n-1, px, cx)

        nodes = nx * ny
        rank_nodes.append(nodes)

        cost = compute_cost(hosts[rank], n)
        rank_comp.append(nodes * cost)

        row_bytes = 8 * (
            n+1 if decomp == "strips" else nx
        )

        col_bytes = 8 * ny

        # Match the actual MPI_Sendrecv order.
        if cy > 0:
            phases[0].append(
                (rank, rank-px, row_bytes)
            )

        if cy < py-1:
            phases[1].append(
                (rank, rank+px, row_bytes)
            )

        if decomp == "blocks":
            if cx > 0:
                phases[2].append(
                    (rank, rank-1, col_bytes)
                )

            if cx < px-1:
                phases[3].append(
                    (rank, rank+1, col_bytes)
                )

    assert sum(rank_nodes) == (n-1)**2

    local_bytes = 0
    remote_bytes = 0
    local_messages = 0
    remote_messages = 0
    phase_times = []

    for phase in phases:
        costs = []

        for src, dst, size in phase:
            a, b = hosts[src], hosts[dst]

            costs.append(
                message_time(a, b, size, low_latency)
            )

            if a == b:
                local_bytes += size
                local_messages += 1
            else:
                remote_bytes += size
                remote_messages += 1

        # Idealized concurrent messages within a phase.
        phase_times.append(max(costs, default=0.0))

    total_bytes = local_bytes + remote_bytes

    if decomp == "strips":
        expected = 16*(p-1)*(n+1)
    else:
        expected = 16*(n-1)*(py+px-2)

    assert total_bytes == expected

    comp_step = max(rank_comp)
    comm_step = sum(phase_times)

    return {
        "Py": py,
        "Px": px,
        "rank_hosts": "|".join(hosts),
        "min_nodes_per_rank": min(rank_nodes),
        "max_nodes_per_rank": max(rank_nodes),
        "local_messages_per_step": local_messages,
        "remote_messages_per_step": remote_messages,
        "local_bytes_per_step": local_bytes,
        "remote_bytes_per_step": remote_bytes,
        "total_bytes_per_step": total_bytes,
        "pred_comp_s": STEPS * comp_step,
        "pred_comm_s": STEPS * comm_step,
        "pred_total_s": STEPS * (
            comp_step + comm_step
        ),
    }

# Compare predictions against measured cells.

predictions = []
accuracy = []

for r in load(RESULTS / "crossvm_summary.csv"):
    n = int(r["N"])
    p = int(r["P"])
    d = r["decomp"]
    mapping = r["placement"]

    result = model(n, p, d, mapping)

    measured = float(r["median_s"])
    measured_comm = float(r["comm_s"])

    identity = {
        "set": r["set"],
        "placement": mapping,
        "decomp": d,
        "N": n,
        "P": p,
        "vcpu_config": r["vcpu_config"],
        "steps": STEPS,
    }

    predictions.append({
        **identity,
        **result,
        "measured_total_s": measured,
        "measured_comm_s": measured_comm,
        "measured_comp_s": float(r["comp_s"]),
    })

    predicted = result["pred_total_s"]

    accuracy.append({
        **identity,
        "predicted_s": predicted,
        "measured_s": measured,
        "signed_error_pct":
            100*(predicted-measured)/measured,
        "absolute_error_pct":
            100*abs(predicted-measured)/measured,
        "measured_to_predicted_ratio":
            measured/predicted,
    })

write("model_predictions.csv", predictions)
write("model_accuracy.csv", accuracy)

# Geometry and hypothetical full-cluster predictions.
# Four slots per host for the original full-cluster plan.

geometry = []
scenarios = []

for n in (512, 2048, 8192):
    for p in (1, 2, 4, 6, 8, 12):
        for mapping in ("node", "slot"):
            if p == 1 and mapping == "slot":
                continue

            for d in ("strips", "blocks"):
                normal = model(
                    n, p, d, mapping, slots=4
                )

                improved = model(
                    n, p, d, mapping,
                    slots=4, low_latency=True
                )

                identity = {
                    "N": n,
                    "P": p,
                    "placement": mapping,
                    "decomp": d,
                    "slots_per_host": 4,
                }

                geometry.append({
                    **identity,
                    **normal,
                })

                scenarios.append({
                    **identity,
                    "current_model_s":
                        normal["pred_total_s"],
                    "low_latency_model_s":
                        improved["pred_total_s"],
                    "improvement_factor":
                        normal["pred_total_s"] /
                        improved["pred_total_s"],
                })

write("halo_geometry.csv", geometry)
write("low_latency_predictions.csv", scenarios)

print("=== MODEL VALIDATION ===")
print("Measured cells modeled:", len(predictions))
print("Accuracy rows:", len(accuracy))
print("Geometry scenarios:", len(geometry))
print("Low-latency scenarios:", len(scenarios))

for kind in ("strong", "weak"):
    errors = [
        r["absolute_error_pct"]
        for r in accuracy
        if r["set"] == kind
    ]

    print(
        f"{kind} MAPE: "
        f"{sum(errors)/len(errors):.2f}%"
    )

print("\n=== N=8192, P=6 measured configurations ===")

for r in predictions:
    if r["N"] == 8192 and r["P"] == 6:
        print(
            r["placement"], r["decomp"],
            f'predicted={r["pred_total_s"]:.4f}s',
            f'measured={r["measured_total_s"]:.4f}s',
            f'remote_bytes/step={r["remote_bytes_per_step"]}'
        )

print("\n=== CREATED FILES ===")

for name in (
    "model_predictions.csv",
    "model_accuracy.csv",
    "halo_geometry.csv",
    "low_latency_predictions.csv",
):
    print(RESULTS / name)
