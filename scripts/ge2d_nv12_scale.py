#!/usr/bin/env python3
"""ge2d_nv12_scale.py — verify NV12 input + polyphase scaling (G5 stretch).

Pipeline model: the chroma formatter expands 4:2:0 upstream of the
polyphase scaler, so the reference is: full-size HW-copy reference
(the measured-accurate ref_rgb model from ge2d_nv12.py) bilinearly
resampled with the sws center convention. PSNR >= 30 dB expected
(RGB-only scaling measured 37.7 dB at down-2x; chroma interpolation
adds small error).

Cases:
  1. down-2x   compose=0,0,32,24  -> PSNR vs sws(ref_full)
  2. up-2x     crop=0,0,32,24     -> PSNR vs sws(ref_crop)
  3. crop+down crop=8,6,32,24 compose=0,0,16,12 -> PSNR
  4. rot90     still rejected (xy_swap guard), device alive
  5. rgb-reg   RGB32 copy bit-exact (no formatter leak)
  6. nv12copy  NV12 copy still strict PASS (regression)

usage: ge2d_nv12_scale.py <board-ip> <dev> [user]
"""
import subprocess, sys, os, math

BOARD = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.136"
DEV = sys.argv[2] if len(sys.argv) > 2 else "/dev/video1"
USER = sys.argv[3] if len(sys.argv) > 3 else "root"
W, H = 64, 48
SCRATCH = os.path.expanduser("~/.hermes/cache/scratch/ge2d-nv12sc")
os.makedirs(SCRATCH, exist_ok=True)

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

def clamp(v):
    return 0 if v < 0 else (255 if v > 255 else v)

def yuv2rgb(y, cb, cr):
    r = clamp(round(0x4a8/1024*(y-16) + 0x662/1024*(cr-128)))
    g = clamp(round(0x4a8/1024*(y-16) - (8192-0x1e6f)/1024*(cb-128) - (8192-0x1cbf)/1024*(cr-128)))
    b = clamp(round(0x4a8/1024*(y-16) + 0x811/1024*(cb-128)))
    return r, g, b

# --- same NV12 image + measured chroma model as ge2d_nv12.py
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

rgb = bytearray()
for y in range(H):
    for x in range(W):
        rgb += bytes([(x * 5) & 0xff, (y * 9) & 0xff, (x * 7 + y * 13) & 0xff, 0xff])
open(f"{SCRATCH}/in.rgb", "wb").write(rgb)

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

# full-size reference frame (model of the verified HW copy output)
REF = [[ref_rgb(x, y) for x in range(W)] for y in range(H)]

def sample_ref(sx, sy):
    """bilinear sample of REF at center-convention coords, edge-clamped."""
    sx = max(0.0, min(W - 1.0, sx)); sy = max(0.0, min(H - 1.0, sy))
    x0, y0 = int(math.floor(sx)), int(math.floor(sy))
    x1, y1 = min(x0 + 1, W - 1), min(y0 + 1, H - 1)
    fx, fy = sx - x0, sy - y0
    out = []
    for c in range(3):
        v = (REF[y0][x0][c]*(1-fx)*(1-fy) + REF[y0][x1][c]*fx*(1-fy) +
             REF[y1][x0][c]*(1-fx)*fy + REF[y1][x1][c]*fx*fy)
        out.append(v)
    return out

def run(name, args, inf="in.nv12", w=W, h=H):
    out = f"/tmp/g5/{name}.rgb"
    rc, o = ssh(f"chmod +x /tmp/g5/ge2d_smoke; timeout 25 /tmp/g5/ge2d_smoke {DEV} "
                f"/tmp/g5/{inf} {out} {w} {h} " + " ".join(args))
    if rc != 0 or "DONE" not in o:
        return None, o
    local = f"{SCRATCH}/nvs_{name}.rgb"
    if scp_back(out, local) != 0:
        return None, "scp-back failed"
    return open(local, "rb").read(), o

def depth_check(data, ow, oh, stride=W):
    """last row of the scaled region must contain nonzero luma (stall tell)."""
    for y in range(oh - 1, -1, -1):
        row = data[y*stride*4:(y*stride+ow)*4]
        if any(row):
            return y + 1
    return 0

