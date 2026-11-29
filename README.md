# Parallel 2D Heat Diffusion with MPI over Tailscale

## Overview

This project solves the two-dimensional heat equation using C++17
and MPI on three Ubuntu virtual machines connected through Tailscale
(machines `matheos`, `heat-mark`, `heat-maroun`; 4 vCPUs each,
Open MPI 4.1.6).

Project components:
- Part 0: MPI cluster setup and network benchmarks
- Part 1: Serial heat solver and numerical verification
- Part 2: MPI 1D strip decomposition (done, tested on 1 VM and on 3 VMs)
- Part 3: MPI 2D block decomposition (done, tested on 1 VM and on 3 VMs)
- Part 4: Parallel performance analysis (done: cross-VM strong and weak scaling, performance model)

## Requirements

- Ubuntu Linux
- g++ with C++17 support
- GNU Make
- Open MPI (`mpic++`, `mpirun`)
- Python 3, NumPy, and Matplotlib (plots only)

## Build

From the project root:

```
make
```

This builds:
- `heat`: the program to run, for all three decompositions (`--decomp serial`, `strips` or `blocks`)
- `heat_mpi_1d`: MPI 1D strips solver
- `heat_mpi_2d`: MPI 2D blocks solver

`heat` computes the serial case itself. With `--decomp strips` it replaces
itself with `heat_mpi_1d`, and with `--decomp blocks` with `heat_mpi_2d`
(same arguments, looked up next to `heat`), so one command works for every
case:

```
./heat --case 2 --N 1024 --r 0.2 --steps 500 --decomp serial
mpirun -np 4 ./heat --case 2 --N 1024 --r 0.2 --steps 500 --decomp strips
mpirun -np 4 ./heat --case 2 --N 1024 --r 0.2 --steps 500 --decomp blocks
```

Under `mpirun` every rank does this before MPI starts, so the run is exactly
the same as starting `heat_mpi_1d` or `heat_mpi_2d` directly (checked bit for
bit by `part3/scripts/run_heat_decomp_check.sh`: 162 of 162, log in
`part3/results/heat_decomp_check.log`). The two MPI programs can still be
started directly, as in the examples below.

Optional debug build (prints the ghost rows, see "Debugging the halo exchange"):

```
make heat_mpi_1d_debug
```

Clean rebuild:

```
make clean
make
```

`make clean` removes all four programs, including the debug build.

All programs are compiled with `-O3 -ffp-contract=off`. The flag
`-ffp-contract=off` is required: it stops the compiler from fusing
multiply-add differently in different programs, which would break the
bit-for-bit comparison between serial and parallel output.

## Project Structure

- `src/`: C++ sources (`heat_serial.cpp`, `heat_mpi_1d.cpp`, `heat_mpi_1d_debug.cpp`, `heat_mpi_2d.cpp`)
- `docs/`: VM and cluster specifications, example hostfile (`docs/hosts`), `docs/vm_freeze_fix.md` (cause of the VM freezes, the Windows fix and how to undo it)
- `docs/report/`: report material (deadlock explanation, strip decomposition figure)
- `part0/benchmarks/`, `part0/results/`, `part0/run_pingpong.sh`, `part0/analyze_pingpong.py`: ping-pong benchmark, run script, raw measurements, analysis and fitted model
- `part1/scripts/`, `part1/results/`, `part1/patches/`: serial experiments, convergence, stability
- `part2/scripts/`: correctness scripts for the strips solver
- `part2/results/`: logs of the Part 2 tests
- `part3/scripts/`: correctness scripts for the blocks solver
- `part3/results/`: logs of the Part 3 tests
- `old/`: superseded files kept for history (not part of the final build)
- `llm_log/`, `AGENTS.md`, `CLAUDE.md`: AI usage logging

## Numerical Method

The equation is:

```
u_t = u_xx + u_yy
```

on the unit square. The grid has (N+1) x (N+1) points, with h = 1/N.
Both solvers use the explicit five-point finite-difference stencil.

The stability condition is:

```
0 < r <= 0.25        where r = dt / h^2
```

Both programs refuse to run with r > 0.25 and print the reason.
(The serial program has an extra flag, `--allow-unstable`, used only
for the Task 6.7 instability experiment.)

## Cases

Case 1: all four boundaries are hot (1); initial interior 0.

Case 2: top and bottom boundaries are hot (1); left and right
boundaries are cold (0), except the hot corners; initial interior 0.

Case V: initial condition sin(pi x) sin(pi y) with zero boundaries.
Exact solution:

