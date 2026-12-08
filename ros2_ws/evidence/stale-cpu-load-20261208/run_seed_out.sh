#!/usr/bin/env bash
# Usage: bash run_seed.sh SEED  — one extended drum-4 mission with native+ROS observers.
# nounset only around our own vars; ROS setup.bash is not nounset-safe
seed=${1:?usage: run_seed.sh SEED}; root=$(cd "$(dirname "$0")" && pwd); out="${OUT:-$root/seed$seed}"; ws=$(cd "$root/../.." && pwd)
mkdir -p "$out"; cd "$ws"
export ROS_DOMAIN_ID=$((100 + seed % 100)) IGN_PARTITION="sauvc_stale_$seed"
echo "{\"seed\": $seed}" > "$out/conditions.json"
set -m; bash tools/ros.sh python tools/check_arena.py --edition 2027 --compact --extended \
  --vehicle-model dynamic --pinger-drum 4 --conditions "$out/conditions.json" \
  --output "$out/mission.json" > "$out/run.log" 2>&1 &
m=$!
source /opt/ros/humble/setup.bash
until ign topic -l 2>/dev/null | grep -q /sauvc/dynamics/telemetry; do
  kill -0 $m 2>/dev/null || { echo "mission exited before topics"; break; }; sleep 0.5; done
bash tools/ros.sh python tools/native_transport_probe.py --output "$out/native.jsonl" > "$out/native.log" 2>"$out/native.stderr.log" &
n=$!
bash tools/ros.sh python tools/ros_transport_probe.py --output "$out/ros.jsonl" > "$out/ros.log" 2>&1 &
r=$!
# Stop observers when mission reaches terminal state, before Gazebo shutdown.
while kill -0 $m 2>/dev/null; do
  grep -qE '^(DONE|STOPPED|ABORT)' "$out/run.log" && { sleep 3; break; }; sleep 1; done
kill -INT $n $r 2>/dev/null; wait $n $r
wait $m; echo $? > "$out/mission.exit"
echo "seed $seed exit $(cat "$out/mission.exit") -> $out"
