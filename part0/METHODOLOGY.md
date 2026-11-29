# Part 0 — MPI Network Benchmark Methodology

## 1. Objective

Measure the communication characteristics of the three-VM
MPI cluster and estimate the parameters of the model:

    T_msg = ts + m * tw

where:
- ts is the startup latency.
- m is the message size in bytes.
- tw is the transmission time per byte.

## 2. Experimental configurations

Six original TCP configurations were measured:

- Matheos local
- Mark local
- Maroun local
- Matheos–Mark
- Matheos–Maroun
- Mark–Maroun

All official measurements were conducted on November 27, 2026.

Each benchmark used exactly two MPI processes.

## 3. Message sizes

The benchmark includes:

- Powers of two from 8 bytes to 16 MiB.
- Additional sizes from 4 KiB to 128 KiB in 4 KiB increments.
- Exact solver halo message sizes: 4104, 16392 and 65544 bytes.

After removing duplicates, there are 51 distinct message sizes.

Each size is measured five times, giving:

- 255 measurement records per configuration.
- 1530 measurement records across all six configurations.

## 4. Warm-up and timed iterations

Before timing each message size:

- Five warm-up exchanges for sizes up to 64 KiB.
- One warm-up exchange for larger sizes.

Timed iterations per repeat:

| Message size | Iterations |
|---|---:|
| Up to 1 KiB | 100 |
| Above 1 KiB through 64 KiB | 30 |
| Above 64 KiB through 1 MiB | 10 |
| Above 1 MiB and below 8 MiB | 3 |
| 8 MiB and above | 1 |

Warm-up exchanges are excluded from timing.

## 5. MPI configuration

The following MPI options were used consistently:

    --mca oob_tcp_if_include tailscale0
    --mca btl_tcp_if_include tailscale0
    --mca btl tcp,self
    --mca mpi_yield_when_idle 1

Cross-VM measurements used one MPI process per VM.

The exact execution command is recorded in each raw CSV file.

Local measurements use the same TCP configuration.
They are not shared-memory MPI benchmarks.

## 6. Timing and statistical methodology

MPI_Wtime is used to measure repeated round-trip exchanges.

Average round-trip time:

    RTT = elapsed_time / iterations

Estimated one-way communication time:

    T_msg = RTT / 2

For each message size, the analysis calculates:

- Minimum one-way time.
- Median one-way time.
- Maximum one-way time.
- Spread (maximum minus minimum).
- Effective bandwidth.

The median of the five repeats is used for model fitting.

## 7. Communication model fitting

Startup latency ts is estimated as the median of the
per-size median one-way times for messages up to 1024 bytes.

The transmission parameter tw is estimated using
fixed-intercept least squares over message sizes
greater than or equal to 1 MiB:

    tw = sum(m * (T_msg - ts)) / sum(m^2)

The intercept is fixed at the previously estimated ts.

Both parameters must be strictly positive.

Unit conversions:

    tw_ns_per_byte = tw_us_per_byte * 1000
    tw_ns_per_double = tw_ns_per_byte * 8
    bandwidth_MBps = 1 / tw_us_per_byte

Bandwidth is expressed in decimal MB/s.

## 8. Network monitoring

Tailscale status and ping were recorded before and after
each cross-VM benchmark.

Tailscale status was also sampled approximately every
30 seconds during cross-VM measurements.

Routing classifications were assigned manually after
reviewing the recorded network logs.

| Configuration | Routing |
|---|---|
| local_matheos | local |
| local_mark | local |
| local_maroun | local |
| matheos_mark | direct_with_derp_fallback |
| matheos_maroun | direct_observed |
| mark_maroun | direct_with_derp_fallback |

Matheos–Mark:
A temporary Paris DERP fallback was observed at 20:15:14 UTC.
Direct connectivity was observed again at 20:15:44 UTC.

Matheos–Maroun:
Direct connectivity was observed at all recorded checks
during the official benchmark.

Mark–Maroun:
A temporary Paris DERP fallback was observed at 22:05:09 UTC.
Direct connectivity was observed again at 22:05:39 UTC.

## 9. Experimental limitations

- All measurements used Wi-Fi.
- Network latency and throughput may vary over time.
- Tailscale routing may change during a benchmark.
- Periodic monitoring cannot detect every routing transition.
- The exact duration of DERP fallback periods is unknown.
- The one-way time is estimated as half the round-trip time.
- The linear communication model is an approximation.
- Large-message bandwidth may not accurately represent
  smaller solver halo messages.
- Five repeats characterize short-term variability within
  a session, not variability across different days.
- Local performance differences may reflect hardware,
  virtualization, scheduling and system conditions.

Electricity outage during Mark–Maroun:

An electricity outage occurred during the benchmark.
The exact time was not recorded. The benchmark continued
and completed successfully. Laptop power conditions after
the outage and conditions on Maroun's side are unknown.

The measurements are retained, but the possible effect
of this outage on performance cannot be determined.

## 10. Validation

All six configurations passed the analysis checks:

- Exactly 255 records per configuration.
- All 51 expected message sizes present.
- Exactly five repeats per message size.
- Positive and finite one-way communication times.
- Consistency between round-trip and one-way times.
- Correct iteration count for messages of 8 MiB and above.
- Positive fitted communication parameters.

Total validated measurement records: 1530.

SHA-256 verification also confirmed that the existing
1D and 2D MPI solver sources and executables remained
unchanged during Part 0 refinement.

## 11. Reproducing the analysis

From the part0 directory:

    python3 analyze_pingpong.py --extra local_mark_shm

The analysis generates:

- Per-configuration statistical CSV files.
- Six measured-versus-fitted communication plots.
- network_summary.csv containing the fitted parameters
  and reviewed routing classifications.

Raw measurement CSV files and network condition logs
are preserved in the results directory.

## 12. Additional shared-memory experiment

Mark subsequently added a seventh configuration using
the Open MPI shared-memory transport on his VM.

This adds 255 records, bringing the combined dataset
to 1785 records across seven configurations.

The original six-configuration methodology remains
documented above.

The shared-memory experiment is supplementary and is
not used as an input to the Part 4 TCP performance model.

It is not a CPU-to-RAM memory bandwidth measurement.
