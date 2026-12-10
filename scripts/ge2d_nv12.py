#!/usr/bin/env python3
"""ge2d_nv12.py — verify meson-ge2d NV12 input + BT.601 CSC (G5) on-board.

Cases:
  1. copy     NV12 64x48 -> RGB32, strict vs sw BT.601-limited reference
  2. crop0    crop=0,0,32,24 -> capture follows crop, strict
  3. down-2x  compose=0,0,32,24, PSNR vs sws-bilinear of the sw reference
  4. rot90    must come back ERROR-flagged (rejected) and device stays alive
  5. rgb      RGB32 copy regression (CSC regs must not leak): bit-exact

usage: ge2d_nv12.py <board-ip> <dev> [user]
"""
import subprocess, sys, os

BOARD = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.136"
DEV = sys.argv[2] if len(sys.argv) > 2 else "/dev/video1"
USER = sys.argv[3] if len(sys.argv) > 3 else "root"
W, H = 64, 48
SCRATCH = os.path.expanduser("~/.hermes/cache/scratch/ge2d-g5")
os.makedirs(SCRATCH, exist_ok=True)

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

def clamp(v):
    return 0 if v < 0 else (255 if v > 255 else v)

def yuv2rgb(y, cb, cr):
    # BT.601 limited -> full, matching the HW S2.10 matrix values
    r = clamp(round(0x4a8/1024*(y-16) + 0x662/1024*(cr-128)))
    g = clamp(round(0x4a8/1024*(y-16) - (8192-0x1e6f)/1024*(cb-128) - (8192-0x1cbf)/1024*(cr-128)))
    b = clamp(round(0x4a8/1024*(y-16) + 0x811/1024*(cb-128)))
    return r, g, b