```
u(x,y,t) = sin(pi x) sin(pi y) exp(-2 pi^2 t)
```

Case V reports the maximum and the discrete L2 error.

## Command-line options

| Option | Meaning | Default (MPI solvers) |
|---|---|---|
| `--case` | `1`, `2` or `V` | `1` |
| `--N` | number of intervals per direction (grid is (N+1) x (N+1)) | `64` |
| `--r` | alpha*dt/h^2, must satisfy 0 < r <= 0.25 | `0.2` |
| `--steps` | fixed number of time steps | `500` if neither `--steps` nor `--T` is given |
| `--T` | final time; the steps are `ceil(T/dt)` and dt is then set to `T/steps`, so r is never exceeded | not set |
| `--out` | file for the final field (optional) | no file written |
| `--decomp` | `serial`, `strips` or `blocks` (`1d` and `2d` are accepted as aliases). In `heat`, `strips` runs `heat_mpi_1d` and `blocks` runs `heat_mpi_2d` | `serial` in `heat`, `1d` in `heat_mpi_1d`, `blocks` in `heat_mpi_2d` |
| `--allow-unstable` | serial program only: allow r > 0.25 for the stability experiment | off |

`--steps` and `--T` cannot be used together. The strips solver needs
`1 <= P <= N-1` processes and refuses a larger P. The blocks solver
refuses a run whose process grid has more rows or columns of blocks than
there are interior rows or columns (N-1).

Field file written by `--out`: the full (N+1) x (N+1) grid, boundary
included, as raw little-endian float64 in row-major order (row j is the
line y = y_j, i varies fastest), no header. The MPI solver writes the
same file as the serial solver, from a single file, for any P.

Standard output is one summary line in `key=value` form, for example:

```
decomp=strips P=4 N=64 case=V steps=100 r=0.2 T=0.0048828125 t_total=... t_comp=... t_comm=... err_inf=... err_l2h=...
```

The blocks solver also prints the process grid (`Px=` and `Py=`) after `P=`.
`t_total`, `t_comp` and `t_comm` are the maximum over ranks.
`err_inf` and `err_l2h` appear for Case V only.

## Part 1: Serial Solver

Examples:

```
./heat --case V --N 64 --r 0.2 --T 0.05 --decomp serial
./heat --case 1 --N 64 --r 0.2 --steps 500 --decomp serial --out part1/results/heat_case1.bin
./heat --case 2 --N 64 --r 0.2 --steps 500 --decomp serial --out part1/results/heat_case2.bin
```

### Task 7.2: Convergence

Case V, T = 0.05, r = 0.2, N = 16, 32, 64, 128, 256:

```
python3 part1/scripts/convergence_table.py
```

Results: `part1/results/convergence_task72.csv` and `.png`.
The observed convergence order is approximately 2.

### Task 6.7: Stability experiment

The explicit scheme has the stability limit r = 0.25. For the experiment
only, `--allow-unstable` permits r > 0.25. Example with a timestep 5%
above the limit:

```
./heat --case 1 --N 64 --r 0.2625 --steps 150 --allow-unstable --decomp serial --out part1/results/unstable_150.bin
python3 part1/scripts/plot_unstable.py
```

Snapshots: `part1/results/unstable_*.bin`; plot:
`part1/results/unstable_snapshots.png`. The snapshots show rapidly
growing oscillations, as expected above the stability limit.

## Part 2: MPI 1D horizontal-strip solver

The MPI solver implements horizontal-strip decomposition with
`--decomp strips` (source: `src/heat_mpi_1d.cpp`).

### Domain decomposition

The N-1 interior rows are divided among P MPI processes. Each rank owns
a contiguous strip of interior rows, and the first (N-1) mod P ranks
receive one extra row. Rank 0 owns the bottom strip and rank P-1 the top
strip. Each rank allocates (nlocal+2) rows of N+1 doubles per grid
buffer: its own rows plus one ghost row below and one above. For rank 0
and rank P-1 the outer ghost row is the physical boundary row.

Example, N = 8, P = 3: the 7 interior rows are split 3 + 2 + 2, so rank 0
owns rows 1-3, rank 1 owns rows 4-5 and rank 2 owns rows 6-7. A figure is
in `docs/report/strip_decomposition.svg`.

### Halo exchange

At every time step, before computing, neighbouring ranks exchange their
boundary rows with two `MPI_Sendrecv` calls. Each row is one message of
N+1 contiguous doubles, sent straight from the array with no packing. The
neighbour of rank 0 below and of rank P-1 above is `MPI_PROC_NULL`, so
the same code runs on every rank. Exchange time and computation time are
measured separately and the maximum over ranks is reported (MPI_Reduce
with MPI_MAX). The explanation of why `MPI_Sendrecv` avoids the deadlock
that blocking `MPI_Send` followed by `MPI_Recv` can cause is in
`docs/report/deadlock.md`.

