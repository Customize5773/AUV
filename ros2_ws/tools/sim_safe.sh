#!/usr/bin/env bash
# Jalankan simulasi tanpa membuat laptop crash (laptop ini tanpa swap; 19 Des crash saat Gazebo jalan).
#   bash tools/sim_safe.sh bash tools/ros.sh python tools/check_arena.py ...
# - Semua proses (launch, Gazebo, bridge) di satu systemd scope: RAM > SIM_MEM -> hanya simulasi yang dimatikan.
# - nice SIM_NICE (default 10): desktop tetap responsif; SIM_NICE=0 bila simulasi kekurangan CPU (stale_sensors).
# - Penjaga: RAM tersedia laptop < SIM_MINFREE_MB -> hentikan simulasi lebih dulu.
# ponytail: batas tetap; naikkan SIM_MEM bila simulasi sah butuh lebih (lihat "puncak RAM" di akhir).
set -u
MEM=${SIM_MEM:-7G}; MINFREE_MB=${SIM_MINFREE_MB:-2048}
UNIT=sauvc-sim-$$
systemd-run --user --scope --quiet --unit="$UNIT" -p MemoryMax="$MEM" -p MemorySwapMax=0 nice -n "${SIM_NICE:-10}" "$@" &
PID=$!
CG=
while kill -0 "$PID" 2>/dev/null; do
    avail=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
    if (( avail < MINFREE_MB )); then
        echo "sim_safe: RAM tersedia ${avail} MB < ${MINFREE_MB} MB -> simulasi dihentikan" >&2
        systemctl --user kill -s INT "$UNIT.scope"; sleep 10
        systemctl --user stop "$UNIT.scope" 2>/dev/null
        break
    fi
    [[ -z "$CG" ]] && CG=$(systemctl --user show -P ControlGroup "$UNIT.scope" 2>/dev/null)
    [[ -n "$CG" && -r /sys/fs/cgroup$CG/memory.peak ]] && PEAK=$(</sys/fs/cgroup$CG/memory.peak)
    sleep 2
done
wait "$PID"; CODE=$?
[[ -n "${PEAK:-}" ]] && echo "sim_safe: puncak RAM simulasi $((PEAK/1048576)) MB (batas $MEM)" >&2
exit $CODE
