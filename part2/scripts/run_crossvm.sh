#!/usr/bin/env bash
# Part 2 cross-VM correctness: serial vs strips spread over the 3 VMs (cmp).
# Run from Matheos's VM (all three VMs on, same ~/heat-mpi/heat_mpi_1d on each):
#   bash part2/scripts/run_crossvm.sh
set -u
cd "$(dirname "$0")/../.." || exit 1
LOG=part2/results/mpi_strips_crossvm.log
HOSTFILE=docs/hosts
STEPS=100
MCA="--mca oob_tcp_if_include tailscale0 --mca btl_tcp_if_include tailscale0 --mca btl tcp,self"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0

{
  echo "# run_crossvm.sh  $(date -Is)  host=$(hostname)"
  echo "# local binary:"; sha256sum heat_mpi_1d
  for h in heat-mark heat-maroun; do
    echo "# $h binary:"; ssh -o BatchMode=yes "$h" 'sha256sum ~/heat-mpi/heat_mpi_1d' 2>&1
  done
  echo "# hostfile:"; cat "$HOSTFILE"
  echo "# steps=$STEPS, --map-by node (ranks dealt one per VM in turn)"
} > "$LOG"

for c in 1 2 V; do
  for n in 9 12 65; do
    ser="$TMP/serial_${c}_${n}.bin"
    ./heat --case "$c" --N "$n" --r 0.2 --steps "$STEPS" --decomp serial --out "$ser" > /dev/null 2>&1 \
      || { echo "SERIAL FAILED case=$c N=$n" | tee -a "$LOG"; exit 1; }
    for p in 2 3 4; do
      par="$TMP/par.bin"; rm -f "$par"
      cmd="mpirun --hostfile $HOSTFILE --map-by node $MCA -np $p ./heat_mpi_1d --case $c --N $n --r 0.2 --steps $STEPS --decomp strips --out $par"
      if $cmd > /dev/null 2>&1 && cmp -s "$ser" "$par"; then
        echo "PASS case=$c N=$n P=$p" >> "$LOG"; pass=$((pass+1))
      else
        echo "FAIL case=$c N=$n P=$p  ($cmd)" | tee -a "$LOG"; fail=$((fail+1))
      fi
    done
  done
done

echo "pass=$pass fail=$fail" | tee -a "$LOG"
echo "(expected pass=27 fail=0)"
[ "$fail" -eq 0 ]
