# GXL/GXLX2 GE2D — hardware ground truth (G1 output)

Established 2026-12-09 (entry 2). Sources: osmc/vero3-linux `4.9` vendor tree
(cloned at `vendor/vero3-linux/`), Libre Computer `libretech-linux`
`linux-6.18.y-lc-20261109` snapshot (at `prior-art/libre-snap-ge2d.c`),
mainline v7.4-rc5 tree (`~/Code/rk3399-h1-enc/src/mainline`), live GXL boot log
(Armbian forum, T95Z-Plus S905X).

## 1. Hardware facts (GXL, applies to GXLX2/S905L2 — same die family)

| Property | Value | Evidence |
|---|---|---|
| Register base | **0xd0160000**, window 0x10000 | vendor `ge2d_io.h` `.phy_addr`; Libre `ge2d@d0160000`; live boot log `ge2d: mapped phy: 0xd0160000` |
| IRQ | **GIC SPI 150, edge-rising** | vendor DT `interrupts = <0 150 1>` (gxl_p212_1g.dts); Libre DT `GIC_SPI 150 IRQ_TYPE_EDGE_RISING` |
| Clocks | VAPB bus clock + GE2D gate ("g2d") | vendor DT CLKID_VAPB_MUX/CLKID_GE2D_GATE/CLKID_G2D; mainline equivalents `CLKID_VAPB` (140), `CLKID_G2D` (49) in `gxbb-clkc.h` |
| Reset | `RESET_GE2D` = 70 in mainline `amlogic,meson-gxbb-reset.h` | vendor DT uses its own index 0x34 (52) — different numbering space, mainline ID is authoritative |
| Power domain | `PWRC_GXBB_VPU_ID` (VPU PD) | Libre DT; same PD as VPU/VDEC |
| Canvas | `amlogic,canvas = <&canvas>` required | buffer addresses go through the canvas list, not direct regs (GXL `has_baddr = false`) |
| Clock rate | boot default 400 MHz (vendor log "ge2d clock is 400 MHZ"); Libre runs turbo 667 MHz | GXL GE2D sits on the VPU clock tree |

The vendor GXL DT node has **no `reg`** — the vendor driver hardcodes the
ioremap. A mainline DT node must supply `reg = <0x0 0xd0160000 0x0 0x10000>`.

## 2. Register layout: IDENTICAL to AXG (the mainline driver's map)

Systematic diff of vendor `ge2d_reg.h` (GXL) vs mainline `ge2d-regs.h`:
**every vendor define exists in mainline (vendor-only = 0)**. Same block, same
bits. The 173 "mainline-only" names are bitfield defines the vendor spells
inline — not a layout delta.

### The one real delta: window offset
- Mainline convention (AXG): `GE2D_REG(x) = (0x8a0 + x) * 4` → GEN_CTRL0 at
  node-base + **0x2280** (AXG node base ff940000).
- Vendor GXL: word index 0x18a0, mapped via `(reg - 0x1800) << 2` from
  0xd0160000 → GEN_CTRL0 at node-base + **0x280**.
- ⇒ GXL register block sits **0x2000 lower** in its window than AXG's does.
  Two valid encodings: node at `reg = <0 0xd015e000 ...>` (keeps driver as-is)
  or node at 0xd0160000 + per-SoC `reg_base = -0x2000` quirk in the driver.
  **Libre chose the quirk** (`ge2d_gxl = { .reg_base = -0x2000, ... }`) —
  independent confirmation of this exact derivation.

## 3. Prior art: Libre Computer GXL driver (major find)

`prior-art/libre-snap-ge2d.c` — 4423-line GPL-2.0 rewrite of meson-ge2d in
`libretech-linux@linux-6.18.y-lc-20261109`, supports gxl-ge2d with the FULL
feature set our roadmap lists as stretch goals: 33-phase polyphase scaling
(bilinear/bicubic/triangle filter tables), NV12/I420/YUV packed + CSC
(BT.601/709), dual-source Porter-Duff blending, CLUT8, DMABUF both queues,
DVFS 250/400/500/667 MHz via cooling framework. Their published numbers:
S905X 4K copy 25.9 fps (DDR-bound), 1080p ~53 fps.

GXL-specific pitfalls documented in their code (saves us live-board burns):
- **>2x downscale hangs the GXL scaler** unless `HSC_ADV_CTRL` +
  `SC_HSC_DIV_EN/LENGTH` (pre-decimator) are programmed in tandem
  (their KI-2026-04-24-B).
- GEN_CTRL1 bits [10:11] control **SRC1** chroma subsampling despite the
  vendor header naming them SRC2 (vendor ge2d_hw.c:418-420 is the truth).
- GXL has no direct-buffer-address regs (canvas only), no deep-color,
  AXI burst-width bits [15:0] are dead on GXL (live on G12B/SM1).
- No dp_out_done/scale_out_done hang-fix bits on GXL/AXG (G12A+ only).

## 4. Strategy consequences

- **G2 is now cheap**: mainline driver + `amlogic,gxl-ge2d` compatible +
  `reg_base` quirk + the DT node above = probe + /dev/videoN. No clock/reset
  driver work needed — all IDs exist in mainline headers.
- **G4/G5 have a register-level reference** (Libre source) — port path is
  study-and-reimplement against mainline structure, not blind RE. Decide per
  roadmap goal "upstream-worthy": our minimal series can stop at G3 baseline
  and grow toward Libre's feature set as a separate decision with the user.
- board-B validation board has `ge2d.ko` on flash (7.2.15-edge-meson64) but
  **no v4l2-ctl** — install `v4l-utils` before G3, or extend the direct
  harness approach (`~/Code/vpu-bench/vdec_bench.c` pattern).
- First-access rule still applies (clocks + power domain BEFORE any reg
  read) — mainline driver already does clk/rst/deassert in probe; the risk
  is the DT getting the clock list wrong, which §1 now pins down.

## 5. Board status at G1 close
- .127 (dev): DOWN — no route/ARP, needs power-on by user.
- board-B (validation): up, uptime 15 min, RuntimeWatchdogSec=60 armed,
  ge2d.ko present, no ge2d DT node (as expected), v4l2-ctl missing.