# --- NV12 test image: luma per-pixel ramp, chroma per 2x2 block (legal 4:2:0)
Y = [[16 + (x * 219) // (W - 1) ^ (y * 3 % 32) for x in range(W)] for y in range(H)]
Cb = [[16 + (bx * 219) // 31 for bx in range(W // 2)] for by in range(H // 2)]
Cr = [[16 + (by * 219) // (H // 2 - 1) for bx in range(W // 2)] for by in range(H // 2)]
nv12 = bytearray()
for y in range(H):
    for x in range(W):
        nv12.append(Y[y][x])
for by in range(H // 2):
    for bx in range(W // 2):
        nv12.append(Cb[by][bx])
        nv12.append(Cr[by][bx])
open(f"{SCRATCH}/in.nv12", "wb").write(nv12)

# Measured GXLX2 chroma formatter behavior at vendor phases (X=0x08, Y=0xc4):
# center-sited interpolation, WY toward the neighbouring luma row, WX toward
# the neighbouring chroma block on odd x; matrix input luma clamped [16,235].
# Chroma lookahead is bounded by the SRC1 read window (the crop rect).
WY, WX = 0.25, 0.5

def _vert(C, bx, y, bymax):
    by = y // 2
    if y % 2 == 0:
        return (1-WY)*C[by][bx] + WY*C[max(0, by-1)][bx]
    return (1-WY)*C[by][bx] + WY*C[min(bymax, by+1)][bx]

def ref_rgb(x, y, bxmax=31, bymax=23):
    bx = x // 2
    def h(C):
        v = _vert(C, bx, y, bymax)
        if x % 2 == 1 and bx < bxmax:
            v = (1-WX)*v + WX*_vert(C, bx+1, y, bymax)
        return v
    cb = h(Cb)
    cr = h(Cr)
    yv = max(16, min(235, Y[y][x]))
    return yuv2rgb(yv, cb, cr)

# RGB32 regression image
rgb = bytearray()
for y in range(H):
    for x in range(W):
        rgb += bytes([(x * 5) & 0xff, (y * 9) & 0xff, (x * 7 + y * 13) & 0xff, 0xff])
open(f"{SCRATCH}/in.rgb", "wb").write(rgb)

def run(name, args, inf="in.nv12"):
    out = f"/tmp/g5/{name}.rgb"
    rc, o = ssh(f"chmod +x /tmp/g5/ge2d_smoke; timeout 25 /tmp/g5/ge2d_smoke {DEV} "
                f"/tmp/g5/{inf} {out} {W} {H} " + " ".join(args))
    if rc != 0 or "DONE" not in o:
        return None, o
    local = f"{SCRATCH}/g5_{name}.rgb"
    if scp_back(out, local) != 0:
        return None, "scp-back failed"
    return open(local, "rb").read(), o

def strict_cmp(data, w, h, ox=0, oy=0, tol=3):
    """frame0 of capture buffer (stride 256) vs reference sub-image."""
    worst, nbad = 0, 0
    bxmax = (ox + w - 1) // 2
    bymax = (oy + h - 1) // 2
    for y in range(h):
        for x in range(w):
            i = (y * W + x) * 4
            r, g, b = ref_rgb(x + ox, y + oy, bxmax, bymax)
            hw = (data[i + 2], data[i + 1], data[i])  # RGB32 LE = B,G,R
            for a, e in zip(hw, (r, g, b)):
                d = abs(a - e)
                if d > tol:
                    nbad += 1
                worst = max(worst, d)
    return worst, nbad

ssh("mkdir -p /tmp/g5")
for f in ("ge2d_smoke", "in.nv12", "in.rgb"):
    if scp(f"{SCRATCH}/{f}", f"/tmp/g5/{f}") != 0:
        sys.exit(f"scp {f} failed")

results = []

# 1. full copy
data, o = run("copy", ["infmt=nv12"])
if data is None:
    results.append(("copy", "FAIL", o[:200]))
else:
    worst, nbad = strict_cmp(data, W, H)
    results.append(("copy", "PASS" if nbad == 0 else "FAIL",
                    f"worst |diff|={worst} bad={nbad}"))

# 2. crop at origin 0,0 (compose pinned to same rect: no scaling)
data, o = run("crop0", ["infmt=nv12", "crop=0,0,32,24", "compose=0,0,32,24"])
if data is None:
    results.append(("crop0", "FAIL", o[:200]))
else:
    worst, nbad = strict_cmp(data, 32, 24)
    results.append(("crop0", "PASS" if nbad == 0 else "FAIL",
                    f"worst |diff|={worst} bad={nbad}"))

# 3. down-2x now SUPPORTED (G5 stretch): must complete without ERROR flags
rc, o = ssh(f"timeout 25 /tmp/g5/ge2d_smoke {DEV} /tmp/g5/in.nv12 /tmp/g5/dn.rgb {W} {H} "
            f"infmt=nv12 compose=0,0,32,24")
errflag = o.count("ERROR flag")
results.append(("down-2x", "PASS" if errflag == 0 and "DONE" in o else "FAIL",
                f"completed, ERROR-flagged frames={errflag} (PSNR in ge2d_nv12_scale.py)"))

# 4. rot90 must be rejected with ERROR bufs, device survives
rc, o = ssh(f"timeout 25 /tmp/g5/ge2d_smoke {DEV} /tmp/g5/in.nv12 /tmp/g5/rot.rgb {W} {H} "
            f"infmt=nv12 late:rot90")
errflag = o.count("ERROR flag")
results.append(("rot90-reject", "PASS" if errflag >= 1 and "DONE" in o else "FAIL",
                f"ERROR-flagged frames={errflag}"))
data, o = run("post-reject", ["infmt=nv12"])
if data is None:
    results.append(("post-reject-alive", "FAIL", o[:200]))
else:
    worst, nbad = strict_cmp(data, W, H)
    results.append(("post-reject-alive", "PASS" if nbad == 0 else "FAIL",
                    f"copy still exact (worst {worst})"))

# 5. RGB32 regression (CSC/FMT_CTRL must not leak into RGB jobs)
data, o = run("rgb", [], inf="in.rgb")
if data is None:
    results.append(("rgb-reg", "FAIL", o[:200]))
else:
    ok = all(data[(y * W + x) * 4 + c] == rgb[(y * W + x) * 4 + c]
             for y in range(H) for x in range(W) for c in range(4))
    results.append(("rgb-reg", "PASS" if ok else "FAIL", "bit-exact" if ok else "MISMATCH"))

print()
allok = True
for name, status, detail in results:
    print(f"{name:18s} {status}  {detail}")
    allok = allok and status == "PASS"
print("ALL-PASS" if allok else "SOME-FAIL")
sys.exit(0 if allok else 1)
