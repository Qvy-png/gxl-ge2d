#!/usr/bin/env python3
"""G4b final verification: PSNR vs sws-bilinear at baked-in calibration."""
import subprocess, os, math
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

cases = [("down-2x",32,24,""), ("down-1.6x",40,30,""), ("down-1.49x",43,32,""),
         ("down-1.33x",48,36,""), ("up-2x",64,48,"crop=0,0,32,24"),
         ("up-1.5x",48,36,"crop=0,0,32,24")]
for name, wo, ho, extra in cases:
    vf = f"crop=32:24:0:0,scale={wo}:{ho}:flags=bilinear" if extra else f"scale={wo}:{ho}:flags=bilinear"
    ref=f"{S}/fin_{name}.rgb"
    subprocess.run(["ffmpeg","-y","-loglevel","error","-f","rawvideo","-s",f"{W}x{H}",
                    "-pix_fmt","rgb32","-i",f"{S}/ramp.rgb","-vf",vf,"-frames:v","1",
                    "-f","rawvideo","-pix_fmt","rgb32",ref], capture_output=True, check=True)
    args = f"{W} {H}" + (f" {extra}" if extra else "") + f" compose=0,0,{wo},{ho}" if not extra else f" {extra} compose=0,0,{wo},{ho}"
    rc,o = ssh(f"/tmp/g4b/ge2d_smoke {DEV} /tmp/g4b/ramp.rgb /tmp/g4b/o.rgb {W} {H} "
               + (f"compose=0,0,{wo},{ho}" if not extra else f"{extra} compose=0,0,{wo},{ho}"))
    if rc!=0 or "DONE" not in o:
        print(f"{name:11s} RUN-FAIL {o[:80]}"); continue
    subprocess.run(["scp","-o","BatchMode=yes","-q",f"{USER}@{BOARD}:/tmp/g4b/o.rgb",f"{S}/fin_hw_{name}.rgb"],check=True)
    p = psnr(open(f"{S}/fin_hw_{name}.rgb","rb").read(), open(ref,"rb").read(), wo, ho)
    print(f"{name:11s} {p:5.1f} dB")
