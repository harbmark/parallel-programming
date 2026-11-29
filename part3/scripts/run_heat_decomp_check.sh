#!/usr/bin/env bash
# One program, three decompositions: runs ./heat with --decomp serial, strips and
# blocks for several cases, N and P, and compares every parallel output file with
# the serial one using cmp (bit for bit). Also checks that the serial output of
# ./heat is unchanged against a given reference build (optional first argument).
#
#   bash part3/scripts/run_heat_decomp_check.sh [path/to/reference/heat]
#
# Needs ./heat, ./heat_mpi_1d and ./heat_mpi_2d (make). One VM, P <= 4.
set -u
cd "$(dirname "$0")/../.." || exit 1
LOG=part3/results/heat_decomp_check.log
REF=${1:-}
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0
{
  echo "# part3/scripts/run_heat_decomp_check.sh  $(date -Is)  host=$(hostname)"
  sha256sum heat heat_mpi_1d heat_mpi_2d
  mpirun --version | head -1
} > "$LOG"

if [ -n "$REF" ]; then
  echo "# reference serial build: $REF ($(sha256sum "$REF" | cut -c1-64))" >> "$LOG"
  for c in 1 2 V; do for n in 8 17 65; do for t in "--steps 100" "--T 0.01"; do
    ./heat --case $c --N $n --r 0.2 $t --out "$TMP/a.bin" > /dev/null
    "$REF" --case $c --N $n --r 0.2 $t --out "$TMP/b.bin" > /dev/null
    if cmp -s "$TMP/a.bin" "$TMP/b.bin"; then echo "PASS serial-unchanged case=$c N=$n $t" >> "$LOG"; pass=$((pass+1))
    else echo "FAIL serial-unchanged case=$c N=$n $t" | tee -a "$LOG"; fail=$((fail+1)); fi
  done; done; done
fi

for d in strips blocks 1d 2d; do for c in 1 2 V; do for n in 9 17 65; do for p in 1 2 3 4; do
  ./heat --case $c --N $n --r 0.2 --steps 100 --decomp serial --out "$TMP/s.bin" > /dev/null
  cmd="mpirun --oversubscribe -np $p ./heat --case $c --N $n --r 0.2 --steps 100 --decomp $d --out $TMP/p.bin"
  if $cmd > /dev/null 2>&1 && cmp -s "$TMP/s.bin" "$TMP/p.bin"; then
    echo "PASS decomp=$d case=$c N=$n P=$p" >> "$LOG"; pass=$((pass+1))
  else
    echo "FAIL decomp=$d case=$c N=$n P=$p" | tee -a "$LOG"; fail=$((fail+1))
  fi
done; done; done; done

echo "pass=$pass fail=$fail" | tee -a "$LOG"
echo "(expected fail=0: 144 parallel-vs-serial, plus 18 serial-unchanged if a reference build is given)"
[ "$fail" -eq 0 ]
