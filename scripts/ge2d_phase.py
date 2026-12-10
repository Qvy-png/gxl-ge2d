#!/usr/bin/env python3
"""ge2d_phase.py — G4b: calibrate the GE2D polyphase start-phase convention.

Sweeps /sys/module/ge2d/parameters/{h,v}phase_adj (1/64 polyphase-input px,
read per job — no module reload needed) and measures, per value:
  * sub-pixel position of a sharp edge after 2x downscale (interpolated
    50%-crossing of the step response)
  * PSNR of a ramp downscale vs swscale-bilinear reference
Then re-checks the winning offset at other ratios (1.5x down, 2x up) to
decide whether the convention offset is constant in src px.

usage: ge2d_phase.py <board-ip> <dev> [user]
"""
import subprocess, sys, os, math

BOARD = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.136"
DEV = sys.argv[2] if len(sys.argv) > 2 else "/dev/video1"
USER = sys.argv[3] if len(sys.argv) > 3 else "root"
W, H = 64, 48
SCRATCH = os.path.expanduser("~/.hermes/cache/scratch/ge2d-g4b")
os.makedirs(SCRATCH, exist_ok=True)

def ssh(cmd, t=60):
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                            f"{USER}@{BOARD}", cmd], capture_output=True, text=True, timeout=t)
        return r.returncode, r.stdout + r.stderr
    except Exception as e:
        return 255, str(e)

def scp(src, dst):
    return subprocess.run(["scp", "-o", "BatchMode=yes", "-q", src, f"{USER}@{BOARD}:{dst}"],
                          capture_output=True, text=True, timeout=60).returncode

def scp_back(remote, local):
    return subprocess.run(["scp", "-o", "BatchMode=yes", "-q",
                           f"{USER}@{BOARD}:{remote}", local],
                          capture_output=True, text=True, timeout=60).returncode

CUR_ADJ = (0, 0)
def set_adj(h, v):
    global CUR_ADJ
    CUR_ADJ = (h, v)
    cmd = (f"echo {h} > /sys/module/ge2d/parameters/hphase_adj; "
           f"echo {v} > /sys/module/ge2d/parameters/vphase_adj")
    rc, o = ssh(cmd)
    if rc != 0 and restage():
        rc, o = ssh(cmd)
    assert rc == 0, f"sysfs write failed: {o}"

def restage():
    """re-scp + insmod after a board reboot (ko lives in tmpfs)"""
    ssh("mkdir -p /tmp/g4b")
    for f in ("ge2d-g4b.ko", "ge2d_smoke", "edge.rgb", "ramp.rgb"):
        scp(f"{SCRATCH}/{f}", f"/tmp/g4b/{f}")
    rc, o = ssh("ls /dev/video1 2>/dev/null || (insmod /tmp/g4b/ge2d-g4b.ko && sleep 1 && ls /dev/video1)")
    return DEV in o

def _safe(fn, *a, **k):
    try:
        return fn(*a, **k)
    except Exception:
        return 255

def run(img, wout, hout, tag):
    out = f"/tmp/g4b/o.rgb"
    rc, o = ssh(f"chmod +x /tmp/g4b/ge2d_smoke; /tmp/g4b/ge2d_smoke {DEV} "
                f"/tmp/g4b/{img} {out} {W} {H} compose=0,0,{wout},{hout}")
    if rc != 0 or "DONE" not in o:
        print(f"  [{tag}: run failed ({o.strip()[:60]}) — restaging after possible reboot]")
        if not restage():
            return None
        set_adj(*CUR_ADJ)
        rc, o = ssh(f"/tmp/g4b/ge2d_smoke {DEV} "
                    f"/tmp/g4b/{img} {out} {W} {H} compose=0,0,{wout},{hout}")
        if rc != 0 or "DONE" not in o:
            return None
    local = f"{SCRATCH}/{tag}.rgb"
    if _safe(scp_back, out, local) != 0:
        if not restage():
            return None
        set_adj(*CUR_ADJ)
        rc, o = ssh(f"/tmp/g4b/ge2d_smoke {DEV} "
                    f"/tmp/g4b/{img} {out} {W} {H} compose=0,0,{wout},{hout}")
        if rc != 0 or "DONE" not in o or _safe(scp_back, out, local) != 0:
            return None
    return open(local, "rb").read()

def edge_x(data, y, wout):
    """sub-pixel x where red channel crosses 128 (step image), None if flat."""
    for x in range(1, wout):
        v0 = data[(y * W + x - 1) * 4]
        v1 = data[(y * W + x) * 4]
        if v0 <= 128 < v1:
            return (x - 1) + (128 - v0) / (v1 - v0)
    return None

def edge_y(data, x, hout):
    for y in range(1, hout):
        v0 = data[(y * W + x) * 4 + 1]
        v1 = data[((y + 1) * W + x) * 4 + 1]
        if v0 <= 128 < v1:
            return (y) + (128 - v0) / (v1 - v0)
    return None

