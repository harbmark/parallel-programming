#!/usr/bin/env bash
# Part 3 cross-VM correctness: serial vs blocks spread over the 3 VMs (cmp).
# Run from Matheos's VM (all three VMs on, same ~/heat-mpi/heat_mpi_2d on each):
#   bash part3/scripts/run_crossvm.sh
# P = 4 (2x2), 6 (3x2), 8 (4x2) are real 2D grids; --map-by node deals ranks one per VM in turn.
# P stays <= 8: at most 3 ranks per VM, so each 4-vCPU VM keeps a free CPU for sshd/tailscale
# (P = 12 would use all 4 vCPUs of every VM; not tested here).
set -u
cd "$(dirname "$0")/../.." || exit 1
mkdir -p part3/results
LOG=part3/results/mpi_blocks_crossvm.log
HOSTFILE=docs/hosts
STEPS=100
MCA="--mca oob_tcp_if_include tailscale0 --mca btl_tcp_if_include tailscale0 --mca btl tcp,self --mca mpi_yield_when_idle 1"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0

{
  echo "# part3/scripts/run_crossvm.sh  $(date -Is)  host=$(hostname)"
  echo "# local binary:"; sha256sum heat_mpi_2d
  for h in heat-mark heat-maroun; do
    echo "# $h binary:"; ssh -o BatchMode=yes "$h" 'sha256sum ~/heat-mpi/heat_mpi_2d' 2>&1
  done
  echo "# hostfile:"; cat "$HOSTFILE"
  echo "# steps=$STEPS, --map-by node"
  echo "# placement for P=6 (ranks per VM):"
  mpirun --hostfile "$HOSTFILE" --map-by node $MCA -np 6 hostname 2>&1 | sort | uniq -c
} > "$LOG"

for c in 1 2 V; do
  for n in 12 65; do
    ser="$TMP/serial_${c}_${n}.bin"
    ./heat --case "$c" --N "$n" --r 0.2 --steps "$STEPS" --decomp serial --out "$ser" > /dev/null 2>&1 \
      || { echo "SERIAL FAILED case=$c N=$n" | tee -a "$LOG"; exit 1; }
    for p in 4 6 8; do
      par="$TMP/par.bin"; rm -f "$par"
      cmd="mpirun --hostfile $HOSTFILE --map-by node $MCA -np $p ./heat_mpi_2d --case $c --N $n --r 0.2 --steps $STEPS --decomp blocks --out $par"
      if $cmd > /dev/null 2>&1 && cmp -s "$ser" "$par"; then
        echo "PASS case=$c N=$n P=$p" >> "$LOG"; pass=$((pass+1))
      else
        echo "FAIL case=$c N=$n P=$p  ($cmd)" | tee -a "$LOG"; fail=$((fail+1))
      fi
    done
  done
done

echo "pass=$pass fail=$fail" | tee -a "$LOG"
echo "(expected pass=18 fail=0: 3 cases x 2 N x 3 P)"
[ "$fail" -eq 0 ]
