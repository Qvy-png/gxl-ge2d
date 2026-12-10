#!/bin/bash
# G6b S-matrix: boot -> insmod -> smoke cycle (rmmod EBUSY => reload requires reboot)
# usage: sm-matrix.sh <cycle-num>   (one cycle per invocation; RESULT lines greppable)
B=root@192.168.1.136
S=~/.hermes/cache/scratch/ge2d-g5f
CY=$1
KMD5=$(md5sum $S/ge2d.ko | cut -d' ' -f1)

PRE=$(ssh -o BatchMode=yes $B 'cat /proc/sys/kernel/random/boot_id' 2>/dev/null)
ssh -o BatchMode=yes $B 'sync; shutdown -r now' 2>/dev/null
sleep 30
OK=0
for i in $(seq 1 28); do
  sleep 10
  BID=$(timeout 10 ssh -o BatchMode=yes -o ConnectTimeout=5 $B 'cat /proc/sys/kernel/random/boot_id' 2>/dev/null)
  [ -n "$BID" ] && { OK=1; break; }
done
if [ $OK -ne 1 ]; then echo "SMATRIX|$CY|NA|FAIL:no-ssh-after-310s"; exit 1; fi
if [ "$BID" = "$PRE" ]; then echo "SMATRIX|$CY|$BID|FAIL:same-boot-id(no reboot?)"; exit 1; fi
UP=$(timeout 10 ssh -o BatchMode=yes $B 'cut -d. -f1 /proc/uptime' 2>/dev/null)

ssh -o BatchMode=yes $B 'mkdir -p /tmp/ge2d' 2>/dev/null
scp -q -o BatchMode=yes $S/ge2d.ko $S/ge2d_smoke $S/in.rgb $B:/tmp/ge2d/ 2>/dev/null
REMMD5=$(timeout 10 ssh -o BatchMode=yes $B 'md5sum /tmp/ge2d/ge2d.ko | cut -d" " -f1' 2>/dev/null)
if [ "$REMMD5" != "$KMD5" ]; then echo "SMATRIX|$CY|$BID|FAIL:ko-md5-mismatch($REMMD5)"; exit 1; fi

INS=$(timeout 15 ssh -o BatchMode=yes $B 'insmod /tmp/ge2d/ge2d.ko 2>&1; echo RC=$?' 2>/dev/null)
case "$INS" in *"RC=0"*) ;; *) echo "SMATRIX|$CY|$BID|FAIL:insmod: $INS"; exit 1;; esac
DEV=$(timeout 15 ssh -o BatchMode=yes $B 'for v in /dev/video*; do v4l2-ctl -d $v --info 2>/dev/null | grep -q ge2d && echo $v && break; done' 2>/dev/null)
[ -z "$DEV" ] && { echo "SMATRIX|$CY|$BID|FAIL:no-ge2d-video-node"; exit 1; }

OUT=$(timeout 30 ssh -o BatchMode=yes $B "cd /tmp/ge2d && ./ge2d_smoke $DEV in.rgb out.rgb 64 64 2>&1; echo RC=\$?" 2>/dev/null)
case "$OUT" in *"DONE"*"RC=0"*) ;; *) echo "SMATRIX|$CY|$BID|FAIL:smoke: $(echo "$OUT" | tail -2 | tr '\n' ' ')"; exit 1;; esac
# compare only the W*H*4 frame region (out.rgb carries the padded capture buffer)
M1=$(timeout 10 ssh -o BatchMode=yes $B 'head -c 16384 /tmp/ge2d/out.rgb | md5sum | cut -d" " -f1; md5sum /tmp/ge2d/in.rgb | cut -d" " -f1' 2>/dev/null)
A=$(echo $M1 | awk '{print $1}'); Bm=$(echo $M1 | awk '{print $2}')
if [ "$A" = "$Bm" ]; then
  echo "SMATRIX|$CY|$BID|PASS uptime=${UP}s dev=$DEV bitexact=1"
else
  echo "SMATRIX|$CY|$BID|FAIL:not-bit-exact($A/$Bm)"
fi
