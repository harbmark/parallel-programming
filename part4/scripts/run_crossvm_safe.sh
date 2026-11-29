#!/usr/bin/env bash
# Part 4 cross-VM runs over Tailscale. SET=strong or weak. Stops at the first failed run; re-running resumes.
set -uo pipefail
cd "$(dirname "$0")/../.."
SET=${SET:-strong}; REPS=${REPS:-3}; STEPS=${STEPS:-50}; DECOMPS=${DECOMPS:-"strips blocks"}; NLIST=${NLIST:-"512 2048 8192"}
PLIST=${PLIST:-"1 2 4 6"}; MAPS=${MAPS:-"node slot"}; HOSTFILE=docs/hosts_safe; BIN=$HOME/heat-mpi/part4/bin
OUT=${OUT:-part4/results/crossvm_${SET}_steps50_safe.csv}; RAW=${OUT%.csv}.raw; ERR=${OUT%.csv}.err
MCA="--mca oob_tcp_if_include tailscale0 --mca btl_tcp_if_include tailscale0 --mca btl tcp,self --mca mpi_yield_when_idle 1"
path() { case "$(timeout 20 tailscale ping -c 3 "$1" 2>&1 | tail -1)" in *DERP*) echo relay;; *pong*) echo direct;; *) echo down;; esac; }
get() { sed -n "s/.*$1=\([^ ]*\).*/\1/p" <<< "$2"; }
read -r -p "All 3 laptops connected, plugged in, Best performance, VM windows open? (y/n): " OK
[ "$OK" = y ] || { echo "not confirmed, stopping"; exit 1; }
read -r -p "Network (e.g. home Wi-Fi): " NET
mkdir -p part4/results
[ -e "$OUT" ] || echo "set,placement,decomp,N,P,repeat,t_total_s,t_comp_s,t_comm_s,path_mark,path_maroun" > "$OUT"
echo "# session date=$(date -u +%FT%TZ) set=$SET steps=$STEPS r=0.2 network=$NET plist=$PLIST maps=$MAPS reps=$REPS mca=tcp,self" >> "$OUT"
run() {
  local map=$1 d=$2 N=$3 P=$4 rep=$5 exe line pm pr
  if [ "$d" = strips ]; then exe=$BIN/heat_mpi_1d; else exe=$BIN/heat_mpi_2d; fi
  grep -q "^$SET,$map,$d,$N,$P,$rep," "$OUT" && return 0
  if ! line=$(timeout 900 mpirun --hostfile "$HOSTFILE" --nooversubscribe --map-by "$map" $MCA -np "$P" "$exe" --case 1 --N "$N" --r 0.2 --steps $STEPS --decomp "$d" < /dev/null 2>>"$ERR" | grep decomp=); then
    echo "MPI failed or timed out; stopping. See $ERR"; exit 1
  fi
  [ -n "$line" ] || { echo "FAILED or timed out: $SET $map $d N=$N P=$P rep=$rep (see $ERR)"; exit 1; }
  pm=$(path heat-mark); pr=$(path heat-maroun)
  echo "$line" >> "$RAW"
  echo "$SET,$map,$d,$N,$P,$rep,$(get t_total "$line"),$(get t_comp "$line"),$(get t_comm "$line"),$pm,$pr" | tee -a "$OUT"
  sleep 5
}
if [ "$SET" = strong ]; then
  for P in $PLIST; do for map in $MAPS; do
    case "$map:$P" in slot:1) continue;; esac
    for d in $DECOMPS; do for N in $NLIST; do
      for rep in $(seq 1 "$REPS"); do run "$map" "$d" "$N" "$P" "$rep"; done
    done; done
  done; done
else
  for P in ${WPLIST:-1 2 4 6}; do
    N=$(python3 -c "import math,sys; print(round(1024*math.sqrt(int(sys.argv[1]))))" "$P")
    for d in $DECOMPS; do
      for rep in $(seq 1 "$REPS"); do run node "$d" "$N" "$P" "$rep"; done
    done
  done
fi
echo "done: $OUT"
