# meson-ge2d GXL/GXLX2 port — Unattended Work Roadmap

Loop: `ge2d-work-loop`. Each tick: read this + skill `v4l2-vpu-benchmarking` (build
loop) + `amlogic-tvbox-bringup`, do ONE bounded step, update checklist + worklog, commit.

Boards:
- **aml-rouge-b @ root@192.168.1.127** — DEV + sequential VALIDATION (dev step on one
  tick, its validation pass on the next; same board, never both roles in one tick).
  (Second board .136 was reassigned to HEVC sampling 2026-12-09 — do NOT touch it.)
NEVER touch .104 (HEVC), .178 (encoder), .136 (HEVC sampling arm), .197 (HDMI box), or any other machine.

## Goal ("done")
Mainline `drivers/media/platform/amlogic/meson-ge2d/` gains working GXL support:
binds on these boxes, does blit/rotate/crop, and (stretch) scaling + NV12/CSC — the
features its own header lists as missing. Upstream-worthy series; posting = user decision.

## Facts already established (2026-12-09)
- Driver exists in the rouge 7.2 tree (CONFIG_VIDEO_MESON_GE2D=m) but matches ONLY
  `amlogic,axg-ge2d`; NO gxl DT node exists anywhere; driver TODO header: no scaling,
  no YUV input, no CSC.
- Vendor ge2d for GX/GXL is GPL in osmc/vero3-linux (amlogic-4.9) — register ground
  truth; the boxes' own Android DTB (~/Code/tvbox-extract/emmc_full_backup.img) contains
  the vendor ge2d node with real reg/irq/clock values for THIS silicon.

## Checklist
- [ ] **G1 — ground truth extraction**: carve/locate vendor DTB, dump ge2d node (reg base,
      size, irq, clocks, power-domain); diff vendor ge2d_regs.h vs mainline ge2d-regs.h
      for the GXL register-layout delta. Output: docs/gxl-ge2d-hw-notes.md.
- [ ] **G2 — bring-up skeleton**: add `amlogic,gxl-ge2d` compatible + DT node (live /tmp
      DTB or overlay on .127), build module vs rouge worktree (podman recipe), insmod,
      confirm probe + /dev/videoN appears (even if ops are AXG-identical at first).
- [ ] **G3 — functional baseline**: v4l2-ctl m2m smoke: RGB32 copy + rotate 90 + flip +
      crop via the driver's existing ops on GXL hardware; verify pixels correct
      (md5/PSNR vs sw reference).
- [ ] **G4 — scaling** (stretch, the valuable one): implement per vendor ge2d.c scale
      path; validate downscale correctness vs sws reference at several ratios.
- [ ] **G5 — NV12 input + CSC** (stretch): vendor YUV path; enables the transcode-glue
      use case (ffmpeg scale_v4l2 / v4l2videoconvert consumers).
- [ ] **G6 — perf + stability**: benchmark each op on .136 (fps/MB/s/CPU% vs CPU
      reference); 30-min soak; S-matrix style reload cycles.
- [ ] **G7 — code hygiene**: checkpatch-clean series, README, upstream-ready (do NOT post).

## Hard safety rules
- LIVE-DEPLOY: untested ko/DTB to /tmp only; flash dir only after live pass (both boxes
  are headless-ish spares — a boot-hang costs a user power cycle, avoid at all costs).
- Watchdog: check systemd RuntimeWatchdog on these rouge images first (`systemctl show
  -p RuntimeWatchdogUSec`); if not armed, arm hevc-wd-style petter service before risky
  insmods (GE2D is a fresh, untouched block — first accesses CAN hang the CBUS if clocks
  or power domain are wrong: probe order rule — clocks+power-domain FIRST, then read).
- One bounded step per tick; journal meaningful actions to
  /home/qvy/work-journals/ge2d.log.

## Worklog (append-only, newest last)
- 2026-12-09 — Roadmap created; loop set up with two boards (.127 dev, .136 validation).
  First tick = G1.
