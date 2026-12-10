#!/usr/bin/env python3
"""ge2d_carry_edge.py — measure effective sampling shift per carry_mode.

Edge source (white x>=32) cropped 4,4,48,36 -> 36x27. Ideal edge in
output space: (32-4)*36/48 = 21.0. Each mode's measured sub-pixel
crossing reveals its effective phase offset vs the sws-center model.
"""
import subprocess, sys, os

BOARD = "192.168.1.136"; DEV = "/dev/video1"; USER = "root"
W, H = 64, 48
SCRATCH = os.path.expanduser("~/.hermes/cache/scratch/ge2d-g4")

def ssh(cmd, t=120):
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                        f"{USER}@{BOARD}", cmd], capture_output=True, text=True, timeout=t)
    return r.returncode, r.stdout + r.stderr

def scp(src, dst):
    return subprocess.run(["scp", "-o", "BatchMode=yes", "-q", src, f"{USER}@{BOARD}:{dst}"],
                          capture_output=True, text=True, timeout=60).returncode

def scp_back(remote, local):
    return subprocess.run(["scp", "-o", "BatchMode=yes", "-q",
                           f"{USER}@{BOARD}:{remote}", local],
                          capture_output=True, text=True, timeout=60).returncode

# edge image: red channel = white for x>=32
if not os.path.exists(f"{SCRATCH}/edge.rgb"):
    img = bytearray()
    for y in range(H):
        for x in range(W):
            img += bytes([255 if x >= 32 else 0, 0, 0, 0xff])
    open(f"{SCRATCH}/edge.rgb", "wb").write(img)
ssh("mkdir -p /tmp/g4c")
scp(f"{SCRATCH}/edge.rgb", "/tmp/g4c/edge.rgb")

OW, OH = 36, 27
IDEAL = (32 - 4) * OW / 48.0   # 21.0
print(f"ideal edge x = {IDEAL}")
for mode in range(7):
    ssh(f"echo {mode} > /sys/module/ge2d/parameters/carry_mode")
    rc, o = ssh(f"/tmp/g4c/ge2d_smoke {DEV} /tmp/g4c/edge.rgb /tmp/g4c/e{mode}.rgb "
                f"{W} {H} crop=4,4,48,36 compose=0,0,{OW},{OH}")
    if rc != 0 or "DONE" not in o:
        print(f"mode{mode}: RUN-FAIL {o[:100]}"); continue
    scp_back(f"/tmp/g4c/e{mode}.rgb", f"{SCRATCH}/edge_m{mode}.rgb")
    data = open(f"{SCRATCH}/edge_m{mode}.rgb", "rb").read()
    # average sub-pixel crossing over rows 4..22
    xs = []
    for y in range(4, 23):
        for x in range(1, OW - 1):
            v0 = data[(y * W + x - 1) * 4]
            v1 = data[(y * W + x) * 4]
            v2 = data[(y * W + x + 1) * 4]
            if v0 < 128 <= v1:
                xs.append(x - 1 + (128 - v0) / max(v1 - v0, 1))
                break
            if v1 < 128 <= v2:
                xs.append(x + (128 - v1) / max(v2 - v1, 1))
                break
    if xs:
        m = sum(xs) / len(xs)
        print(f"mode{mode}: edge crossing {m:.2f} (n={len(xs)}) -> offset {m - IDEAL:+.2f} out-px "
              f"= {(m - IDEAL) * 48 / OW:+.2f} src-px")
    else:
        print(f"mode{mode}: NO TRANSITION FOUND")
