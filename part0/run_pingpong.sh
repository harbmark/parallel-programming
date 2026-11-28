#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$(realpath "$0")")"

if [[ $# -ne 1 ]]; then
    echo "Usage: $0 CONFIGURATION"
    exit 1
fi

pair="$1"
local_host="$(hostname -s | tr A-Z a-z)"
peer=""

case "$pair" in
    local_matheos)
        expected="matheos"
        ;;
    local_mark)
        expected="mark"
        ;;
    local_maroun)
        expected="maroun"
        ;;
    matheos_mark)
        expected="matheos"
        peer="heat-mark"
        ;;
    matheos_maroun)
        expected="matheos"
        peer="heat-maroun"
        ;;
    mark_maroun)
        expected="mark"
        peer="heat-maroun"
        ;;
    *)
        echo "Unknown configuration: $pair"
        exit 1
        ;;
esac

if [[ "$local_host" != "$expected" ]]; then
    echo "Run this configuration on $expected"
    exit 1
fi

mkdir -p results

output="results/pingpong_${pair}.csv"
log="results/network_conditions.log"

if [[ -e "$output" ]]; then
    echo "Output already exists: $output"
    exit 1
fi

binary="$(pwd)/benchmarks/pingpong"

if [[ ! -x "$binary" ]]; then
    echo "Benchmark binary missing: $binary"
    exit 1
fi

cmd=(
    mpirun -np 2
    --mca oob_tcp_if_include tailscale0
    --mca btl_tcp_if_include tailscale0
    --mca btl tcp,self
    --mca mpi_yield_when_idle 1
)

if [[ -n "$peer" ]]; then
    cmd+=(--host "$local_host,$peer" --map-by node)
fi

cmd+=("$binary")

read -rp "Wi-Fi/network conditions: " wifi
read -rp "Are participating laptops plugged in? " power
read -rp "Are other workloads stopped and unused VMs idle? " idle

if [[ "$idle" != "yes" ]]; then
    echo "Prepare the cluster before running."
    exit 1
fi

record_conditions() {
    echo "=== $pair : $1 ==="
    date --iso-8601=seconds
    echo "Host: $local_host"
    echo "Network: $wifi"
    echo "Power: $power"
    echo "Idle confirmation: $idle"
    echo "=== Tailscale status ==="
    tailscale status || true

    if [[ -n "$peer" ]]; then
        echo "=== Tailscale ping ==="
        tailscale ping --c 5 "$peer" || true
    fi

    echo
}

record_conditions BEFORE | tee -a "$log"

echo "=== Running benchmark ==="
printf '%q ' "${cmd[@]}"
echo

tmp="$(mktemp "${output}.XXXXXX")"
trap 'rm -f "$tmp"' EXIT

{
    echo "# configuration=$pair"
    echo "# date=$(date --iso-8601=seconds)"
    echo "# hostname=$local_host"
    echo "# network=$wifi"
    echo "# power=$power"
    printf '# command='
    printf '%q ' "${cmd[@]}"
    printf '\n'
    if [[ -n "$peer" ]]; then
        (
            while true; do
                echo "=== $pair : DURING ==="
                date --iso-8601=seconds
                tailscale status
                sleep 30
            done
        ) >> "$log" 2>&1 &
        monitor_pid=$!

        trap 'kill "$monitor_pid" 2>/dev/null || true; rm -f "$tmp"' EXIT

        "${cmd[@]}" 2>> "$log" || exit $?

        kill "$monitor_pid" 2>/dev/null || true
        wait "$monitor_pid" 2>/dev/null || true
        trap 'rm -f "$tmp"' EXIT
    else
        "${cmd[@]}"
    fi
} > "$tmp"

mv "$tmp" "$output"

record_conditions AFTER | tee -a "$log"

echo "Completed: $output"
echo "Measurement records:"
grep -c '^[0-9]' "$output"
