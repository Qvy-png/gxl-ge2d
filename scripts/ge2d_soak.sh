#!/bin/sh
# G6b soak: 30-min continuous op loop on the GE2D m2m node.
# RESULT schema (greppable): SOAK|<epoch>|<boot_id>|<op>|<fps>|<rc>
# Run detached on board: nohup sh ge2d_soak.sh [dev] [minutes] > /tmp/ge2d/soak.out 2>&1 &
DEV=${1:-/dev/video1}
MIN=${2:-30}
OPS="copy rot180 rot90 rot270 hf vf crop down2 up2 nv12 nv12crop"
END=$(( $(date +%s) + MIN * 60 ))
i=0
while [ "$(date +%s)" -lt "$END" ]; do
  for op in $OPS; do
    BID=$(cat /proc/sys/kernel/random/boot_id | cut -c1-8)
    OUT=$(/tmp/ge2d/ge2d_bench "$DEV" "$op" 640 480 100 2 2>&1)
    RC=$?
    FPS=$(echo "$OUT" | awk -F'\t' 'NF==8 {print $6}' | tail -1)
    echo "SOAK|$(date +%s)|$BID|$op|${FPS:-NA}|$RC"
    i=$((i + 1))
  done
done
echo "SOAK|DONE|iterations=$i|end=$(date +%s)"