### Output

With `--out`, `MPI_Gatherv` collects the interior rows on rank 0 (counts
and displacements handle the uneven strips), rank 0 adds the two boundary
rows and writes the whole grid.

### Running on one VM

```
mpirun -np 4 ./heat --case V --N 64 --r 0.2 --steps 100 --decomp strips      # same as ./heat_mpi_1d
mpirun -np 3 ./heat_mpi_1d --case V --N 9 --r 0.2 --steps 100 --decomp strips   # uneven strips
```

Use `--oversubscribe` if you ask for more ranks than the VM has slots.

### Running on the cluster

All three VMs need the same source built at `~/heat-mpi`, passwordless
SSH between them, and hostnames that resolve over Tailscale. The example
hostfile is `docs/hosts`:

```
matheos slots=4
heat-mark slots=4
heat-maroun slots=4
```

Run from `~/heat-mpi` on one VM, one rank per VM in turn (`--map-by node`):

```
mpirun --hostfile docs/hosts --map-by node \
  --mca oob_tcp_if_include tailscale0 --mca btl_tcp_if_include tailscale0 --mca btl tcp,self \
  -np 4 ./heat_mpi_1d --case V --N 64 --r 0.2 --steps 100 --decomp strips
```

`--map-by slot` fills one VM first instead. Do not start more processes
on a VM than it has vCPUs.

### Correctness tests

Both scripts compare the strips output with the serial output using
`cmp` (bit for bit):

| Script | What it runs | Expected |
|---|---|---|
| `part2/scripts/run_correctness.sh` (one VM) | Cases 1, 2, V; N = 8, 9, 17, 65; P = 1-4 (48); edge cases such as N = 2, 4, 5, 10, 12 with P = N-1 and uneven splits (24); `--T` mode (8); refusal of P > N-1 and of r = 0.3 (2) | `pass=82 fail=0` |
| `part2/scripts/run_crossvm.sh` (3 VMs, run from `matheos`) | Cases 1, 2, V; N = 9, 12, 65; P = 2, 3, 4 spread over the three VMs | `pass=27 fail=0` |

```
bash part2/scripts/run_correctness.sh
bash part2/scripts/run_crossvm.sh
```

Results:

- One VM: `pass=82 fail=0` (`part2/results/mpi_strips_correctness_final.log`),
  run on the current binary (`e053a6e5ee185835e6a88b4b444c2ab923854233524d6b1ee83fa49f5856e722`,
  built from `src/heat_mpi_1d.cpp` with SHA-256
  `3c61295d6ffe5a331c24705663457d72e3f7acaf36416830312685edbef85b69`).
- Three VMs: `pass=27 fail=0` (`part2/results/mpi_strips_crossvm.log`).
  The log records the same binary hash on all three VMs
  (`897066344b3a28968c689140b716ae96d0ee6f9914160d71047a603fff41e54a`,
  built from `src/heat_mpi_1d.cpp` with SHA-256
  `3d74d8627c11f436eba9886a861f7ae22e84a0278d37177cc2d07ae9b9b7415e`).
- Rank placement over the three VMs: `part2/results/crossvm_placement.log`.

Note on binaries: after the three-VM run, the error message for an
unstable `r` was changed in `src/heat_mpi_1d.cpp` and `src/heat_mpi_2d.cpp`
(one line in each file: the message now says that `r > 0.25` makes the
explicit scheme unstable). No numerical code was changed. The one-VM
Part 2 suite was rerun on the new binary (82/82). The three-VM log above
was produced by the previous binary and was not repeated.

All three VMs are x86-64, so equality was checked directly on the mixed
cluster as well.

The `t_comm` and `t_total` values printed during these correctness runs
are not performance data (tiny grids, one start-up per run).
Performance analysis is Part 4.

Older logs, from earlier builds of the solver, are kept for history in
`part2/results/from_matheos/`. They are superseded by the logs above.

### Debugging the halo exchange

`heat_mpi_1d_debug` is identical to the production solver except that for
Case 2 with N = 8 and one step it prints each rank's first row, number of
rows and its lower and upper ghost rows:

```
mpirun --oversubscribe -np 3 ./heat_mpi_1d_debug --case 2 --N 8 --steps 1 --decomp strips
```

