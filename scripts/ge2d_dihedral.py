#!/usr/bin/env python3
"""ge2d_dihedral.py — verify meson-ge2d flip/rotate wiring against V4L2 spec.

Generates a position-encoded RGB32 image (non-square so every dihedral
element is distinguishable), runs each control combo through the on-board
harness (scripts/ge2d_smoke.c), and byte-compares frame 0 against the
software reference transform.

usage: ge2d_dihedral.py <board-ip> <dev> [user]
"""
import subprocess, sys, os

BOARD = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.136"
DEV = sys.argv[2] if len(sys.argv) > 2 else "/dev/video1"
USER = sys.argv[3] if len(sys.argv) > 3 else "root"
W, H = 64, 48
SCRATCH = os.path.expanduser("~/.hermes/cache/scratch/ge2d-g3b")
os.makedirs(SCRATCH, exist_ok=True)

def ssh(cmd):
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                        f"{USER}@{BOARD}", cmd], capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr

def scp(src, dst):
    r = subprocess.run(["scp", "-o", "BatchMode=yes", "-q", src, f"{USER}@{BOARD}:{dst}"],
                       capture_output=True, text=True, timeout=60)
    return r.returncode

def scp_back(remote, local):
    r = subprocess.run(["scp", "-o", "BatchMode=yes", "-q",
                        f"{USER}@{BOARD}:{remote}", local],
                       capture_output=True, text=True, timeout=60)
    return r.returncode

# --- test image: pixel(x,y) = bytes [x, y, (x*7+y*13)&0xff, 0xff] (BGRA) ---
img = bytearray()
for y in range(H):
    for x in range(W):
        img += bytes([x & 0xff, y & 0xff, (x * 7 + y * 13) & 0xff, 0xff])

def px(src, w, x, y):
    i = (y * w + x) * 4
    return bytes(src[i:i + 4])

def transform(name):
    """Return (w_out, h_out, fn(x,y)->src coords) for the V4L2-spec result."""
    if name == "identity":  return W, H, lambda x, y: (x, y)
    if name == "hf":        return W, H, lambda x, y: (W - 1 - x, y)
    if name == "vf":        return W, H, lambda x, y: (x, H - 1 - y)
    if name == "rot180":    return W, H, lambda x, y: (W - 1 - x, H - 1 - y)
    if name == "rot90":     return H, W, lambda x, y: (y, H - 1 - x)   # CW
    if name == "rot270":    return H, W, lambda x, y: (W - 1 - y, x)   # CCW
    raise ValueError(name)

CASES = ["identity", "hf", "vf", "rot180", "rot90", "rot270"]
ARGS = {"identity": [], "hf": ["hf"], "vf": ["vf"], "rot180": ["rot180"],
        "rot90": ["rot90"], "rot270": ["rot270"]}

open(f"{SCRATCH}/in.rgb", "wb").write(img)
rc, out = ssh("mkdir -p /tmp/g3b")
for f in ("ge2d_smoke", "in.rgb"):
    if scp(f"{SCRATCH}/{f}", f"/tmp/g3b/{f}") != 0:
        sys.exit(f"scp {f} failed: {out}")

fails = 0
for case in CASES:
    wo, ho, fn = transform(case)
    rc, out = ssh(f"chmod +x /tmp/g3b/ge2d_smoke; /tmp/g3b/ge2d_smoke {DEV} "
                  f"/tmp/g3b/in.rgb /tmp/g3b/o.rgb {W} {H} " + " ".join(ARGS[case]))
    if rc != 0 or "DONE" not in out:
        print(f"{case:9s} RUN-FAIL rc={rc}: {out.strip()[:200]}")
        fails += 1
        continue
    if scp_back("/tmp/g3b/o.rgb", f"{SCRATCH}/o_{case}.rgb") != 0:
        print(f"{case:9s} SCP-BACK FAIL")
        fails += 1
        continue
    got = open(f"{SCRATCH}/o_{case}.rgb", "rb").read(wo * ho * 4)
    bad = 0
    first = None
    for y in range(ho):
        for x in range(wo):
            sx, sy = fn(x, y)
            if got[(y * wo + x) * 4:(y * wo + x) * 4 + 4] != px(img, W, sx, sy):
                bad += 1
                if first is None:
                    first = (x, y, (sx, sy))
    status = "PASS" if bad == 0 else f"FAIL ({bad}/{wo*ho} wrong, first {first})"
    print(f"{case:9s} out {wo}x{ho}: {status}")
    if bad:
        fails += 1

print("ALL-PASS" if fails == 0 else f"{fails} CASE(S) FAILED")
sys.exit(1 if fails else 0)
