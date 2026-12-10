#!/usr/bin/env python3
"""ge2d_crop.py — verify meson-ge2d CROP/COMPOSE translation + late-ROTATE
stride fix (G3c) against V4L2 spec semantics on-board.

Runs the ge2d_smoke_g3c harness (crop=/compose=/late: args) and byte-compares
frame 0 against the software reference for each case.

usage: ge2d_crop.py <board-ip> <dev> [user]
"""
import subprocess, sys, os

BOARD = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.136"
DEV = sys.argv[2] if len(sys.argv) > 2 else "/dev/video1"
USER = sys.argv[3] if len(sys.argv) > 3 else "root"
W, H = 64, 48
SCRATCH = os.path.expanduser("~/.hermes/cache/scratch/ge2d-g3b")

def ssh(cmd):
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                        f"{USER}@{BOARD}", cmd], capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr

def scp(src, dst):
    return subprocess.run(["scp", "-o", "BatchMode=yes", "-q", src, f"{USER}@{BOARD}:{dst}"],
                          capture_output=True, text=True, timeout=60).returncode

def scp_back(remote, local):
    return subprocess.run(["scp", "-o", "BatchMode=yes", "-q",
                           f"{USER}@{BOARD}:{remote}", local],
                          capture_output=True, text=True, timeout=60).returncode

img = bytearray()
for y in range(H):
    for x in range(W):
        img += bytes([x & 0xff, y & 0xff, (x * 7 + y * 13) & 0xff, 0xff])
open(f"{SCRATCH}/in.rgb", "wb").write(img)

def px(src, w, x, y):
    i = (y * w + x) * 4
    return bytes(src[i:i + 4])

def srcpx(x, y):
    return px(img, W, x, y)

# case: name, harness args, out w/h/stride, fn(x,y)->expected pixel or None=must-be-zero
CASES = [
    ("copy",         [], W, H, W * 4, lambda x, y: srcpx(x, y)),
    ("crop->0,0",    ["crop=8,12,32,24", "compose=0,0,32,24"], W, H, W * 4,
     lambda x, y: srcpx(x + 8, y + 12) if x < 32 and y < 24 else None),
    ("crop->16,20",  ["crop=8,12,32,24", "compose=16,20,32,24"], W, H, W * 4,
     lambda x, y: srcpx(x - 8, y - 8) if 16 <= x < 48 and 20 <= y < 44 else None),
    ("late-rot90",   ["late:rot90"], H, W, 256, lambda x, y: srcpx(y, H - 1 - x)),
    ("late-rot270",  ["late:rot270"], H, W, 256, lambda x, y: srcpx(W - 1 - y, x)),
]

ssh("mkdir -p /tmp/g3b")
for f in ("ge2d_smoke_g3c", "in.rgb"):
    if scp(f"{SCRATCH}/{f}", f"/tmp/g3b/{f}") != 0:
        sys.exit(f"scp {f} failed")

fails = 0
for name, args, wo, ho, stride, fn in CASES:
    out = f"/tmp/g3b/g3c_{name.replace(' ','_').replace(',','_').replace('>','_')}.rgb"
    rc, o = ssh(f"chmod +x /tmp/g3b/ge2d_smoke_g3c; /tmp/g3b/ge2d_smoke_g3c {DEV} "
                f"/tmp/g3b/in.rgb {out} {W} {H} " + " ".join(args))
    if rc != 0 or "DONE" not in o:
        print(f"{name:12s} RUN-FAIL rc={rc}: {o.strip()[:200]}")
        fails += 1
        continue
    local = f"{SCRATCH}/g3c_{abs(hash(name))}.rgb"
    if scp_back(out, local) != 0:
        print(f"{name:12s} SCP-BACK FAIL")
        fails += 1
        continue
    got = open(local, "rb").read()
    bad = 0
    first = None
    for y in range(ho):
        for x in range(wo):
            exp = fn(x, y)
            g = px(got, stride // 4, x, y)
            ok = (g == b"\x00\x00\x00\x00") if exp is None else (g == exp)
            if not ok:
                bad += 1
                if first is None:
                    first = (x, y, g.hex(), (exp or b"ZERO").hex())
    print(f"{name:12s} out {wo}x{ho} stride {stride}: {'PASS' if bad == 0 else f'FAIL ({bad}, first {first})'}")
    if bad:
        fails += 1

print("ALL-PASS" if fails == 0 else f"{fails} CASE(S) FAILED")
sys.exit(1 if fails else 0)