Logs: `part2/results/ghost_rows_case2_P2.log`, `ghost_rows_case2_P3.log`.
(The debug copy prints `decomp=1d` in its summary line.)

## Part 3: MPI 2D block solver

The blocks solver uses a two-dimensional process grid with
`--decomp blocks` (source: `src/heat_mpi_2d.cpp`, program `heat_mpi_2d`).
The strips solver `heat_mpi_1d` is unchanged.

### Domain decomposition

`MPI_Dims_create` chooses the process grid Py x Px (Py rows of blocks, Px
columns of blocks, Py >= Px) and `MPI_Cart_create` builds it
(non-periodic, `reorder = 0`, so each rank keeps its `MPI_COMM_WORLD`
number and `--map-by node` placement keeps its meaning). The N-1 interior
rows are split over the Py rows of blocks and the N-1 interior columns
over the Px columns of blocks with the same rule as Part 2: the first
(N-1) mod Py (or mod Px) get one extra row (column).

| P | process grid Py x Px |
|---|---|
| 1, 2, 3, 5, 7 | 1x1, 2x1, 3x1, 5x1, 7x1 (a single column of blocks, same layout as strips) |
| 4 | 2x2 |
| 6 | 3x2 |
| 8 | 4x2 |
| 12 | 4x3 |

Example, N = 8, P = 4: the 7 interior rows and 7 interior columns are
split 4 + 3 in each direction, so the four blocks (rows x columns) are
4x4, 4x3, 3x4 and 3x3.

### Halo exchange

Each rank stores its block with one ghost layer on every side, so the
array is (nx+2) x (ny+2). `MPI_Cart_shift` gives the four neighbours; at
the edge of the plate it returns `MPI_PROC_NULL`, so the same code runs
on every rank. Each step does four `MPI_Sendrecv` calls:

- two for the rows (up and down): one message of nx contiguous doubles,
  sent straight from the array;
- two for the columns (left and right): a column is not contiguous, so it
  is sent with the derived datatype `MPI_Type_vector(ny, 1, nx+2,
  MPI_DOUBLE)` (ny doubles, nx+2 apart), with no manual packing.

Corner ghost values are never exchanged because the 5-point stencil reads
only the north, south, east and west neighbours.

### Output

Each rank packs its block into a contiguous buffer, `MPI_Gatherv`
collects the blocks on rank 0, and rank 0 places each block at its
position, adds the physical boundary and writes one file. The file is
identical to the serial one for any P.

### Running on one VM

```
mpirun -np 4 ./heat --case V --N 64 --r 0.2 --steps 100 --decomp blocks      # same as ./heat_mpi_2d
```

### Running on the cluster

Same hostfile and flags as in Part 2:

```
mpirun --hostfile docs/hosts --map-by node \
  --mca oob_tcp_if_include tailscale0 --mca btl_tcp_if_include tailscale0 --mca btl tcp,self \
  --mca mpi_yield_when_idle 1 \
  -np 8 ./heat_mpi_2d --case V --N 64 --r 0.2 --steps 100 --decomp blocks
```

Our VMs have 4 vCPUs each. MPI processes spin while they wait, so
oversubscribing a VM (for example P = 6 or 8 on one VM) made it freeze
(kernel "soft lockup" messages). A cross-VM run also hung once when one
VM dropped off the tailnet. To keep a free vCPU for SSH and Tailscale we
run at most 4 ranks on one VM and at most 3 per VM on the cluster
(P <= 8), with `--mca mpi_yield_when_idle 1`.

### Correctness tests

Both scripts compare the blocks output with the serial output using
`cmp` (bit for bit):

| Script | What it runs | Expected |
|---|---|---|
| `part3/scripts/run_correctness.sh` (one VM) | Cases 1, 2, V; N = 8, 9, 17, 65; P = 1-4 (48); edge cases with one-node blocks and uneven splits in both directions (24); `--T` mode (8); blocks against strips at P = 2 and 4 (12); refusal of too many ranks and of r = 0.3 (2) | `pass=94 fail=0` |
| `part3/scripts/run_crossvm.sh` (3 VMs, run from `matheos`) | Cases 1, 2, V; N = 12, 65; P = 4, 6, 8 spread over the three VMs (2x2, 3x2 and 4x2 grids) | `pass=18 fail=0` |

```
bash part3/scripts/run_correctness.sh
bash part3/scripts/run_crossvm.sh
```

Results:

- One VM: `pass=94 fail=0` (`part3/results/mpi_blocks_correctness.log`),
  run on the binary built before the error-message edit (see the note
  below; the hashes are in the log header).
