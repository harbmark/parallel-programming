#!/usr/bin/env bash
# Same-VM ping-pong over shared memory (Open MPI "vader" transport).
# Companion to run_pingpong.sh: its local_* runs use --mca btl tcp,self (TCP on the same machine).
# Output: results/pingpong_local_<host>_shm.csv   (same format as the other CSVs)
set -euo pipefail

cd "$(dirname "$(realpath "$0")")"

host="$(hostname -s | tr A-Z a-z)"
pair="local_${host}_shm"
output="results/pingpong_${pair}.csv"
binary="$(pwd)/benchmarks/pingpong"

mkdir -p results

if [[ -e "$output" ]]; then
    echo "Output already exists: $output"
    exit 1
fi

if [[ ! -x "$binary" ]]; then
    echo "Benchmark binary missing: $binary"
    exit 1
fi

cmd=(
    mpirun -np 2
    --mca oob_tcp_if_include tailscale0
    --mca btl self,vader
    --mca mpi_yield_when_idle 1
    "$binary"
)

read -rp "Network conditions: " wifi
read -rp "Is the laptop plugged in? " power
read -rp "Are other workloads stopped and unused VMs idle? " idle

if [[ "$idle" != "yes" ]]; then
    echo "Prepare the machine before running."
    exit 1
fi

echo "=== Running benchmark ==="
printf '%q ' "${cmd[@]}"
echo

tmp="$(mktemp "${output}.XXXXXX")"
trap 'rm -f "$tmp"' EXIT

{
    echo "# configuration=$pair"
    echo "# date=$(date --iso-8601=seconds)"
    echo "# hostname=$host"
    echo "# network=$wifi"
    echo "# power=$power"
    printf '# command='
    printf '%q ' "${cmd[@]}"
    printf '\n'
    "${cmd[@]}"
} > "$tmp"

mv "$tmp" "$output"

echo "Completed: $output"
echo "Measurement records:"
grep -c '^[0-9]' "$output"
