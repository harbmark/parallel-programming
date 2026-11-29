#!/usr/bin/env python3
"""Analyse the ping-pong measurements (numpy + matplotlib only, no pandas).

Reads  <results>/pingpong_<configuration>.csv  for the six configurations and writes
  stats_<configuration>.csv     min / median / max latency per message size and the fitted line
  network_summary.csv           ts, tw and bandwidth per configuration
  halo_model_accuracy.csv       error of the fitted line at the three halo message sizes
  fit_<configuration>.png       measured medians (with min-max bars) and the fitted line
  all_communication_plots.png   all six configurations in one figure

Model (one-way time, PDF Section 4.7):  t(m) = ts + m * tw
  ts = median of the per-size median latencies for messages <= 1 KiB
  tw = least squares through the origin of (median - ts) against bytes, sizes >= 1 MiB
  bandwidth = 1 / tw   (1 byte per microsecond = 1 MB/s)

Usage:  python3 analyze_pingpong.py [--results DIR] [--out DIR] [--extra NAME ...]
"""
import argparse
import csv
import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))

CONFIGS = ["local_matheos", "local_mark", "local_maroun",
           "matheos_mark", "matheos_maroun", "mark_maroun"]

# Routing label per configuration. Edit here if the evidence in network_conditions*.log changes.
ROUTING = {
    "local_matheos": "local", "local_mark": "local", "local_maroun": "local",
    "matheos_mark": "direct_with_derp_fallback",
    "matheos_maroun": "direct_observed",
    "mark_maroun": "direct_with_derp_fallback",
}

HALO_SIZES = (4104, 16392, 65544)          # 8 * (N + 1) for N = 512, 2048, 8192
EXPECTED_SIZES = ({2 ** i for i in range(3, 25)}
                  | set(range(4096, 131073, 4096))
                  | set(HALO_SIZES))
COLUMNS = ["bytes", "repeat", "iterations", "roundtrip_us", "latency_us", "bandwidth_MBps"]
KIB, MIB = 1024, 1024 ** 2