- Three VMs: `pass=18 fail=0` (`part3/results/mpi_blocks_crossvm.log`).
  The log records the same binary hash on all three VMs
  (`87d2e3fe82c06f76648670835b0a9762f414f772dfc128025c9f848ddbc1baa1`,
  built from `src/heat_mpi_2d.cpp` with SHA-256
  `f3ad0e43e34f07f7c11bec839b8ca409b8d3b42a73fa11823f3424f96eb3be6f`)
  and the rank placement (2 ranks per VM for P = 6).

Note on binaries: the 94/94 log and the three-VM log above were produced
by the binary built before the error-message edit described in Part 2
(message text only, no numerical code). The current binary is `42cd5a3da4f51cd3871438ca195a796a0fbe4dc84139d774762b301030b1a255`,
built from `src/heat_mpi_2d.cpp` with SHA-256 `6511cc44bbb9644935e70bd754362ce7cfe18d779d9cecc0d7fe51d6bd7a5c66`.
A first rerun of the one-VM suite on the current binary was stopped by
hand because the VM stalled (partial log kept in
`old/part3/mpi_blocks_correctness_aborted_partial_run.log`, not a result).
The one-machine suites were then rerun on the final binaries on a
separate 4-core machine with the same software (Ubuntu 24.04.5, GCC 13.3.0, Open MPI 4.1.6). The build
there gave byte-identical binaries (same SHA-256 as above for
`heat_mpi_2d`, and `e053a6e5ee185835e6a88b4b444c2ab923854233524d6b1ee83fa49f5856e722`
for `heat_mpi_1d`), and both suites passed (rerun again after `heat` gained the `--decomp strips|blocks` hand-over, with the same result): blocks `pass=94 fail=0`
(`part3/results/mpi_blocks_correctness_final_binary.log`) and strips
`pass=82 fail=0` (`part2/results/mpi_strips_correctness_final_binary.log`).

The 3x2 and 4x2 grids (P = 6, 8) are tested only across the three VMs,
because one VM has 4 vCPUs. The `t_comm` and `t_total` values printed
during these runs are not performance data. Performance analysis is
Part 4.

## Part 0: Network benchmarks

### Memory bandwidth (optional, for slide 1)

`part0/benchmarks/membw.cpp` measures main-memory bandwidth with STREAM-style
copy and triad kernels (3 x 256 MiB arrays, best of 10). It prints the
bandwidth with 1 thread and with all vCPUs, and the best possible time per
step at N = 8192, (N+1)^2 x 16 B / bandwidth. Build and run on each VM (about
10 seconds, needs about 800 MB of free RAM):

    g++ -std=c++17 -O3 -fopenmp part0/benchmarks/membw.cpp -o part0/benchmarks/membw
    ./part0/benchmarks/membw

Results (2 vCPUs per VM, best run; logs `part0/results/membw_*.log`, copied
from the terminal because the VMs could not reach GitHub that day):

| VM | Copy, 1 core | Copy, 2 cores | Memory limit per step, N = 8192 | Solver measured (Part 4) |
|---|---|---|---|---|
| `heat-mark` | 23.6 GB/s | 33.8 GB/s | 45.5 ms | 58.5 ms (78 % of the limit) |
| `matheos` | 19.6 GB/s | 25.3 GB/s | 54.7 ms | 58.4 ms (94 %) |
| `heat-maroun` | 13.5 GB/s | 18.9 GB/s | 79.5 ms | 112.2 ms (71 %) |

The serial solver is memory-bound. Matheos's laptop gave 9-12 GB/s in two
earlier sessions while throttled; the session with the laptop plugged in and
on Best performance is the one used.

### Cluster

| Hostfile name | Host CPU | vCPUs | RAM | OS | Open MPI |
|---|---|---|---|---|---|
| `matheos` | Intel Core i7-13620H | 4 | 4 GB | Ubuntu 24.04.5 LTS | 4.1.6 |
| `heat-mark` | Intel Core Ultra 9 285H | 4 | 4 GB | Ubuntu 24.04.5 LTS | 4.1.6 |
| `heat-maroun` | Intel Core i7-1255U | 4 | 4 GB | Ubuntu 24.04.5 LTS | 4.1.6 |

The VMs run in VirtualBox on the three team laptops and are connected through
one Tailscale tailnet (`tailscale0`). All three laptops were on Wi-Fi and plugged in during the
measurements (recorded in the `# network=` and `# power=` header lines of every CSV). The full table is in
`docs/cluster_specs.csv`; the example hostfile is `docs/hosts`.