def psnr_case(name, args, ow, oh, mapper):
    data, o = run(name, args)
    if data is None:
        return (name, "FAIL", o[:200])
    d = depth_check(data, ow, oh)
    if d < oh:
        return (name, "FAIL", f"depth {d}/{oh} — truncated (stall?)")
    se = 0.0
    worst = 0
    for y in range(oh):
        for x in range(ow):
            sx, sy = mapper(x, y)
            er, eg, eb = sample_ref(sx, sy)
            i = (y * W + x) * 4
            for a, e in ((data[i+2], er), (data[i+1], eg), (data[i], eb)):
                dd = a - e
                se += dd * dd
                worst = max(worst, abs(round(dd)))
    mse = se / (ow * oh * 3)
    p = 99.0 if mse == 0 else 10 * math.log10(255 * 255 / mse)
    status = "PASS" if p >= 30.0 else "FAIL"
    return (name, status, f"PSNR {p:.1f} dB (worst px {worst})")

ssh("mkdir -p /tmp/g5")
for f in ("ge2d_smoke", "in.nv12", "in.rgb"):
    if scp(f"{SCRATCH}/{f}", f"/tmp/g5/{f}") != 0:
        sys.exit(f"scp {f} failed")

results = []

# 0. NV12 copy regression first (device sanity baseline)
data, o = run("copy", ["infmt=nv12"])
if data is None:
    results.append(("nv12-copy", "FAIL", o[:200]))
else:
    nbad = worst = 0
    for y in range(H):
        for x in range(W):
            i = (y * W + x) * 4
            r, g, b = REF[y][x]
            for a, e in ((data[i+2], r), (data[i+1], g), (data[i], b)):
                nbad += abs(a - e) > 3
                worst = max(worst, abs(a - e))
    results.append(("nv12-copy", "PASS" if nbad == 0 else "FAIL",
                    f"worst={worst} bad={nbad}"))

# 1. down-2x: out(x,y) <- src(2x+0.5, 2y+0.5)
results.append(psnr_case("down-2x", ["infmt=nv12", "compose=0,0,32,24"],
                         32, 24, lambda x, y: (2*x + 0.5, 2*y + 0.5)))

# 2. up-2x: crop 32x24 -> capture 64x48: out(x,y) <- src(0.5x - 0.25, 0.5y - 0.25)
results.append(psnr_case("up-2x", ["infmt=nv12", "crop=0,0,32,24"],
                         64, 48, lambda x, y: (0.5*x - 0.25, 0.5*y - 0.25)))

# 3. crop + down-2x: crop=8,6,32,24 -> compose 16x12
results.append(psnr_case("crop+down-2x",
                         ["infmt=nv12", "crop=8,6,32,24", "compose=0,0,16,12"],
                         16, 12, lambda x, y: (8 + 2*x + 0.5, 6 + 2*y + 0.5)))

# 4. rot90 still rejected, device alive afterwards
rc, o = ssh(f"timeout 25 /tmp/g5/ge2d_smoke {DEV} /tmp/g5/in.nv12 /tmp/g5/rot.rgb {W} {H} "
            f"infmt=nv12 late:rot90")
errflag = o.count("ERROR flag")
results.append(("rot90-reject", "PASS" if errflag >= 1 and "DONE" in o else "FAIL",
                f"ERROR-flagged frames={errflag}"))
data, o = run("post-reject", ["infmt=nv12"])
if data is None:
    results.append(("post-reject-alive", "FAIL", o[:200]))
else:
    ok = all(abs(data[(y*W+x)*4+c] - REF[y][x][2-c]) <= 3
             for y in range(H) for x in range(W) for c in range(3))
    results.append(("post-reject-alive", "PASS" if ok else "FAIL",
                    "copy still exact" if ok else "MISMATCH"))

# 5. RGB32 regression (formatter/scaler regs must not leak into RGB jobs)
data, o = run("rgb", [], inf="in.rgb")
if data is None:
    results.append(("rgb-reg", "FAIL", o[:200]))
else:
    ok = all(data[(y*W+x)*4+c] == rgb[(y*W+x)*4+c]
             for y in range(H) for x in range(W) for c in range(4))
    results.append(("rgb-reg", "PASS" if ok else "FAIL", "bit-exact" if ok else "MISMATCH"))

print()
allok = True
for name, status, detail in results:
    print(f"{name:16s} {status}  {detail}")
    allok = allok and status == "PASS"
print("ALL-PASS" if allok else "SOME-FAIL")
sys.exit(0 if allok else 1)
