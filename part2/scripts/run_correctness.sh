#!/usr/bin/env bash
# Part 2 correctness: serial vs strips, bit-for-bit (cmp), on ONE VM.
# Run from anywhere:  bash part2/scripts/run_correctness.sh
# Needs ./heat and ./heat_mpi_1d built with:  make   (CXXFLAGS has -ffp-contract=off)
set -u
cd "$(dirname "$0")/../.." || exit 1
LOG=part2/results/mpi_strips_correctness_final.log
STEPS=100
TVAL=0.01
R=0.2
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0

{
  echo "# run_correctness.sh  $(date -Is)  host=$(hostname)"
  sha256sum heat heat_mpi_1d
  sha256sum src/heat_mpi_1d.cpp
  mpirun --version | head -1
  echo "# r=$R  steps=$STEPS  T-mode T=$TVAL"
} > "$LOG"

# precheck: the serial program must accept our options
./heat --case 2 --N 8 --r "$R" --steps 5 --decomp serial --out "$TMP/probe.bin" > /dev/null 2>&1 \
  || { echo "SERIAL PRECHECK FAILED: ./heat --case 2 --N 8 --r $R --steps 5 --decomp serial --out FILE" | tee -a "$LOG"; exit 1; }

check() {  # check <case> <N> <P> <mode: steps|T>
  local c=$1 n=$2 p=$3 mode=$4 opt
  if [ "$mode" = "T" ]; then opt="--T $TVAL"; else opt="--steps $STEPS"; fi
  local ser="$TMP/serial_${c}_${n}_${mode}.bin" par="$TMP/par.bin"
  if [ ! -f "$ser" ]; then
    ./heat --case "$c" --N "$n" --r "$R" $opt --decomp serial --out "$ser" > /dev/null 2>&1 \
      || { echo "FAIL serial run: ./heat --case $c --N $n --r $R $opt --decomp serial" | tee -a "$LOG"; fail=$((fail+1)); return; }
  fi
  rm -f "$par"
  local cmd="mpirun --oversubscribe -np $p ./heat_mpi_1d --case $c --N $n --r $R $opt --decomp strips --out $par"
  if $cmd > /dev/null 2>&1 && cmp -s "$ser" "$par"; then
    echo "PASS case=$c N=$n P=$p mode=$mode  ($cmd)" >> "$LOG"; pass=$((pass+1))
  else
    echo "FAIL case=$c N=$n P=$p mode=$mode  ($cmd)" | tee -a "$LOG"; fail=$((fail+1))
  fi
}

# Main grid: 3 cases x 4 N x 4 P = 48
for c in 1 2 V; do for n in 8 9 17 65; do for p in 1 2 3 4; do check "$c" "$n" "$p" steps; done; done; done

# Edge cases (tiny N, P = N-1, uneven splits): 8 pairs x 3 cases = 24
for pair in "2 1" "4 3" "5 4" "10 2" "10 4" "12 2" "12 3" "12 4"; do
  set -- $pair
  for c in 1 2 V; do check "$c" "$1" "$2" steps; done
done

# --T mode (dt and step count derived from T): 2 cases x 2 N x 2 P = 8
for c in 2 V; do for n in 16 17; do for p in 1 3; do check "$c" "$n" "$p" T; done; done; done

# Must be rejected: P > N-1  (N=4 has 3 interior rows, P=4)
if mpirun --oversubscribe -np 4 ./heat_mpi_1d --case 2 --N 4 --steps 5 --decomp strips > /dev/null 2>&1; then
  echo "FAIL reject-test: N=4 P=4 was accepted" | tee -a "$LOG"; fail=$((fail+1))
else
  echo "PASS reject-test: N=4 P=4 refused" >> "$LOG"; pass=$((pass+1))
fi

# Must be rejected: unstable r (> 0.25)
if mpirun --oversubscribe -np 2 ./heat_mpi_1d --case 2 --N 16 --r 0.3 --steps 5 --decomp strips > /dev/null 2>&1; then
  echo "FAIL reject-test: r=0.3 was accepted" | tee -a "$LOG"; fail=$((fail+1))
else
  echo "PASS reject-test: r=0.3 refused" >> "$LOG"; pass=$((pass+1))
fi

echo "pass=$pass fail=$fail" | tee -a "$LOG"
echo "(expected pass=82 fail=0: 72 step-mode + 8 T-mode comparisons + 2 reject tests)"
[ "$fail" -eq 0 ]