### First MPI run (checkpoint C1)

`part0/results/cluster_hello.log` shows `mpirun` running `hostname` (3 processes) and
`hello` (6 processes, 2 on each VM) across the three VMs with `docs/hosts`, over
`tailscale0` with `--mca btl tcp,self`, as in the project description. The program is the
C program `hello.c` (archived in `old/part0/first_hello_check/`), built on each VM with
`cd ~/heat && mpicc hello.c -o hello`; the binary has the same SHA-256 on all three VMs
(`d72a9d254ef983befb10cb213d6fbd57c45032cb85268e506a1b4a28889624b4`).
`part0/benchmarks/hello.cpp` is a C++ version of the same program (prints
`Hello from rank i of N on <host>`); it was tested on one VM only. Build:

    mpic++ -std=c++17 -O3 -Wall -Wextra -DOMPI_SKIP_MPICXX part0/benchmarks/hello.cpp -o part0/benchmarks/hello

### Ping-pong benchmark

- Program: `part0/benchmarks/pingpong.cpp` (SHA-256 `0dbd0a55609c9b4d3c7505f9f312854aaf8312c309ecfa2503bc9b18b045bbd1`).
- Message sizes: 51 sizes from 8 B to 16 MiB (powers of two, 4 KiB steps from 4 to 128 KiB, and the halo sizes 4104, 16392 and 65544 B = 8(N+1) for N = 512, 2048, 8192), 5 repeats per size, 255 records per CSV.
- One-way time is the round trip divided by two.
- Build (from the project root, GCC 13.3.0, Open MPI 4.1.6):

      mpic++ -std=c++17 -O3 -Wall -Wextra part0/benchmarks/pingpong.cpp -o part0/benchmarks/pingpong

- Binary SHA-256 `afbb44f1d4f107388e77f33f2118cca9d197431a2fb6ed790434d02223febd5e`, identical on all three VMs.
- Run: `part0/run_pingpong.sh <configuration>` with one of `local_matheos`, `local_mark`, `local_maroun`, `matheos_mark`, `matheos_maroun`, `mark_maroun`. The script refuses to overwrite an existing CSV, asks for the network conditions (Wi-Fi or wired, plugged in, others idle) and logs `tailscale status` and `tailscale ping` before and after the run, with additional status snapshots every 30 s during cross-VM runs. The exact `mpirun` command of each run is in the header of its CSV.
- Each measurement was made while the other pairs were idle; no two measurements overlapped.

### Results

One-way time model `t(m) = ts + m * tw` (`m` in bytes), fitted per configuration
(`part0/results/network_summary.csv`):

| Configuration | ts | Bandwidth 1/tw | Path |
|---|---|---|---|
| same VM, matheos (TCP) | 13.5 us | 3175 MB/s | local |
| same VM, mark (TCP) | 3.3 us | 6146 MB/s | local |
| same VM, mark (shared memory) | 0.25 us | 9497 MB/s | local |
| same VM, maroun (TCP) | 55.5 us | 667 MB/s | local |
| matheos - mark | 51.8 ms | 0.83 MB/s | Direct with DERP fallback |
| matheos - maroun | 34.1 ms | 0.56 MB/s | Direct observed |
| mark - maroun | 49.9 ms | 0.43 MB/s | Direct with DERP fallback |

Evidence for the path: `part0/results/network_conditions_*.log` (one log per
person). `tailscale status` snapshots during the runs show a direct path in 85
of 86 snapshots for matheos - mark, 83 of 83 for matheos - maroun and 94 of 95
for mark - maroun; the single non-direct snapshot of matheos - mark and the one
of mark - maroun (22:05:09 UTC) show a relay. Both `tailscale ping` checks
(before and after each run) were direct for all three pairs.

### How the model is fitted

`ts` is the median of the per-size median latencies for messages up to 1 KiB.
`tw` is a least-squares fit through the origin of (median - ts) against size,
on sizes of 1 MiB and above. Bandwidth is `1/tw` (1 byte per microsecond =
1 MB/s). The analysis is `python3 part0/analyze_pingpong.py` (numpy and
matplotlib only; `--extra local_mark_shm` adds the shared-memory run as a further
configuration). It writes `stats_*.csv`, `network_summary.csv`,
`halo_model_accuracy.csv`, `fit_*.png` and `all_communication_plots.png` into
`part0/results/`. It is a numpy-only rewrite of the pandas analysis first
written by Matheos; its `stats_*.csv`, `network_summary.csv` and
`halo_model_accuracy.csv` were checked against his outputs (identical to a
relative difference below 1e-9). `all_communication_plots.png` is a new figure.

