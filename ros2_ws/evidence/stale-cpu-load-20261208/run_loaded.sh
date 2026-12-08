#!/usr/bin/env bash
# Usage: bash run_loaded.sh SEED BURNERS — run_seed.sh while BURNERS busy-loop processes compete for CPU.
seed=${1:?}; n=${2:?}; root=$(cd "$(dirname "$0")" && pwd)
pids=(); for i in $(seq $n); do python3 -c 'while True: pass' & pids+=($!); done
echo "load: $n burners on $(nproc) cores" > "$root/load-$seed.txt"; uptime >> "$root/load-$seed.txt"
trap 'kill ${pids[@]} 2>/dev/null' EXIT
bash "$root/run_seed.sh" $seed; uptime >> "$root/load-$seed.txt"
