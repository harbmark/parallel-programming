# Part 4 — Analytical Performance Model

## 1. Objective

Predict the runtime of the MPI heat equation solvers
using measured computation costs, communication
parameters, decomposition geometry and rank placement.

Compare analytical predictions with measured strong
and weak scaling results.

## 2. Input data

- Part 0: six measured communication parameter sets.
- Part 4: serial computation costs for all three VMs.
- Part 4: 150 completed scaling measurements.
- 50 experimental cells, with three repetitions each.
- Four abnormal measurements excluded using the
  documented 10x runtime rule.
- All original measurements remain preserved.

## 3. Computation model

Each rank owns a portion of the (N-1)^2 interior nodes.

The computation cost per rank is estimated as:

T_comp_rank = local_nodes * host_compute_cost

The host computation cost is obtained from the serial
baseline measurements, using logarithmic interpolation
in global grid size when necessary.

The predicted computation time per step is the maximum
estimated computation time among all ranks.

This approximation does not explicitly account for
cache effects, memory bandwidth contention, MPI
implementation overhead or virtualization overhead.

## 4. Communication model

The one-way message cost is:

T_msg = ts + m * tw

where:

- ts is startup latency in seconds.
- m is message payload size in bytes.
- tw is transfer time in seconds per byte.

Part 0 measured parameters are selected according to
the source and destination VM of each message.

Local communication uses the corresponding local
TCP measurements.

Remote communication uses the measured parameters
for the corresponding pair of VMs.

## 5. Strip decomposition

The N-1 interior rows are distributed across P ranks.

The first remainder ranks receive one extra row.

Each exchanged row contains N+1 doubles.

Each timestep contains two MPI_Sendrecv calls.

The aggregate bidirectional payload per timestep is:

V_strips = 16 * (P-1) * (N+1) bytes

Physical boundaries do not generate network messages.

## 6. Block decomposition

The process grid has dimensions Py by Px.

The interior grid is partitioned independently in both
dimensions, with remainder nodes assigned to the first
coordinates.

Each row message contains nx doubles.
Each column message contains ny doubles.

Columns use MPI_Type_vector.

Each timestep contains four MPI_Sendrecv calls.

Corner ghost values are not exchanged because the
five-point stencil does not require them.

The aggregate bidirectional payload per timestep is:

V_blocks = 16 * (N-1) * (Py+Px-2) bytes

## 7. Rank placement

Measured configurations use two MPI slots per VM.

Node placement distributes consecutive ranks across
the three VMs in round-robin order.

Slot placement fills the available slots of one VM
before moving to the next VM.

The model distinguishes local and remote messages.

The hypothetical full-cluster scenarios use four
slots per VM and include P=8 and P=12.

These hypothetical scenarios are not experimental
measurements.

## 8. Communication phases

Each communication phase is modeled using the maximum
message cost among its active directed messages.

The phase costs are summed to estimate communication
time per timestep.

This assumes ideal concurrency within each phase.

Actual MPI execution may involve synchronization,
network contention, datatype packing, protocol
overheads and dependencies between ranks.

Consequently, the phase model is an approximation.

## 9. Total runtime

T_step = T_comp + T_comm

T_predicted = steps * T_step

The distributed scaling experiments use 50 steps.

The measured total, computation and communication
times are independently reduced using MPI_MAX.

Their maxima can originate from different ranks.
Therefore measured computation and communication
times need not sum exactly to measured total time.

## 10. Prediction accuracy

Absolute percentage error:

APE = 100 * abs(T_predicted-T_measured)/T_measured

MAPE is the mean absolute percentage error across
the corresponding experimental cells.

Observed results:

- Strong scaling MAPE: 35.60%.
- Weak scaling MAPE: 35.17%.

The model is useful for interpreting performance
trends but is not a precise runtime predictor.

## 11. Low-latency scenario

Remote startup latency is hypothetically reduced
to 1 microsecond.

Measured transfer costs per byte remain unchanged.

Local communication parameters remain unchanged.

This isolates the effect of startup latency and does
not represent a complete high-performance network.

All results in this scenario are theoretical.

## 12. Experimental limitations

- Part 0 and Part 4 were measured in different sessions.
- Network conditions varied during the experiments.
- Tailscale routing checks after runs cannot establish
  the route used throughout each run.
- VM kernel stalls affected several measurements.
- The precise cause of the stalls was not established.
- Allocated vCPUs changed from four to two per VM
  during the distributed experiments.
- Four strong scaling cells use unmatched P=1
  baselines and their speedups are provisional.
- P=8 and P=12 were not measured in the reduced plan.
- The model does not explicitly simulate network
  contention or MPI datatype packing.

## 13. Reproduction

From the repository root:

python3 part4/scripts/analyze_crossvm.py
python3 part4/scripts/performance_model.py
python3 part4/scripts/plot_performance.py
python3 part4/scripts/plot_model.py

The performance model reads the refined Part 0
network parameters from:

part4/inputs/network_summary.csv

This repository-relative input is a byte-for-byte
verified copy of the refined Part 0 network summary.

The model can therefore be reproduced without
depending on an external directory.

## 14. Generated outputs

- results/crossvm_summary.csv
- results/crossvm_flagged_runs.csv
- results/model_predictions.csv
- results/model_accuracy.csv
- results/halo_geometry.csv
- results/low_latency_predictions.csv
- plots/01 through 16, in PNG and PDF formats.