### Limits of the model

- **The straight line does not fit the middle sizes.** At the three halo sizes its error against the measured median is between 2.6% and 66.8% (`halo_model_accuracy.csv`). For the performance model in Part 4, use the measured medians at the solver's halo sizes (`stats_*.csv`) next to the fitted line.
- **There is a step at 64 KiB on all six TCP configurations.** On the three VM pairs the one-way time jumps by about 82-84 ms between 61440 B and 65536 B (matheos - mark 139 to 222 ms, mark - maroun 127 to 210 ms, matheos - maroun 121 to 205 ms). It also appears on the three same-VM runs, where no internet is involved (matheos 29.6 to 77.0 us, mark 14.5 to 22.4 us, maroun 142 to 360 us). Open MPI's TCP transport has `btl_tcp_eager_limit` = 65536 B including the header (`ompi_info --param btl tcp --level 9`), which is consistent with larger messages needing a handshake; the step belongs to the transport, not to one network. We did not rerun with a different limit. The halo of N = 8192 (65544 B) is above this threshold; those of N = 512 and N = 2048 are below it.
- **One noisy point.** For matheos - mark the median at 65544 B (394 ms, repeats 262-544 ms) is far above the neighbouring 65536 B (222 ms). Eight bytes cannot change the protocol, so we attribute this to the network at that moment. The other two pairs show no such outlier at 65544 B.
- **Same-VM numbers are TCP, not shared memory.** The `local_*` runs used `--mca btl tcp,self`, so two ranks on one VM communicated through a TCP socket, as in the project description's example. A solver run on one VM with the default transport uses shared memory. `run_pingpong_shm.sh` repeats the measurement on mark with `--mca btl self,vader` (`pingpong_local_mark_shm.csv`): ts = 0.25 us and a fitted bandwidth of 9497 MB/s, against 3.3 us and 6146 MB/s over TCP. The raw medians are about 24 GB/s at 1 MiB and 8.7 GB/s at 16 MiB, so the straight line fits this transport poorly (errors of -62%, -19% and +26% at the halo sizes). The cross-VM scripts of Parts 2 and 3 use `--mca btl tcp,self`.
- `local_maroun` (ts 55 us, 667 MB/s) is much slower than the other two same-VM runs.
- **Power cut during `mark_maroun`.** The run completed (all 255 records). The exact time of the cut and the battery state were not recorded; see the NOTE at the end of `network_conditions_mark.log`.

## Current status

- Parts 0-4 completed; Part 5 (GPU, optional) not attempted (see below).
- Correctness: strips 82/82 (one VM) and 27/27 (three VMs); blocks 94/94 and 18/18.
- Report: `report/report.pdf`; slides: `report/slides.pdf` / `.pptx`; summary: `report/Project_Summary.docx`; background-notes solutions: `solutions/solutions.pdf`.
- LLM logs: `llm_log/`.

## Part 4 — Performance evaluation

### Experimental coverage

The completed reduced experimental plan includes:

- Serial baselines on all three VMs: 15 experimental cells.
- Single-VM strong scaling: 54 experimental cells.
- Distributed strong scaling: 42 experimental cells.
- Distributed weak scaling: 8 experimental cells.
- 150 distributed measurements, including four flagged runs.
- Analytical performance predictions and 16 figures in PNG and PDF.

### Official distributed datasets

The distributed analysis uses only:

- part4/results/crossvm_strong_steps50_safe.csv
- part4/results/crossvm_strong_steps50_safe_all2cpu.csv
- part4/results/crossvm_weak_steps50_safe_all2cpu.csv

Pilot runs, checkpoint files, interrupted experiments and earlier
500-step measurements are retained as historical evidence but are
not combined with the official distributed datasets.

### Reproduce the analysis

From the repository root:

    python3 part4/scripts/baseline_table.py
    python3 part4/scripts/analyze_scaling.py
    python3 part4/scripts/analyze_crossvm.py
    python3 part4/scripts/performance_model.py
    python3 part4/scripts/plot_performance.py
    python3 part4/scripts/plot_model.py

The analysis uses the preserved network parameter snapshot in
part4/inputs/network_summary.csv.

See:

- part4/FINDINGS.md
- part4/MODEL_METHODOLOGY.md
- part4/plots/

### Experimental limitations

The original distributed scaling plan was reduced because of
repeated VM freezes and guest kernel scheduling stalls.

