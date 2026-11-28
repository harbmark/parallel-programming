#!/usr/bin/env bash
# Part 4 serial baseline: N = 512..8192, 500 steps, 3 repeats, case 1.
set -euo pipefail
cd "$(dirname "$0")/../.."
HEAT=${HEAT:-./heat}
H=$(hostname); OUT=part4/results/baseline_$H.csv
mkdir -p part4/results
[ -e "$OUT" ] && { echo "refusing to overwrite $OUT"; exit 1; }
read -r -p "Laptop plugged in? (y/n): " PLUG
read -r -p "Windows power mode (e.g. best-performance): " MODE
echo "# host=$H date=$(date -u +%FT%TZ) steps=500 case=1 plugged_in=$PLUG power_mode=$MODE load=$(cut -d' ' -f1-3 /proc/loadavg)" > "$OUT"
echo "host,N,steps,repeat,t_total_s,t_comp_s" >> "$OUT"
for N in 512 1024 2048 4096 8192; do
  for rep in $(seq 1 "${REPS:-3}"); do
    line=$(timeout 300 "$HEAT" --case 1 --N "$N" --steps 500 | grep decomp=)
    echo "$line" >> "${OUT%.csv}.raw"
    tt=$(echo "$line" | sed 's/.*t_total=\([^ ]*\).*/\1/')
    tc=$(echo "$line" | sed 's/.*t_comp=\([^ ]*\).*/\1/')
    echo "$H,$N,500,$rep,$tt,$tc" | tee -a "$OUT"
    sleep 5
  done
done
echo "done: $OUT"
