# Part 4 — Final Technical Findings

## Experimental coverage

- 126 strong scaling measurements.
- 24 weak scaling measurements.
- 150 total measurements across 50 cells.
- Four measurements flagged by the 10x rule.
- 146 measurements retained for filtered statistics.
- Zero validation errors.
- Distributed experiments used 50 timesteps.
- Maximum tested process count: P=6.

## Communication dominance

Distributed weak scaling communication fractions
range from 98.28% to 99.57%.

The distributed system is communication-bound.

Adding remote MPI ranks substantially increases
runtime compared with the single-rank baseline.

## Decomposition comparison

Across 18 paired strong scaling configurations:

- Blocks faster: 11.
- Strips faster: 7.
- Exact ties: 0.

The largest measured advantage for blocks occurs
at N=8192, P=6, slot placement:

- Strips: 43.2908 seconds.
- Blocks: 12.8822 seconds.
- Blocks are approximately 3.36 times faster.

There is no universal measured crossover point.

Near-equal runtimes must be interpreted alongside
the observed measurement variability.

## Rank placement

At N=8192 and P=6:

Node placement:
- Blocks: 59.7049 seconds.
- Strips: 62.0052 seconds.

Slot placement:
- Blocks: 12.8822 seconds.
- Strips: 43.2908 seconds.

Both placements use two ranks per VM, but rank
ordering changes the communication interfaces.

For blocks, slot placement reduces measured
runtime by approximately 78.4%.

## Analytical model accuracy

- Strong scaling MAPE: 35.60%.
- Weak scaling MAPE: 35.17%.
- Correct decomposition winner predictions: 10/18.
- Winner prediction accuracy: 55.56%.

Always predicting blocks would classify 11/18
configurations correctly.

The model explains some communication trends
but has limited predictive accuracy.

## Hypothetical low-latency network

Remote startup latency is reduced to 1 microsecond
while measured bandwidth remains unchanged.

Predicted node-placement improvements:

N=512:
- P=4 strips: 6.24x.
- P=4 blocks: 14.77x.
- P=8 strips: 6.25x.
- P=8 blocks: 15.13x.

N=2048:
- P=4 strips: 2.29x.
- P=4 blocks: 4.12x.
- P=8 strips: 2.30x.
- P=8 blocks: 4.46x.

N=8192:
- P=4 strips: 1.30x.
- P=4 blocks: 1.52x.
- P=8 strips: 1.31x.
- P=8 blocks: 1.83x.

Maximum predicted improvement: 21.85x,
for N=512, P=8, blocks, slot placement.

These are theoretical results, not measurements.

## Limitations

- P=8 and P=12 experiments were not timed: with 2 vCPUs per VM (6 in
  total) they would exceed one process per vCPU. P=8 is covered by the
  model only (current_model_s in low_latency_predictions.csv).
- VM kernel stalls caused substantial variability.
- The precise cause of the stalls remains unconfirmed.
- Four strong scaling cells have unmatched baselines.
- Allocated vCPUs changed during experimentation.
- Part 0 and Part 4 used different measurement sessions.
- Post-run routing checks do not prove continuous
  direct connectivity throughout a benchmark.
- The model assumes ideal concurrency within phases.
- Network contention and datatype packing are not
  explicitly modeled.
- The low-latency scenario changes startup latency
  only, not bandwidth.
- Theoretical full-cluster scenarios use four slots
  per VM, unlike the measured two-slot experiments.

## Recommendations

- Prefer local execution for small grids on this cluster.
- Reduce the number of remote communication interfaces.
- Evaluate rank placement alongside decomposition.
- Consider blocks for large grids, particularly with
  favorable slot placement.
- Use a stable, low-latency, high-bandwidth network
  for distributed scientific computing.
- Resolve virtualization instability before attempting
  larger process counts.
- Preserve raw measurements and report variability.
