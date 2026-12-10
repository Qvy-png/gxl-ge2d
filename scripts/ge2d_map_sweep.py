#!/usr/bin/env python3
"""ge2d_map_sweep.py — sweep nv12_dst_map (and optionally nv12_src_fmt) live
via sysfs (read per job, no reload) to find the DST channel routing that
makes NV12->RGB32 CSC correct on GXLX2."""
import subprocess, sys, os

BOARD = "192.168.1.136"
DEV = "/dev/video1"
W, H = 64, 48
SCRATCH = os.path.expanduser("~/.hermes/cache/scratch/ge2d-g5")

def ssh(cmd, t=60):
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
                        f"root@{BOARD}", cmd], capture_output=True, text=True, timeout=t)
    return r.returncode, r.stdout + r.stderr

def scp_back(remote, local):
    return subprocess.run(["scp", "-o", "BatchMode=yes", "-q",
                           f"root@{BOARD}:{remote}", local],
                          capture_output=True, text=True, timeout=60).returncode

def clamp(v): return 0 if v < 0 else (255 if v > 255 else v)

Y  = [[16 + (x * 219) // (W - 1) ^ (y * 3 % 32) for x in range(W)] for y in range(H)]
Cb = [[16 + (bx * 219) // 31 for bx in range(W // 2)] for by in range(H // 2)]
Cr = [[16 + (by * 219) // (H // 2 - 1) for bx in range(W // 2)] for by in range(H // 2)]

def ref(y, x):
    cb, cr = Cb[y // 2][x // 2], Cr[y // 2][x // 2]
    Yv = Y[y][x]
    R = clamp(round(0x4a8/1024*(Yv-16) + 0x662/1024*(cr-128)))
    G = clamp(round(0x4a8/1024*(Yv-16) - (8192-0x1e6f)/1024*(cb-128) - (8192-0x1cbf)/1024*(cr-128)))
    B = clamp(round(0x4a8/1024*(Yv-16) + 0x811/1024*(cb-128)))
    return R, G, B

def badcount(data):
    bad = 0
    for y in range(H):
        for x in range(W):
            i = (y * W + x) * 4
            R, G, B = ref(y, x)
            hwB, hwG, hwR = data[i], data[i+1], data[i+2]
            if abs(hwR-R) > 3 or abs(hwG-G) > 3 or abs(hwB-B) > 3:
                bad += 1
    return bad

maps = [int(m) for m in sys.argv[1].split(",")] if len(sys.argv) > 1 else range(16)
fmts = [int(m) for m in sys.argv[2].split(",")] if len(sys.argv) > 2 else [None]

for sf in fmts:
    if sf is not None:
        ssh(f"echo {sf} > /sys/module/ge2d/parameters/nv12_src_fmt")
    for m in maps:
        rc, o = ssh(f"echo {m} > /sys/module/ge2d/parameters/nv12_dst_map; "
                    f"timeout 25 /tmp/g5/ge2d_smoke {DEV} /tmp/g5/in.nv12 /tmp/g5/sw.rgb 64 48 infmt=nv12 >/dev/null 2>&1; echo RC=$?")
        if "RC=0" not in o:
            print(f"map={m} fmt={sf}: RUN-FAIL {o[:80]}")
            continue
        scp_back("/tmp/g5/sw.rgb", f"{SCRATCH}/sw.rgb")
        data = open(f"{SCRATCH}/sw.rgb", "rb").read()[:W*H*4]
        b = badcount(data)
        # also show first pixel bytes for pattern insight
        print(f"map={m:2d} fmt={sf}: bad={b:5d}/3072  px0={tuple(data[:4])} px(63,47)={tuple(data[(47*W+63)*4:(47*W+63)*4+4])}")
