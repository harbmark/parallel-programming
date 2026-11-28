#!/usr/bin/env bash
# Part 4 single-VM scaling: strips and blocks, case 1, r 0.2, 500 steps.
# Stops at the first failed or timed-out run. Re-running resumes (skips finished runs).
set -uo pipefail
cd "$(dirname "$0")/../.."
H=$(hostname); OUT=${OUT:-part4/results/scaling_$H.csv}; RAW=${OUT%.csv}.raw
BIN=$HOME/heat-mpi/part4/bin; REPS=${REPS:-3}; PLIST=${PLIST:-"1 2 4"}; NLIST=${NLIST:-"512 2048 8192"}; STEPS=500
MCA="--mca oob_tcp_if_include tailscale0 --mca btl_tcp_if_include tailscale0 --mca btl tcp,self"
mkdir -p part4/results
read -r -p "Laptop plugged in? (y/n): " PLUG
read -r -p "Windows power mode: " MODE
[ -e "$OUT" ] || echo "host,decomp,N,P,repeat,t_total_s,t_comp_s,t_comm_s" > "$OUT"
echo "# session host=$H date=$(date -u +%FT%TZ) steps=$STEPS case=1 r=0.2 plugged_in=$PLUG power_mode=$MODE plist=$PLIST reps=$REPS mca=tcp,self" >> "$OUT"
get() { sed -n "s/.*$1=\([^ ]*\).*/\1/p" <<< "$2"; }
for d in strips blocks; do
  if [ "$d" = strips ]; then EXE=$BIN/heat_mpi_1d; else EXE=$BIN/heat_mpi_2d; fi
  for N in $NLIST; do
    for P in $PLIST; do
      for rep in $(seq 1 "$REPS"); do
        grep -q "^$H,$d,$N,$P,$rep," "$OUT" && continue
        line=$(timeout 600 mpirun -np "$P" $MCA "$EXE" --case 1 --N "$N" --r 0.2 --steps $STEPS --decomp "$d" < /dev/null 2>>"${RAW%.raw}.err" | grep decomp=)
        [ -n "$line" ] || { echo "FAILED or timed out: $d N=$N P=$P rep=$rep (see ${RAW%.raw}.err)"; exit 1; }
        echo "$line" >> "$RAW"
        echo "$H,$d,$N,$P,$rep,$(get t_total "$line"),$(get t_comp "$line"),$(get t_comm "$line")" | tee -a "$OUT"
        sleep 3
      done
    done
  done
done
echo "done: $OUT"