def sws_ref(img, wout, hout, tag):
    """swscale bilinear reference on fatbird."""
    ref = f"{SCRATCH}/{tag}_ref.rgb"
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo",
                        "-s", f"{W}x{H}", "-pix_fmt", "rgb32", "-i", f"{SCRATCH}/{img}",
                        "-vf", f"scale={wout}:{hout}:flags=bilinear", "-frames:v", "1",
                        "-f", "rawvideo", "-pix_fmt", "rgb32", ref],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[:200]
    return open(ref, "rb").read()

def psnr(hw, ref, wout, hout):
    se = n = 0
    for y in range(hout):
        for x in range(wout):
            i = (y * W + x) * 4
            j = (y * wout + x) * 4
            for c in range(3):
                d = hw[i + c] - ref[j + c]
                se += d * d
            n += 1
    mse = se / (n * 3)
    return 99.0 if mse == 0 else 10 * math.log10(255 * 255 / mse)

# --- images ---
edge = bytearray()
for y in range(H):
    for x in range(W):
        edge += bytes([255 if x >= 32 else 0, 255 if y >= 24 else 0, 0, 0xff])
open(f"{SCRATCH}/edge.rgb", "wb").write(edge)
ramp = bytearray()
for y in range(H):
    for x in range(W):
        ramp += bytes([x * 3, y * 5, (x + y) & 0xff, 0xff])
open(f"{SCRATCH}/ramp.rgb", "wb").write(ramp)
ssh("mkdir -p /tmp/g4b")
for f in ("ge2d-g4b.ko", "ge2d_smoke", "edge.rgb", "ramp.rgb"):
    assert scp(f"{SCRATCH}/{f}", f"/tmp/g4b/{f}") == 0, f"scp {f}"
rc, o = ssh("ls /dev/video1 2>/dev/null || (insmod /tmp/g4b/ge2d-g4b.ko && sleep 1 && ls /dev/video1)")
print("dev:", o.strip())
if DEV not in o:
    sys.exit("no /dev/video1 — module not loaded")

SKIP = "psnronly" in sys.argv
# --- coarse H sweep (V=0), 2x down: ideal edge at out x=16 ---
print("\n== H sweep (down-2x, edge want 16.0) ==")
coarse = []
for adj in ([] if SKIP else range(-72, 41, 8)):
    set_adj(adj, 0)
    d = run("edge.rgb", 32, 24, f"h{adj}")
    ex = edge_x(d, 6, 32) if d else None
    coarse.append((adj, ex))
    print(f"h_adj {adj:+4d}  edge_x {ex if ex is None else round(ex,2)}")

# --- coarse V sweep (H=0) ---
print("\n== V sweep (down-2x, edge want 12.0) ==")
for adj in ([] if SKIP else range(-72, 41, 8)):
    set_adj(0, adj)
    d = run("edge.rgb", 32, 24, f"v{adj}")
    ey = edge_y(d, 6, 24) if d else None
    print(f"v_adj {adj:+4d}  edge_y {ey if ey is None else round(ey,2)}")

# --- refined PSNR sweep on ramp at candidate pairs (period is 64 units) ---
print("\n== PSNR sweep (ramp down-2x vs sws-bilinear) ==")
ref = sws_ref("ramp.rgb", 32, 24, "ramp")
best = None
for h, v in [(0, 0)] + [(h, v) for h in (-48, -40, -32, -24, -16)
                        for v in (-48, -40, -32, -24, -16)]:
    set_adj(h, v)
    d = run("ramp.rgb", 32, 24, f"p{h}_{v}")
    if d is None:
        print(f"h{h:+4d} v{v:+4d} RUN-FAIL"); continue
    p = psnr(d, ref, 32, 24)
    if best is None or p > best[0]:
        best = (p, h, v)
    print(f"h{h:+4d} v{v:+4d}  {p:5.1f} dB")
print("best:", best)

# --- ratio invariance at best pair: is the win a constant -0.5 phase_step? ---
if best:
    _, bh, bv = best
    for tag, (h, v) in (("zero-corr", (0, 0)), ("best", (bh, bv))):
        set_adj(h, v)
        print(f"\n== ratio check [{tag} h{h} v{v}] ==")
        d = run("edge.rgb", 43, 32, f"e15_{tag}")  # ~1.49x down
        if d: print(f"down-1.49x edge_x {edge_x(d, 8, 43)} (sws ref {edge_x(sws_ref('edge.rgb', 43, 32, f'r15_{tag}'), 8, 43)})")
        d = run("edge.rgb", 22, 16, f"e32_{tag}")  # ~2.9x down — guard rejects >2x? compose 22x16 from 64x48 = 2.9x
        if d is None: print("down-2.9x rejected (guard)")
        # 2x upscale: crop 16,12,32,24 -> 64x48: src x-edge 32 -> (32-16)*2=32, y-edge 24 -> 24
        out = "/tmp/g4b/up.rgb"
        rc, o = ssh(f"/tmp/g4b/ge2d_smoke {DEV} /tmp/g4b/edge.rgb {out} {W} {H} crop=16,12,32,24 compose=0,0,64,48")
        if rc == 0 and _safe(scp_back, out, f"{SCRATCH}/up_{tag}.rgb") == 0:
            d = open(f"{SCRATCH}/up_{tag}.rgb", "rb").read()
            print(f"up-2x edge_x {edge_x(d, 12, 64)} (ideal 32.0)")
print("\nDONE")
