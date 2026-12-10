#!/usr/bin/env python3
"""ge2d_carry.py — verify the G4c integer phase-carry on underflow ratios.

The vendor base phase cannot represent the -step/2 center-sample
correction for downscale ratios ~1.33x-1.6x (rate_w truncated to tenths).
G4c carries one input pixel into the SRC1 window origin when the crop
origin has headroom. So:
  * origin-0 underflow case: carry impossible -> must stay at BASE (~24 dB)
  * origin>=2 underflow case: carry fires -> must jump toward ~37+ dB
  * down-2x regression: unchanged (~37.7 dB)
PSNR vs swscale-bilinear on the same crop, ramp source (64x48 rgb32).

usage: ge2d_carry.py <board-ip> <dev> [user]
"""
import subprocess, sys, os, math

BOARD = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.136"
DEV = sys.argv[2] if len(sys.argv) > 2 else "/dev/video1"
USER = sys.argv[3] if len(sys.argv) > 3 else "root"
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

def run(name, args, src="ramp.rgb"):
    out = f"/tmp/g4c/{name}.rgb"
    rc, o = ssh(f"/tmp/g4c/ge2d_smoke {DEV} /tmp/g4c/{src} {out} {W} {H} " + " ".join(args))
    if rc != 0 or "DONE" not in o:
        return None, o
    local = f"{SCRATCH}/g4c_{name}.rgb"
    if scp_back(out, local) != 0:
        return None, "scp-back failed"
    return open(local, "rb").read(), o

def psnr(hw, ref, ow, oh):
    se = n = 0
    for y in range(oh):
        for x in range(ow):
            i = (y * W + x) * 4
            j = (y * ow + x) * 4
            for c in range(3):
                se += (hw[i + c] - ref[j + c]) ** 2
                n += 1
    mse = se / n
    return 99.0 if mse == 0 else 10 * math.log10(255 * 255 / mse)

def sws_ref(crop, ow, oh):
    """ffmpeg swscale-bilinear reference of the same crop->scale."""
    ref = f"{SCRATCH}/g4c_ref_{ow}x{oh}_{crop[0]},{crop[1]}.rgb"
    if not os.path.exists(ref):
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo",
                            "-s", f"{W}x{H}", "-pix_fmt", "rgb32", "-i", f"{SCRATCH}/ramp.rgb",
                            "-vf", f"crop={crop[2]}:{crop[3]}:{crop[0]}:{crop[1]},"
                                   f"scale={ow}:{oh}:flags=bilinear",
                            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb32", ref],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print("ffmpeg ref failed:", r.stderr[:200]); return None
    return open(ref, "rb").read()

ssh("mkdir -p /tmp/g4c")
if not os.path.exists(f"{SCRATCH}/ramp.rgb"):
    os.makedirs(SCRATCH, exist_ok=True)
    ramp = bytearray()
    for y in range(H):
        for x in range(W):
            ramp += bytes([x * 3, y * 5, x + y, 0xff])
    open(f"{SCRATCH}/ramp.rgb", "wb").write(ramp)
for f in ("ge2d_smoke", "ramp.rgb"):
    if scp(f"{SCRATCH}/{f}", f"/tmp/g4c/{f}") != 0:
        sys.exit(f"scp {f} failed")
ssh("chmod +x /tmp/g4c/ge2d_smoke")

# name, crop(l,t,w,h), out(w,h), expectation
CASES = [
    # down-1.33x (rate 7): underflow. origin 0 -> carry impossible.
    ("d133-o0",  (0, 0, 48, 36), (36, 27), "base"),
    ("d133-o4",  (4, 4, 48, 36), (36, 27), "carry"),
    # down-1.6x (rate 6): underflow both axes.
    ("d16-o0",   (0, 0, 40, 30), (25, 19), "base"),
    ("d16-o4",   (4, 4, 40, 30), (25, 19), "carry"),
    # down-1.49x (42->32 rate 7): underflow.
    ("d149-o0",  (0, 0, 42, 42), (32, 32), "base"),
    ("d149-o6",  (6, 6, 42, 42), (32, 32), "carry"),
    # down-2x: normal subtraction path (regression).
    ("d2-o0",    (0, 0, 64, 48), (32, 24), "reg"),
    ("d2-o4",    (4, 4, 56, 40), (28, 20), "reg"),
]

MODES = [int(m) for m in (sys.argv[4].split(",") if len(sys.argv) > 4 else ["1"])]

results = []
for mode in MODES:
    ssh(f"echo {mode} > /sys/module/ge2d/parameters/carry_mode")
    for name, crop, (ow, oh), kind in CASES:
        mname = f"m{mode}-{name}"
        data, o = run(mname, [f"crop={crop[0]},{crop[1]},{crop[2]},{crop[3]}",
                             f"compose=0,0,{ow},{oh}"])
        if data is None:
            print(f"{mname:12s} RUN-FAIL {o[:120]}"); results.append(False); continue
        ref = sws_ref(crop, ow, oh)
        if ref is None:
            results.append(False); continue
        p = psnr(data, ref, ow, oh)
        print(f"mode{mode} {name:10s} {kind:5s} crop={crop} -> {ow}x{oh}: PSNR {p:.1f} dB")
        results.append((mname, kind, p))

# verdicts
ok = True
for r in results:
    if not isinstance(r, tuple):
        ok = False; continue
    name, kind, p = r
    if kind == "carry" and p < 30:
        print(f"VERDICT-FAIL {name}: carry case only {p:.1f} dB (want >30)"); ok = False
    if kind == "reg" and p < 30:
        print(f"VERDICT-FAIL {name}: regression case {p:.1f} dB (want ~37)"); ok = False
    if kind == "base" and p < 15:
        print(f"VERDICT-FAIL {name}: base case collapsed to {p:.1f} dB"); ok = False
print("CARRY-VERIFIER", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
