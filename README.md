# gxl-ge2d — GE2D 2D engine support for Amlogic GXL/GXLX2

Mainline's `meson-ge2d` V4L2 driver only knows about AXG and newer SoCs.
This repo carries the work to make it drive the same 2D blitter on the GX
family (GXL / GXLX2 — the S905L2 in a lot of cheap TV boxes), plus the
hardware notes and test harnesses that came out of doing it on real boards.

Everything here was verified on an S905L2 box at 1200 MHz with bit-exact
pixel comparison against software references.

## What works

RGB32 copy, horizontal/vertical flip, rotate 90/180/270, crop/compose,
polyphase bilinear scaling, and NV12 input with BT.601/709 YCC→RGB
conversion. A 30-minute all-operation soak ran 7865 iterations with zero
failures. Rough throughput at 720p RGB32: copy runs at 227 fps (~1.68 GB/s,
about 55% of what a single memcpy core gets you), rot90/270 is the slow one
at 62 fps — it turns out that's stride-bound (DRAM row locality), not a
window-size problem, and driver-internal tiling measured exactly zero gain.

## The patch series

`patches/0001`–`0010` is an upstream-ready git series against a pristine
v7.2 checkout (verified: applies sequentially, builds with no warnings,
uses only mainline symbols). Each commit compiles on its own. checkpatch is
clean except for the `Signed-off-by:` lines, which need to be added at
posting time:

```
git am -s patches/000*.patch
```

| # | What |
|---|------|
| 0001 | dt-bindings: add `amlogic,gxl-ge2d` compatible |
| 0002 | skeleton — GXL binds with `reg_offset = -0x2000`; the register block is identical to AXG, just mapped lower in the CBUS window |
| 0003 | canvas-based addressing (GXL has no direct BADDR registers; LUT granularity is 8 bytes) |
| 0004 | bug fix, affects AXG too: flip bits transposed in CMD_CTRL (hflip ↔ X_REV) |
| 0005 | bug fix, affects AXG too: crop translation (GE2D reads SRC1 at destination coordinates), capture-size-follows-crop, late-ROTATE stride recompute |
| 0006 | polyphase bilinear scaling (33-phase coefficient bank, the GI-022 read-window rule) |
| 0007 | scaler phase calibration (−step/2 center sampling when representable; an uncorrected phase underflow wraps and costs you ~18 dB) |
| 0008 | NV12 input + YCC→RGB matrix (BT.601/709, vendor S2.10 coefficients) |
| 0009 | phase-underflow carry handling for the unrepresentable-center case |
| 0010 | NV12 input combined with scaling (chroma expands upstream of the scaler) |

Two of these (0004, 0005) are real bugs in the existing AXG code, not GXL
plumbing — worth reading even if you're here for the GX family.

`patches/fleet-board-dts.patch` is board-local, not upstream material: the
`ge2d@160000` devicetree node for the S905L2 TV box DTS I run (reg
0x160000/0x10000, GIC_SPI 150, CLKID_VAPB+CLKID_G2D, RESET_GE2D,
PWRC_GXBB_VPU_ID, canvas phandle).

`patches/history/` holds superseded development snapshots, kept only for
archaeology.

## Hardware notes

`docs/gxl-ge2d-hw-notes.md` has the ground truth: vendor DTB forensics plus
the osmc/vero3-linux 4.9 GPL driver. Base 0xd0160000, IRQ 150, canvas-only
addressing, clocks/reset/power-domain details. `prior-art/` is a Libre
Computer full-feature GXL driver snapshot — their pitfalls (scaling, CSC,
NV12) are pre-documented there and saved me real time.

## Test tooling

`scripts/` holds static C harnesses and Python verifiers that run on the
board:

- `ge2d_smoke.c` — RGB32 copy bit-exactness. (v4l2-ctl can't control the
  OUTPUT queue format on m2m nodes; don't fight it, use the harness.)
- `ge2d_dihedral.py` — all six dihedral elements against a software reference
- `ge2d_crop.py` — crop/compose/late-ROTATE matrix
- `ge2d_scale.py` — scale geometry + PSNR vs swscale-bilinear
- `ge2d_nv12.py` / `ge2d_nv12_scale.py` — NV12 copy/crop and NV12+scale PSNR matrix
- `ge2d_bench.c` / `ge2d_soak.sh` — perf matrix and the endurance soak

## Known limits

- NV12 + 90/270 rotation is rejected by design. With the rejection removed
  the job completes but the output is garbage (0.39% luma match — random).
  A fix needs per-plane passes and formats the driver doesn't expose
  (luma-only, 2-byte chroma).
- NV12 + scaling works but carries a small residual error in Cr/G from a
  vertical chroma interpolation convention gap between the formatter and
  the scaler (~4/255 mean).
- Downscale beyond 2× is fine — an earlier guard against it was falsified
  by measurement (4× and 8× are pixel-exact); the guard text in 0006 still
  needs revising before posting.

`ROADMAP.md` is the dated work log — it shows how each conclusion was
reached, including the ones that started wrong.
