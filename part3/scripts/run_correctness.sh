#!/usr/bin/env bash
# Part 3 correctness: serial vs blocks (and strips vs blocks), bit-for-bit (cmp), on ONE VM.
# Run from anywhere:  bash part3/scripts/run_correctness.sh
# Needs ./heat, ./heat_mpi_1d and ./heat_mpi_2d built with:  make   (CXXFLAGS has -ffp-contract=off)
set -u
cd "$(dirname "$0")/../.." || exit 1
mkdir -p part3/results
LOG=part3/results/mpi_blocks_correctness.log
STEPS=100
TVAL=0.01
R=0.2
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0

{
  echo "# part3/scripts/run_correctness.sh  $(date -Is)  host=$(hostname)"
  sha256sum heat heat_mpi_1d heat_mpi_2d
  sha256sum src/heat_mpi_2d.cpp
  mpirun --version | head -1
  echo "# r=$R  steps=$STEPS  T-mode T=$TVAL"
} > "$LOG"

# precheck: the serial program must accept our options
./heat --case 2 --N 8 --r "$R" --steps 5 --decomp serial --out "$TMP/probe.bin" > /dev/null 2>&1 \
  || { echo "SERIAL PRECHECK FAILED: ./heat --case 2 --N 8 --r $R --steps 5 --decomp serial --out FILE" | tee -a "$LOG"; exit 1; }

serial_file() {  # serial_file <case> <N> <mode>  -> prints path, creating it once
  local c=$1 n=$2 mode=$3 opt
  if [ "$mode" = "T" ]; then opt="--T $TVAL"; else opt="--steps $STEPS"; fi
  local ser="$TMP/serial_${c}_${n}_${mode}.bin"
  if [ ! -f "$ser" ]; then
    ./heat --case "$c" --N "$n" --r "$R" $opt --decomp serial --out "$ser" > /dev/null 2>&1 || return 1
  fi
  echo "$ser"
}

check() {  # check <case> <N> <P> <mode: steps|T>   blocks vs serial
  local c=$1 n=$2 p=$3 mode=$4 opt
  if [ "$mode" = "T" ]; then opt="--T $TVAL"; else opt="--steps $STEPS"; fi
  local ser par="$TMP/par.bin"
  ser=$(serial_file "$c" "$n" "$mode") \
    || { echo "FAIL serial run: case=$c N=$n mode=$mode" | tee -a "$LOG"; fail=$((fail+1)); return; }
  rm -f "$par"
  local cmd="mpirun --oversubscribe -np $p ./heat_mpi_2d --case $c --N $n --r $R $opt --decomp blocks --out $par"
  if $cmd > /dev/null 2>&1 && cmp -s "$ser" "$par"; then
    echo "PASS case=$c N=$n P=$p mode=$mode  ($cmd)" >> "$LOG"; pass=$((pass+1))
  else
    echo "FAIL case=$c N=$n P=$p mode=$mode  ($cmd)" | tee -a "$LOG"; fail=$((fail+1))
  fi
}

check_vs_strips() {  # check_vs_strips <case> <N> <P>   blocks vs strips, same P
  local c=$1 n=$2 p=$3
  local a="$TMP/strips.bin" b="$TMP/blocks.bin"
  rm -f "$a" "$b"
  local c1="mpirun --oversubscribe -np $p ./heat_mpi_1d --case $c --N $n --r $R --steps $STEPS --decomp strips --out $a"
  local c2="mpirun --oversubscribe -np $p ./heat_mpi_2d --case $c --N $n --r $R --steps $STEPS --decomp blocks --out $b"
  if $c1 > /dev/null 2>&1 && $c2 > /dev/null 2>&1 && cmp -s "$a" "$b"; then
    echo "PASS strips-vs-blocks case=$c N=$n P=$p" >> "$LOG"; pass=$((pass+1))
  else
    echo "FAIL strips-vs-blocks case=$c N=$n P=$p" | tee -a "$LOG"; fail=$((fail+1))
  fi
}

# One VM has 4 vCPUs: P stays <= 4 here (oversubscribing froze the VM). P = 6, 8 (3x2, 4x2 grids) run in the cross-VM script.
# Main grid: 3 cases x 4 N x 4 P = 48   (P = 1,2,3 are strip-like grids; P = 4 is a real 2x2 grid)
for c in 1 2 V; do for n in 8 9 17 65; do for p in 1 2 3 4; do check "$c" "$n" "$p" steps; done; done; done

# Edge cases (tiny N, blocks of a single node, uneven splits in both directions): 8 pairs x 3 cases = 24
for pair in "2 1" "3 4" "4 3" "4 4" "5 4" "10 3" "10 4" "12 4"; do
  set -- $pair
  for c in 1 2 V; do check "$c" "$1" "$2" steps; done
done

# --T mode (dt and step count derived from T): 2 cases x 2 N x 2 P = 8
for c in 2 V; do for n in 16 17; do for p in 3 4; do check "$c" "$n" "$p" T; done; done; done

# Blocks must equal strips for the same P: 3 cases x 2 N x 2 P = 12
for c in 1 2 V; do for n in 17 65; do for p in 2 4; do check_vs_strips "$c" "$n" "$p"; done; done; done

# Must be rejected: too many ranks. N=2 has 1 interior node, P=2 gives a 2x1 grid (2 > 1)
if mpirun --oversubscribe -np 2 ./heat_mpi_2d --case 2 --N 2 --steps 5 --decomp blocks > /dev/null 2>&1; then
  echo "FAIL reject-test: N=2 P=2 was accepted" | tee -a "$LOG"; fail=$((fail+1))
else
  echo "PASS reject-test: N=2 P=2 refused" >> "$LOG"; pass=$((pass+1))
fi

# Must be rejected: unstable r (> 0.25)
if mpirun --oversubscribe -np 2 ./heat_mpi_2d --case 2 --N 16 --r 0.3 --steps 5 --decomp blocks > /dev/null 2>&1; then
  echo "FAIL reject-test: r=0.3 was accepted" | tee -a "$LOG"; fail=$((fail+1))
else
  echo "PASS reject-test: r=0.3 refused" >> "$LOG"; pass=$((pass+1))
fi

echo "pass=$pass fail=$fail" | tee -a "$LOG"
echo "(expected pass=94 fail=0: 48 + 24 + 8 blocks-vs-serial, 12 strips-vs-blocks, 2 reject tests)"
[ "$fail" -eq 0 ]
