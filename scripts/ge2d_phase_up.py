#!/usr/bin/env python3
"""G4b upscale PSNR: crop 32x24 -> 64x48 (2x up), adj 0 vs -32 vs formula(0)."""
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

# sws ref: crop 32:24:0:0 then scale to 64x48 bilinear
subprocess.run(["ffmpeg","-y","-loglevel","error","-f","rawvideo","-s",f"{W}x{H}",
                "-pix_fmt","rgb32","-i",f"{S}/ramp.rgb",
                "-vf","crop=32:24:0:0,scale=64:48:flags=bilinear","-frames:v","1",
                "-f","rawvideo","-pix_fmt","rgb32",f"{S}/ref_up.rgb"], capture_output=True, check=True)
ref = open(f"{S}/ref_up.rgb","rb").read()

def psnr(hw):
    se=n=0
    for y in range(48):
        for x in range(64):
            i=(y*64+x)*4
            for c in range(3):
                d=hw[i+c]-ref[i+c]; se+=d*d
            n+=1
    mse=se/(n*3)
    return 99.0 if mse==0 else 10*math.log10(255*255/mse)

for adj in (0,-16,-32,-48):
    rc,o = ssh(f"echo {adj} > /sys/module/ge2d/parameters/hphase_adj; echo {adj} > /sys/module/ge2d/parameters/vphase_adj; "
               f"/tmp/g4b/ge2d_smoke {DEV} /tmp/g4b/ramp.rgb /tmp/g4b/up.rgb {W} {H} crop=0,0,32,24")
    if rc!=0 or "DONE" not in o:
        print(adj,"RUN-FAIL",o[:80]); continue
    subprocess.run(["scp","-o","BatchMode=yes","-q",f"{USER}@{BOARD}:/tmp/g4b/up.rgb",f"{S}/up_{adj}.rgb"],check=True)
    print(f"up-2x adj {adj:+4d}: {psnr(open(f'{S}/up_{adj}.rgb','rb').read()):.1f} dB")
