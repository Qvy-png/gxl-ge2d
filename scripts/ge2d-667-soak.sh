#!/bin/bash
# ge2d-667-soak.sh — long-run stability soak for GE2D at vapb=667MHz (turbo state)
# Run ON the board. Requires: ge2d ko + clk_bump (to_vapb1=2) loaded, watchdog armed.
set -u
END=$(( $(date +%s) + 1800 ))
N=0; FAIL=0
echo "SOAK-START $(date) target=667MHz"
while [ "$(date +%s)" -lt "$END" ]; do
  N=$((N+1))
  # mixed op battery per round
  /tmp/ge2d_fill /dev/video1 1280 800 20 0x00332211 2>/dev/null | grep -q PASS || { FAIL=$((FAIL+1)); echo "ROUND $N: fill FAIL $(date)"; }
  /tmp/ge2d_fill /dev/video1 640 400 20 0x00AABBCC 2>/dev/null | grep -q PASS || { FAIL=$((FAIL+1)); echo "ROUND $N: fill2 FAIL $(date)"; }
  /tmp/ge2d_bench /dev/video1 copy 1280 800 30 2>/dev/null | awk '{if($5+0 < 100) {print "ROUND '"$N"': copy degraded fps="$5}}'
  # liveness + temp
  T=$(awk '{printf "%.0f", $1/1000}' /sys/class/thermal/thermal_zone0/temp 2>/dev/null)
  [ $((N % 10)) -eq 0 ] && echo "round $N ok temp=${T}C $(date +%H:%M)"
done
U=$(uptime -p)
echo "SOAK-END $(date) rounds=$N fails=$FAIL uptime=$U"
dmesg | grep -icE "error|warn|hang" | xargs -I{} echo "dmesg-since-boot error-ish lines: {}"
