
# Parallel 2D Heat Diffusion with MPI over Tailscale

## Project Overview

This project solves the two-dimensional heat equation using C++17 and MPI across Ubuntu virtual machines connected through Tailscale.

The implementation includes:
- Part 0: Cluster setup and MPI ping-pong network benchmarks
- Part 1: Serial heat solver and numerical verification
- Part 2: MPI 1D strip decomposition (planned)
- Part 3: MPI 2D block decomposition (planned)
- Part 4: Parallel performance analysis (planned)

## Requirements

- Ubuntu Linux
- C++17 compiler (g++)
- GNU Make
- Open MPI
- Python 3 with NumPy and Matplotlib for analysis

## Build

From the project directory:

```bash
make
```

To rebuild:

```bash
make clean
make
```

## Serial Heat Solver

The solver uses an explicit five-point finite-difference method for:

u_t = u_xx + u_yy

on the unit square.

The spatial grid has (N+1) x (N+1) points, with h = 1/N.

The stability condition is:

0 < r <= 0.25

where r = dt / h^2.

### Run Examples

Case 1 (all boundaries hot):

```bash
./heat --case 1 --N 64 --r 0.2 --steps 500 --decomp serial --out part1/results/heat_case1.bin
```

Case 2 (top/bottom hot, left/right cold except corners):

```bash
./heat --case 2 --N 64 --r 0.2 --steps 500 --decomp serial --out part1/results/heat_case2.bin
```

Case V (exact-solution verification):

```bash
./heat --case V --N 64 --r 0.2 --T 0.1 --decomp serial
```

Case V uses the exact solution:

u(x,y,t) = sin(pi*x) sin(pi*y) exp(-2*pi^2*t)

The program reports maximum and discrete L2 errors.

## Output Format

When --out is provided, the solver writes raw little-endian double-precision values.

- Dimensions: (N+1) x (N+1)
- Storage: row-major
- No header

Standard output contains a single line of key=value measurements.

## Numerical Experiments

Convergence results:

- part1/results/convergence.csv
- part1/results/convergence.png

Stability experiment:

- part1/results/stability_experiment.png

Heatmap visualization:

- part1/results/heat_cases.png

## Network Benchmarks

Raw MPI ping-pong measurements are stored in part0/results/pingpong_*.csv.

Network analysis files:

- part0/results/network_fit.txt
- part0/results/network_summary.csv

The network model is provisional and will be revisited before Part 4.

## Project Status

Part 0: Measurements collected; regression refinement pending.

Part 1: Serial solver implemented and numerical tests completed.

Parts 2–4: Not yet implemented.