def read_pingpong(path):
    """Read one CSV (lines starting with # are comments) and check it is complete."""
    with open(path) as f:
        lines = [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    assert lines[0].split(",") == COLUMNS, f"{path}: unexpected header {lines[0]}"
    data = np.array([[float(v) for v in ln.split(",")] for ln in lines[1:]])
    d = {name: data[:, i] for i, name in enumerate(COLUMNS)}
    sizes = d["bytes"].astype(np.int64)
    assert len(sizes) == 255, f"{path}: {len(sizes)} rows, expected 255"
    assert set(sizes.tolist()) == EXPECTED_SIZES, f"{path}: message sizes differ from the expected 51"
    assert np.all(np.isfinite(d["latency_us"])) and np.all(d["latency_us"] > 0), f"{path}: bad latency"
    assert set(d["repeat"].astype(int).tolist()) == {1, 2, 3, 4, 5}, f"{path}: repeats are not 1..5"
    assert np.allclose(d["roundtrip_us"], 2 * d["latency_us"], rtol=0, atol=1e-5), f"{path}: roundtrip != 2*latency"
    assert np.all(d["iterations"][sizes >= 8 * MIB] == 1), f"{path}: iterations != 1 for sizes >= 8 MiB"

    for size in EXPECTED_SIZES:
        repeats = sorted(d["repeat"][sizes == size].tolist())
        assert repeats == [1, 2, 3, 4, 5], (
            f"{path}: incorrect repeats for {size} bytes"
        )
    d["bytes"] = sizes
    return d


def per_size_stats(d):
    sizes = np.unique(d["bytes"])
    lo, med, hi = [], [], []
    for s in sizes:
        v = d["latency_us"][d["bytes"] == s]
        lo.append(v.min()); med.append(np.median(v)); hi.append(v.max())
    return sizes, np.array(lo), np.array(med), np.array(hi)


def fit(sizes, med):
    ts = float(np.median(med[sizes <= KIB]))
    big = sizes >= MIB
    x = sizes[big].astype(float)
    y = med[big]
    tw = float(np.dot(x, y - ts) / np.dot(x, x))        # microseconds per byte
    return ts, tw


def write_csv(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow([repr(float(v)) if isinstance(v, (float, np.floating)) else v for v in r])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", default=os.path.join(HERE, "results"), help="folder with pingpong_*.csv")
    ap.add_argument("--out", default=None, help="folder for the outputs (default: same as --results)")
    ap.add_argument("--extra", action="append", default=[],
                    help="additional configuration (reads pingpong_<name>.csv), e.g. local_mark_shm")
    a = ap.parse_args()
    configs = CONFIGS + a.extra
    out = a.out or a.results
    os.makedirs(out, exist_ok=True)

    summary, halo, curves = [], [], {}
    for cfg in configs:
        d = read_pingpong(os.path.join(a.results, f"pingpong_{cfg}.csv"))
        sizes, lo, med, hi = per_size_stats(d)
        ts, tw = fit(sizes, med)
        fitted = ts + sizes * tw
        curves[cfg] = (sizes, lo, med, hi, fitted)

        write_csv(os.path.join(out, f"stats_{cfg}.csv"),
                  ["bytes", "min_us", "median_us", "max_us", "spread_us", "bandwidth_MBps", "fitted_us"],
                  [(int(s), l, m, h, h - l, s / m, f) for s, l, m, h, f in zip(sizes, lo, med, hi, fitted)])
        summary.append((cfg, ts, tw * 1000.0, tw * 8000.0, 1.0 / tw, ROUTING.get(cfg, "local")))

        for s in HALO_SIZES:
            i = int(np.where(sizes == s)[0][0])
            err = (fitted[i] - med[i]) / med[i] * 100.0
            halo.append((cfg, s, med[i], fitted[i], err, abs(err)))

        fig, ax = plt.subplots(figsize=(7, 4.5))
        ax.errorbar(sizes, med, yerr=[med - lo, hi - med], fmt="o", ms=3, capsize=2, label="median, min-max")
        ax.plot(sizes, fitted, "--", label=f"fit: ts={ts:.1f} us, 1/tw={1.0 / tw:.2f} MB/s")
        ax.set_xscale("log", base=2); ax.set_yscale("log")
        ax.set_xlabel("message size (bytes)"); ax.set_ylabel("one-way time (us)")
        ax.set_title(cfg); ax.grid(True, which="both", alpha=0.3); ax.legend()
        fig.tight_layout(); fig.savefig(os.path.join(out, f"fit_{cfg}.png"), dpi=150); plt.close(fig)

    write_csv(os.path.join(out, "network_summary.csv"),
              ["configuration", "ts_us", "tw_ns_per_byte", "tw_ns_per_double", "bandwidth_MBps", "routing"], summary)
    halo.sort(key=lambda r: (r[0], r[1]))
    write_csv(os.path.join(out, "halo_model_accuracy.csv"),
              ["configuration", "bytes", "median_us", "fitted_us", "error_pct", "absolute_error_pct"], halo)

    fig, ax = plt.subplots(figsize=(9, 6))
    for cfg in configs:
        sizes, lo, med, hi, fitted = curves[cfg]
        ax.plot(sizes, med, "o-", ms=3, lw=1, label=cfg)
    for s in HALO_SIZES:
        ax.axvline(s, color="gray", ls=":", lw=0.8)
    ax.set_xscale("log", base=2); ax.set_yscale("log")
    ax.set_xlabel("message size (bytes); dotted lines = halo sizes N=512, 2048, 8192")
    ax.set_ylabel("median one-way time (us)")
    ax.set_title("Ping-pong: all configurations"); ax.grid(True, which="both", alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(os.path.join(out, "all_communication_plots.png"), dpi=150); plt.close(fig)
    print(f"wrote {len(configs)} stats files, network_summary.csv, halo_model_accuracy.csv, {len(configs) + 1} figures to {out}")


if __name__ == "__main__":
    main()
