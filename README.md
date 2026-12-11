# gxl-ge2d — Amlogic GE2D 2D engine: GXL/GXLX2 support for mainline

Port of `drivers/media/platform/amlogic/meson-ge2d/` to the GX family
(GXL / GXLX2 — S905L2, e.g. the Q96X-rouge TV boxes). Proven on
real hardware (aml-rouge-d, S905L2 @ 1200 MHz) with bit-exact pixel
verification against software references.

## Status

**Complete and live-verified.** The engine does RGB32 copy, flip,
rotate 90/180/270, crop/compose, polyphase bilinear scaling and NV12
input with BT.601/709 YCC→RGB color-space conversion. 30-minute
all-op soak: 7865 iterations, zero failures, zero unexpected reboots;
3/3 boot→insmod→smoke cycles clean. Perf (720p RGB32, 300 frames):
copy 227 fps / 1.68 GB/s (~55 % of single-core memcpy), rot90 the only
slow op (62 fps, strided transpose).

## The series (`patches/`)

`0001`–`0010` form an upstream-ready git series (checkpatch-clean
except the `Signed-off-by:` lines, which the author must add with
their own DCO identity at posting time: `git am -s patches/000*.patch`).
Each commit is self-contained and compiles on its own.

**Base: pristine mainline v7.2.** Verified 2026-12-10 (ticks 16–18): the
series applies sequentially onto an unpatched v7.2 checkout, the
result is byte-identical to the live-verified source, and
`make drivers/media/platform/amlogic/meson-ge2d/` builds with zero
warnings/errors using only mainline symbols (no Armbian dependencies).

| # | What |
|---|------|
| 0001 | dt-bindings: add `amlogic,gxl-ge2d` compatible |
| 0002 | skeleton: GXL binds with `reg_offset = -0x2000` (register block identical to AXG, mapped lower in the CBUS window) |
| 0003 | canvas-based addressing (GXL has no direct BADDR regs; LUT granularity 8 bytes) |
| 0004 | **bug fix, affects AXG too**: flip bits transposed in CMD_CTRL (hflip↔X_REV) |
| 0005 | **bug fix, affects AXG too**: crop translation (GE2D is screen-space: reads SRC1 at dst coords), capture-size-follows-crop, late-ROTATE stride recompute |
| 0006 | polyphase bilinear scaling (33-phase coef bank, GI-022 read-window rule; >2× downscale ALLOWED — measured pixel-exact to 8×, an earlier guard was falsified 2026-12-11) |
| 0007 | scaler phase calibration (−step/2 center sampling when representable; underflow would wrap the phase — measured 18 dB cliff) |
| 0008 | NV12 input + YCC→RGB matrix (BT.601/709, vendor S2.10 coefs; matrix emits 0x00RRGGBB so RGB32 dst needs the ARGB8888 map) |
| 0009 | phase-underflow carry: window origin −1 input px + phase +1 px when the center correction is unrepresentable (crop origin ≥1 px); window end +1 decimated pair for the bilinear tail (fractional downscale 24→37 dB) |
| 0010 | NV12 input + scaling (formatter phase extras in the scaling branch; chroma expands upstream of the scaler — down-2x 31.8 dB, up-2x 37.4 dB; NV12+rot90/270 stays rejected) |

`fleet-board-dts.patch` — fleet-local (NOT upstream): the `ge2d@160000`
node for the Q96X-rouge board DTS (reg 0x160000/0x10000, GIC_SPI 150
edge, CLKID_VAPB+CLKID_G2D, RESET_GE2D, PWRC_GXBB_VPU_ID, canvas
phandle). Already applied to the rouge Armbian tree's archive DTS.

`patches/history/` — the per-tick development snapshots (superseded).

## Hardware ground truth

`docs/gxl-ge2d-hw-notes.md` — vendor DTB + osmc/vero3-linux 4.9 GPL
driver forensics: base 0xd0160000, IRQ 150, clocks/reset/power-domain,
canvas-only addressing, register map identical to AXG minus 0x2000.
`prior-art/` — Libre Computer full-feature GXL driver snapshot
(scaling/CSC/NV12 pitfalls pre-documented).

## Verification tooling (`scripts/`)

Cross-compiled static C harnesses + Python verifiers (run on the
board; build recipe in the `v4l2-vpu-benchmarking` skill):

- `ge2d_smoke.c` — RGB32 copy bit-exactness (v4l2-ctl cannot control
  the OUTPUT queue format on m2m nodes — do not fight it)
- `ge2d_dihedral.py` — 6 dihedral elements vs software reference
- `ge2d_crop.py` — crop/compose/late-ROTATE matrix
- `ge2d_scale.py` — scale geometry + PSNR vs swscale-bilinear
- `ge2d_nv12.py` — NV12 copy/crop vs the measured chroma model
- `ge2d_nv12_scale.py` — NV12 + scaling PSNR matrix (G5s)
- `ge2d_bench.c` / `ge2d_soak.sh` / `sm-matrix.sh` — perf matrix,
  30-min soak, boot-cycle reload matrix

## Kernel build loop (module-only, rouge 7.2 worktree)

podman `debian:trixie` + `gcc-aarch64-linux-gnu` + `dwarves`;
`make -C /k M=... ARCH=arm64 modules` needs `KBUILD_MODPOST_WARN=1`
(clobbered Module.symvers), `LOCALVERSION=-edge-meson64` (vermagic),
and `objcopy --remove-section=.BTF` (stale host BTF). Deploy ko to
`/tmp` only until it passes a live test (LIVE-DEPLOY rule); `/tmp` is
tmpfs — re-scp after every reboot; `rmmod` hits the EBUSY quirk, so a
reload costs a reboot.

## Known limits / follow-ups

- NV12 + 90/270 rotation rejected by design — **CONFIRMED 2026-12-11 (EXP N)**: with the rejection off the job completes but output is garbage (luma 0.39% match = random). Per-plane two-pass fix needs formats the driver lacks (no luma-only, no 2-byte chroma). NV12 + scale
  IS supported (0010); residual ~4/255 mean error in Cr/G from the
  formatter-vs-scaler vertical chroma interpolation convention gap.
- ~~>2× downscale rejected~~ **FALSIFIED 2026-12-11 (EXP C)**: with the guard off, 4×/8× downscale is pixel-exact (100/100 blocks) with no deadlock — the 0006 guard is a stale g5-era artifact; revise guard+commit message before posting.
- rot90/270 is strided-slow (62 fps @720p) — MECHANISM PROVEN 2026-12-11: bound by the
  buffer STRIDE (DRAM row locality), not window size; driver-internal tiling measured
  ZERO gain at 720p (see ROADMAP tile experiment). Small images are faster only because
  their stride is smaller.
- Tail-loss/EOS quirks were never seen on GE2D (unlike meson-vdec).