- Distributed experiments use 50 timesteps rather than 500.
- Distributed process counts are limited to P=1,2,4,6.
- The cluster used for the study has 6 slots (`docs/hosts_safe`: two MPI
  ranks per VM), so P=6 is the full cluster. P=8 and P=12 belonged to
  the original 12-slot plan (`docs/hosts`, four slots per VM) and were
  not timed: with 2 vCPUs per VM they would break the rule of no more
  processes than vCPUs. Oversubscription was avoided. P=8 was run across
  the three VMs for correctness only (Part 3, 4x2 grid, 18/18). The Part 3
  strips-or-blocks question at P=8 is answered with the Part 4 model
  instead (`part4/results/low_latency_predictions.csv`, `current_model_s`):
  strips faster with node placement, blocks faster with slot placement.
- docs/hosts_safe limits each VM to two MPI ranks.
- Most strong scaling measurements used four allocated vCPUs
  per VM, with at most two MPI ranks per VM.
- The remaining P=6, N=8192 strong scaling measurements and
  all weak scaling measurements used two vCPUs per VM.
- Four strong scaling cells have unmatched hardware-configuration
  baselines; their speedups are provisional.
- Flagged measurements remain in the raw datasets.
- Network parameters were measured in a separate session.
- Virtualization stalls were observed, but their root cause
  was not conclusively established.

No distributed speedup crossover was observed within the tested
grid sizes and network conditions.

The MPI solver implementations were not modified during this
integration.

### Part 0 integration note

The NumPy-based analysis includes the six original TCP
configurations and the additional Mark shared-memory configuration.

Regenerate all seven configurations with:

    python3 part0/analyze_pingpong.py --extra local_mark_shm

The Matheos-Mark and Mark-Maroun connections exhibited temporary
DERP fallback. Matheos-Maroun was observed using direct routing.

The shared-memory MPI benchmark is not a CPU-to-RAM memory
bandwidth benchmark.

See part0/METHODOLOGY.md for the original six-configuration
measurement methodology.

## Part 5 (GPU)

Part 5 was not attempted. The nodes are VirtualBox VMs, which cannot use the host GPU, so it would have needed native Ubuntu or WSL2 nodes on the two NVIDIA laptops (Mark, Matheos), with Maroun's laptop as a CPU-only node. There was no time left after the Part 4 stalls.

## Background-notes solutions

`solutions/solutions.pdf` contains the solutions to the background notes. `solutions/numerics.py` produces the numbers used in it (run `python3 solutions/numerics.py`).

## Team contributions

- Mark Harb: Parts 2 and 3 (strips and blocks MPI solvers and their correctness tests) and the first part of Part 4 (serial baselines, single-VM strong scaling, cross-VM runner script, first cross-VM runs).
- Matheos: Parts 0 and 1 (cluster and network measurement, serial solver, convergence study) and the rest of Part 4 (cross-VM runs, analysis, performance model, plots, FINDINGS.md).
- Maroun: presentation slides, PDF deliverables and the 2-page summary; his VM was the third cluster node.

## Live demo (one command)

On the launching VM (for example `mark`), from `~/heat-mpi`:

```
./demo.sh
```

This builds the programs if needed and starts a small web dashboard
(`demo/dashboard.py`, Python standard library only) on port 8000. The VMs
have no desktop, so open it in the laptop's browser:

1. One-time setup in VirtualBox, on the launching VM: Settings, Network,
   Adapter 1 (NAT), Advanced, Port Forwarding, add TCP, host IP 127.0.0.1,
   host port 8000, guest port 8000.
2. Open http://localhost:8000 on the laptop.

From the page:

- **Check cluster**: where MPI places the ranks (`docs/hosts_safe`, one per VM
  first) and a Tailscale ping to each other VM (direct or DERP, round trip).
- **Run on the cluster**: Cases 1 and 2 with `mpirun ... ./heat --decomp
  strips|blocks`, the serial program with the same options, a bit-for-bit
  comparison of the two output files, both heat maps (hover for values) and
  the timings with the communication share. Every run is listed in a table.
- **Change N, P or the decomposition on request**: the form and the preset
  buttons. Each run shows a time estimate first; runs estimated above 150 s
  are refused unless "run anyway" is ticked. With `--T 0.01` the number of
  steps grows with N squared, so for large N use a fixed step count (preset
  "N 1024 · 100 steps", about 30 s).

The exact `mpirun` commands and their output appear on the page and in the
terminal. A typical 5-minute demo: check the cluster (10 s), run N = 64,
P = 3, blocks (about 45 s), explain, then one or two requested changes.
`./demo.sh --local` rehearses on one machine without the cluster.
