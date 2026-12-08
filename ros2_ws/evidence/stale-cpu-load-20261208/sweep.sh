#!/usr/bin/env bash
# Usage: bash sweep.sh SEED N1 N2 ... — one loaded mission per burner count, output in sweep/bN-seedS.
seed=$1; shift; root=$(cd "$(dirname "$0")" && pwd); mkdir -p "$root/sweep"
for n in "$@"; do
  pids=(); for i in $(seq $n); do python3 -c 'while True: pass' & pids+=($!); done
  out="$root/sweep/b$n-seed$seed"; uptime > "$root/sweep/b$n-seed$seed.load"
  OUT="$out" bash "$root/run_seed_out.sh" $seed > "$root/sweep/b$n-seed$seed.out" 2>&1
  uptime >> "$root/sweep/b$n-seed$seed.load"; kill ${pids[@]} 2>/dev/null; wait 2>/dev/null; sleep 5
done
echo finished > "$root/sweep/done-$seed"
