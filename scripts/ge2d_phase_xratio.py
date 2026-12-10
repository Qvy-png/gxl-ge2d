#!/usr/bin/env python3
"""G4b cross-ratio PSNR probe: is one constant phase correction optimal?"""
import subprocess, sys, os, math
BOARD, USER, DEV = "192.168.1.136", "root", "/dev/video1"
W, H = 64, 48
S = os.path.expanduser("~/.hermes/cache/scratch/ge2d-g4b")

def ssh(cmd, t=60):
    try:
        r = subprocess.run(["ssh","-o","BatchMode=yes","-o","ConnectTimeout=8",f"{USER}@{BOARD}",cmd],
                           capture_output=True, text=True, timeout=t)
        return r.returncode, r.stdout + r.stderr
    except Exception as e:
        return 255, str(e)

def scp_back(remote, local):
    try:
        return subprocess.run(["scp","-o","BatchMode=yes","-q",f"{USER}@{BOARD}:{remote}",local],
                              capture_output=True, text=True, timeout=60).returncode
    except Exception:
        return 255

def restage():
    ssh("mkdir -p /tmp/g4b")
    for f in ("ge2d-g4b.ko","ge2d_smoke","edge.rgb","ramp.rgb"):
        subprocess.run(["scp","-o","BatchMode=yes","-q",f"{S}/{f}",f"{USER}@{BOARD}:/tmp/g4b/{f}"],
                       capture_output=True, timeout=60)
    rc,o = ssh("ls /dev/video1 2>/dev/null || (insmod /tmp/g4b/ge2d-g4b.ko && sleep 1 && ls /dev/video1)")
    return DEV in o

CUR=(0,0)
def run(tag, wout, hout):
    for attempt in range(2):
        rc,o = ssh(f"echo {CUR[0]} > /sys/module/ge2d/parameters/hphase_adj; echo {CUR[1]} > /sys/module/ge2d/parameters/vphase_adj; "
                   f"/tmp/g4b/ge2d_smoke {DEV} /tmp/g4b/ramp.rgb /tmp/g4b/o.rgb {W} {H} compose=0,0,{wout},{hout}")
        if rc==0 and "DONE" in o and scp_back("/tmp/g4b/o.rgb", f"{S}/x_{tag}.rgb")==0:
            return open(f"{S}/x_{tag}.rgb","rb").read()
        if not restage(): return None
    return None

def psnr(hw, ref, wout, hout):
    se=n=0
    for y in range(hout):
        for x in range(wout):
            i=(y*W+x)*4; j=(y*wout+x)*4
            for c in range(3):
                d=hw[i+c]-ref[j+c]; se+=d*d
            n+=1
    mse=se/(n*3)
    return 99.0 if mse==0 else 10*math.log10(255*255/mse)

ratios = {"down-2x":(32,24), "down-1.49x":(43,32), "down-1.33x":(48,36), "down-1.6x":(40,30)}
refs = {}
for name,(wo,ho) in ratios.items():
    ref=f"{S}/ref_{name}.rgb"
    subprocess.run(["ffmpeg","-y","-loglevel","error","-f","rawvideo","-s",f"{W}x{H}",
                    "-pix_fmt","rgb32","-i",f"{S}/ramp.rgb","-vf",f"scale={wo}:{ho}:flags=bilinear",
                    "-frames:v","1","-f","rawvideo","-pix_fmt","rgb32",ref],
                   capture_output=True, check=True)
    refs[name]=open(ref,"rb").read()

print(f"{'adj(h=v)':>9} | " + " | ".join(f"{n:>10}" for n in ratios))
for adj in (0,-16,-24,-32,-40,-48,-64):
    CUR = (adj, adj)
    row=[]
    for name,(wo,ho) in ratios.items():
        d=run(f"{name}_{adj}", wo, ho)
        row.append(f"{psnr(d,refs[name],wo,ho):10.1f}" if d else "   RUN-FAIL")
    print(f"{adj:>9} | " + " | ".join(row))
print("done")
