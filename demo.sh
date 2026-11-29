#!/usr/bin/env bash
# Live demo: Cases 1 and 2 across the three VMs, checked against the serial
# program, then shown as heat maps.
#
#   ./demo.sh [N] [P] [DECOMP] [T]      defaults: 64 3 blocks 0.01
#   ./demo.sh 64 6 strips               change P / decomposition
#   STEPS=200 ./demo.sh 256 3 blocks    large N: fixed step count instead of T
#
# Run it from the desktop terminal of the launching VM so the heat map window
# can open (over SSH the PNG is saved and its path printed).
set -euo pipefail
cd "$(dirname "$0")"

N=${1:-64}; P=${2:-3}; DECOMP=${3:-blocks}; T=${4:-0.01}
HOSTS=docs/hosts_safe
BIN=./heat_mpi_2d; [ "$DECOMP" = strips ] && BIN=./heat_mpi_1d
if [ -n "${STEPS:-}" ]; then TIME="--steps $STEPS"; else TIME="--T $T"; fi
MPI="mpirun --hostfile $HOSTS -np $P --map-by node --mca btl tcp,self --mca btl_tcp_if_include tailscale0"
OUT=/tmp/demo; mkdir -p $OUT

echo "== Where the $P ranks run (one per VM first, then round-robin)"
$MPI hostname | sort | uniq -c
echo

for CASE in 1 2; do
  echo "== Case $CASE: N=$N P=$P $DECOMP $TIME"
  $MPI $BIN --case $CASE --N $N --r 0.2 $TIME --decomp $DECOMP --out $OUT/case${CASE}_mpi.bin
  ./heat --case $CASE --N $N --r 0.2 $TIME --decomp serial --out $OUT/case${CASE}_serial.bin > /dev/null
  if cmp -s $OUT/case${CASE}_mpi.bin $OUT/case${CASE}_serial.bin; then
    echo "   -> bit-identical to the serial program (cmp)"
  else
    echo "   -> DIFFERS from serial"
  fi
  echo
done

PNG=$OUT/heatmap_N${N}_P${P}_${DECOMP}.png
python3 part1/scripts/plot_field.py $OUT/case1_mpi.bin $OUT/case2_mpi.bin --save $PNG
if [ -n "${DISPLAY:-}" ]; then xdg-open $PNG >/dev/null 2>&1 & fi
echo "Heat map: $PNG"
