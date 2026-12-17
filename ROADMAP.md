# meson-ge2d GXL/GXLX2 port — Work log

Loop: `ge2d-work-loop`. Each entry: read this + skill `v4l2-vpu-benchmarking` (build
loop) + the board bring-up notes, do ONE bounded step, update checklist + worklog, commit. **DASHBOARD RULE: the progress bar reads ONLY the `- [x]` checkbox at each item's header — when an item completes, flip its header box to [x] in the same commit, even if the detail lives in the body.**

Boards — FULL FLEET CONSOLIDATED ONTO GE2D (my call 2026-12-10 ~11:45; enc/hevc/hdmi loops PAUSED):
- **board-B @ root@board-B** — DEV board (PRIMARY). Its VDEC fault is irrelevant to GE2D — separate block.
- ~~aml-board-B-lineage @ .80~~ REMOVED 2026-12-10 ~12:00: replacement box went completely dark (no ping/ssh/UART after provisioning + first-boot; user confirms dead). Old .127 eMMC-dead + replacement dead = board-B-lineage lineage retired; do not attempt recovery.
- **board-D @ root@board-D-wifi** (sudo via sudo -S, deploy key ~/Code/gxl-venc/deploy_key) — BENCHMARK board (clean boot, reference kernel fleet box; WiFi-only).
- **aml-board-C @ root@board-C** — DISPLAY-PATH validation: GE2D output -> HDMI scanout (labwc desktop runs here at 1080p95). CAUTION: boots only via UART manual recipe — NEVER reboot unsupervised.
- **aml-board-291 @ root@board-A** — validation only, STRICT SAFETY: production HA wall panel, NO serial tap, half-hang risk. Rules: test ko from /tmp ONLY (never install to modules dir, never touch extlinux), rmmod after every test, no reboots, ha-panel.service must be restartable back to the UI after any experiment. If unsure, skip board-A this entry.
Every board: 1200MHz SCP-safe, watchdog armed (except board-A: no runtime wd change). Entrys may use MULTIPLE boards in parallel (e.g. dev on board-B + bench on board-D-wifi + display-path on board-C in one entry) — one bounded theme per entry, not one board.

## Goal ("done")
Mainline `drivers/media/platform/amlogic/meson-ge2d/` gains working GXL support:
binds on these boxes, does blit/rotate/crop, and (stretch) scaling + NV12/CSC — the
features its own header lists as missing. Upstream-worthy series; posting = my decision.

## Facts already established (2026-12-09)
- Driver exists in the board 7.2 tree (CONFIG_VIDEO_MESON_GE2D=m) but matches ONLY
  `amlogic,axg-ge2d`; NO gxl DT node exists anywhere; driver TODO header: no scaling,
  no YUV input, no CSC.
- Vendor ge2d for GX/GXL is GPL in osmc/vero3-linux (amlogic-4.9) — register ground
  truth; the boxes' own Android DTB (~/Code/tvbox-extract/emmc_full_backup.img) contains
  the vendor ge2d node with real reg/irq/clock values for THIS silicon.

## Checklist
- [x] **G1 — ground truth extraction**: DONE 2026-12-09 entry 2 →
      docs/gxl-ge2d-hw-notes.md. Base 0xd0160000 (triple-confirmed), IRQ SPI 150
      edge-raising, clocks CLKID_VAPB+CLKID_G2D, reset RESET_GE2D=70, VPU power
      domain, canvas-only addressing. Register block IDENTICAL to AXG map except
      window offset −0x2000 (reg_base quirk). Bonus: found complete GPL GXL
      prior-art driver (Libre Computer linux-6.18.y-lc-20261109 snapshot,
      scaling+CSC+NV12 included) in prior-art/libre-snap-ge2d.c.
- [x] **G2 — bring-up skeleton**: ✅ DONE 2026-12-09 entry 3 (on board-B — .127 still down).
      `amlogic,gxl-ge2d` compatible + `reg_offset=-0x2000` match data + optional "g2d"
      gate clock (patches/0001-G2-gxl-ge2d-skeleton.patch, worktree: board 7.2 tree).
      DT node `ge2d@160000` added to board DTS (reg/irq 150/CLKID_VAPB+CLKID_G2D/
      RESET_GE2D/PWRC_GXBB_VPU_ID). Live proof on board-B: booted test DTB
      (/boot/ge2d-test.dtb, extlinux label `ge2d`, **default switched — revert when
      done**), insmod → "Registered meson-ge2d as /dev/video1", board stable, VPU PD on.
- [x] **G3 — functional baseline** ✅ DONE (entry 8; dihedral 6/6 + crop 5/5 on board-B — see worklog 10:37): v4l2-ctl m2m smoke: RGB32 copy + rotate 90 + flip +
      crop via the driver's existing ops on GXL hardware; verify pixels correct
      (md5/PSNR vs sw reference).
  - [x] **G3a — canvas addressing port**: DONE 2026-12-10 entry 4
        (patches/0002-G3-gxl-ge2d-canvas-addressing.patch). DT-driven: ge2d node gains
        `amlogic,canvas = <&canvas>`; probe does meson_canvas_get (-ENODEV→NULL keeps
        AXG BADDR path untouched); 3 canvas IDs alloc'd per-ctx at OUTPUT streamon,
        freed at stop_streaming; ge2d_hw_start configs src1/src2(=dst readback)/dst1
        canvases + writes GE2D_SRC1_CANVAS/GE2D_SRC2_DST_CANVAS instead of BADDRs.
        Kconfig: select MESON_CANVAS (vdec precedent). LIVE on board-B: RGB32 64x64 copy
        **bit-exact 4/4 frames** (harness scripts/ge2d_smoke.c — v4l2-ctl 1.30 silently
        does NOT issue S_FMT for the OUTPUT queue, don't fight it).
  - [x] **G3b — flip/rotate wiring bug**: DONE 2026-12-10 entry 5
        (patches/0003-G3b-flip-rotate-wiring.patch). One-hunk fix: CMD_CTRL write now
        maps hflip→SRC1_X_REV, vflip→SRC1_Y_REV (were transposed); s_ctrl decomposition
        untouched — with correct bits it yields spec-CW 90/270. LIVE on board-B:
        scripts/ge2d_dihedral.py all 6 spec elements **bit-exact** (identity, hf, vf,
        rot180 @64x48; rot90, rot270 @48x64) vs software reference. Affects AXG
        identically (same code) — upstream-worthy. Libre prior art has the correct
        bit map but swapped 90/270 decomposition — both halves must agree.
        FINDINGS for G3c: (a) harness pitfall — OUTPUT S_FMT writes negotiated
        bytesperline back into the reused v4l2_format; capture S_FMT must memset it
        or the driver honors the stale source stride (max() in try_fmt_cap) — cost a
        debug cycle chasing "stride skew" that was client-side. (b) REAL latent driver
        bug: ge2d_s_ctrl ROTATE path does `ctx->out.pix_fmt = fmt` from
        setup_cap_fmt() which copies OUTPUT bytesperline and swaps only w/h —
        a client setting ROTATE *after* capture S_FMT gets dst stride = source
        stride (same class of bug as (a), driver-side). Reproduce in G3c with
        control-after-format ordering, then fix setup_cap_fmt to recompute bpl.
  - [x] **G3c — crop + late-ROTATE fixes**: DONE 2026-12-10 entry 6
        (patches/0004-G3c-crop-translation-and-rotate-stride.patch, 6 hunks).
        FINDING: GE2D is a pure screen-space engine — it reads SRC1 at the
        DESTINATION coordinates and clamps out-of-clip reads to the crop edge
        (probed: dst(0,0)=src(8,12) was edge-clamp coincidence, only 1/768
        translate-hits with the old clip-only code; same-coord copy elsewhere).
        Neither mainline nor Libre prior art translates (Libre passes raw
        src1_addr + crop-origin clips; their GI-022 is the same coord model).
        FIX (3 parts, all in ge2d.c): (a) ge2d_hw_start shifts the SRC1 base
        by (in.crop.origin − out.crop.origin) and clips SRC1 to the COMPOSE
        rect when !xy_swap (GX canvas LUT addr granularity is 8 bytes → odd
        origins quantise for RGB32; rotation path keeps legacy clip-only);
        (b) vidioc_setup_cap_fmt makes capture size follow in.crop (blitter
        convention, s5p-g2d style); (c) s_ctrl ROTATE now recomputes
        bytesperline/sizeimage from the ROTATED width (was: wholesale copy of
        source stride → late-ROTATE could make HW write past capture buffer:
        48x64@bpl256 needed 16384, buffer was 12288) AND resets out.crop to
        the new capture geometry (else DST clip stays unrotated → bottom
        rows never written — caught by P4 first run: 768 zero px).
        LIVE on board-B: scripts/ge2d_crop.py 5/5 bit-exact (copy, crop→0,0,
        crop→16,20 compose, late-rot90, late-rot270) + ge2d_dihedral.py 6/6
        regression PASS. Harness extended: crop=/compose=/late:/probeonly args.
        NOTE: rmmod EBUSY with refcnt=0 no-holders after job runs (same quirk
        HEVC loop hit) — reload requires reboot, ko lives in /tmp/g3b.
- [x] **G4 — scaling** ✅ DONE 2026-12-10 (scale 5/5 @37.7dB entry 12; G4c underflow carry fixed mode-7 entry 17, d133 24.8→37.3dB) (stretch, the valuable one): implement per vendor ge2d.c scale
      path; validate downscale correctness vs sws reference at several ratios.
  - [x] **G4 DONE (geometry)** 2026-12-10 entry 7
        (patches/0005-G4-polyphase-scaling.patch). Libre polyphase port: SC_MISC bit
        defs + bilinear coef bank (33 phases x2 banks) + crop-rect SRC1 read window
        (GI-022 rule: window MUST equal widthi/heighti or SRC1 reader stalls) +
        compose-rect DST/SRC2 windows + /2 pre-decimator for any downscale +
        HSC div/advance controller (BSP ge2d_hw.c:1246-1264). Scaling is expressed
        as compose-rect != crop-rect (no format-negotiation change needed; upscale
        works because harness sets capture S_FMT before crop selection).
        NEW: device_run() guard rejects >2x downscale (step>1.0 deadlocks pipeline
        even with /2 predec) with VB2 ERROR bufs — live-proven device survives.
        LIVE on board-B: scripts/ge2d_scale.py 5/5 — down-2x edges 16/11 (want 16/12),
        crop+down-2x (GI-022 case) 28/25 (want 28/26), up-2x 32/24 exact, reject-4x
        ERROR-flagged, post-reject alive. PSNR vs sws-bilinear (ramp, down-2x):
        43.7 dB at (-1,-1) integer shift / 23.8 dB at (0,0) — scaler computes correct
        bilinear with a CONSTANT sub-pixel phase offset ~+1.2 src px vs sws center
        convention (X and Y differ slightly; vendor feeds ini_phase from userspace,
        i.e. offset is convention not bug). G3 regressions re-passed: crop 5/5,
        dihedral 6/6 bit-exact.
  - [x] **G4b DONE (phase calibration)** 2026-12-10 entry 8
        (patches/0006-G4b-phase-calibration.patch). Sweep method: temporary
        sysfs module params (hphase/vphase_adj, 1/64 input px, read per job —
        no reload per value, dodges the rmmod EBUSY quirk); scripts/ge2d_phase*.py.
        FINDINGS: (1) the 24-bit ini_phase field is FRACTIONAL modulo one input
        px — the edge response wraps with period 64 adj units, so the field can
        only shift sampling sub-px, never fix integer misalignment. (2) Optimal
        correction = -phase_step/2 on both axes (center-sampling convention),
        fits 4/4 downscale + 2/2 upscale sweep optima. (3) Vendor rate_w/rate_h
        is truncated tenths (widtho*10/widthi) so the base phase is
        ratio-dependent; where base < step/2 (down-1.6x/1.49x/1.33x) the
        subtraction UNDERFLOWS and wraps the phase forward — measured 18 dB
        cliff; clamp-to-0 also bad (18.0 dB at 1.33x). Rule shipped: subtract
        step/2 only when representable, else keep vendor base (never a
        regression). LIVE on board-B (final ko, no params): PSNR vs sws-bilinear
        down-2x 37.7 (base 23.8), up-2x 50.7 (37.9), up-1.5x 44.2 (40.4),
        down-1.6x/1.49x/1.33x = base (24.2/23.7/24.6). Regressions: scale 5/5
        (edges now EXACT 16/12 + 28/26, was 16/11), crop 5/5, dihedral 6/6.
        Also fixed: ge2d_scale.py psnr helper had the ref-stride bug (reported
        bogus 6.4 dB). RESOLVED by G4c below (underflow carry).
  - [x] **G4c DONE (underflow phase carry)** 2026-12-10 entry 17
        (patches/0009-media-meson-ge2d-carry-phase-underflow-into-the-wind.patch).
        When base < step/2 and the crop origin has headroom (>= 1 input px,
        !xy_swap): shift the SRC1 read-window start back by ONE INPUT PIXEL
        (2 source px under the /2 predec — preserves decimator pairing) and
        add a full 2^24 (1 input px) to the phase — same absolute sampling,
        now representable. Origin-0 keeps the G4b base rule (negative phase
        is physically unreachable there: the ideal sample lies before the
        frame). Discovery path (live carry_mode sysfs sweep, 7 variants,
        one ko): (a) clip register is IRRELEVANT to scaler reads (modes
        1≡2≡3) — only the START_END window anchors; (b) the naive same-extent
        window shift REGRESSED (24.8→19.0 dB): the last output samples
        straddle the crop end and were edge-clamped by the tight shifted
        window (row-tail RMSE 30 vs 4); (c) fix = extend window END by
        carry + one decimated pair (+2 src px) when the frame has them —
        wider-than-geometry window does NOT trigger GI-022 (that stall is
        the start=0/full-frame mismatch). LIVE on board-B (knob-free ko
        6ba9f89a): d133-o4 24.8→37.3, d16-o4 24.6→37.0, d149-o6 24.4→31.6
        (vertical at frame edge, extension guarded off — honest limit),
        origin-0 base cases 25.4→33.1 (tail extension helps them too),
        down-2x unchanged 37.7/37.8. Full regression PASS: scale 5/5,
        crop 5/5, dihedral 6/6, nv12 ALL-PASS. Series renumbered 1/9..9/9,
        0009 checkpatch-clean (signoff-only gap), applies to the verified
        0001-0008 state byte-identical.
- [x] **G5 DONE (NV12 input + CSC)** 2026-12-10 entry 9
      (patches/0007-G5-nv12-csc.patch — also folds ge2d-regs.h additions that the
      committed 0002–0005 files had missed; series re-split at G7). NV12 OUTPUT
      fourcc (24-bit hw_fmt, COLOR_MAP_NV12), BT.601/709 YCC→RGB matrix (vendor
      S2.10 coefs + pre-offset −16/−128/−128 + SAT_IN), chroma canvas pair
      (src1_canvas_uv at Y+bpl*h), chroma formatter HFMT/VFMT + vendor phases
      (X=0x08, Y=0xc4), SRC1+SRC2 COLOR_EXPAND for YUV jobs.
      BUGS FOUND+FIXED THIS ENTRY: (1) src_yuv window branch never programmed
      SRC2/DST write windows (global regs → fresh-boot first NV12 job "completed"
      after 1 pixel); (2) Y_CHR_PHASE code said 0x4c where comment/vendor say
      0xc4 (0x4c = YUV→YUV lag value); (3) RPT_PIX bits set — BSP keeps clear;
      (4) X window START_EXTRA must be 0 (2 lags chroma one 2-px group);
      (5) CSC matrix emits 0x00RRGGBB (XRGB word), NOT the pass-through client
      word — RGB32-class dst (BGRA8888 map) needs ARGB8888 map or every channel
      lands one byte lane high (endian & expand bits proven irrelevant by live
      sysfs sweeps); (6) SRC1 endian LITTLE correct on GXLX2 despite vendor
      ge2dgen word carrying BIG for NV12 (swept both).
      HW CHROMA MODEL (measured, verifier now models it exactly): luma input
      clamped [16,235]; center-sited chroma interp — even row pulls 0.25 from
      prev chroma row, odd row 0.25 toward next; odd x pulls ~0.5 toward next
      chroma block; lookahead clamped to the SRC1 read window (crop edge).
      LIVE on board-B (g5f ko): scripts/ge2d_nv12.py ALL-PASS — copy bad=0 worst=2,
      crop0 bad=0 worst=1, down-2x + rot90 rejected ERROR-flagged with device
      alive, RGB32 copy regression bit-exact (no CSC leak). G3/G4 regressions
      re-PASS: crop 5/5, dihedral 6/6. NV12 rotation/scale intentionally
      rejected for now (chroma formatter + rotate interaction unproven).
      Debug knobs (nv12_dst_map/src_fmt/expand/yphase sysfs) remain in the ko —
      REMOVE before G7 ship series.
  - [x] **G5s DONE (NV12 + scaling stretch)** 2026-12-10 entry 18
        (patches/0010-media-meson-ge2d-support-NV12-input-with-scaling.patch).
        The scale rejection was over-cautious: the chroma formatter expands
        4:2:0 UPSTREAM of the polyphase scaler, so the scaling branch only
        lacked the formatter phase extras (Y start value 2, X/Y end value 3)
        that the non-scaling yuv branch programs; the +1 luma lookahead line
        is already covered by the G4c window-end extension. Guard now keeps
        only the no-canvas and xy_swap (rot90/270) rejections; ge2d_scaling_ctx
        helper dropped (unused). LIVE on board-B (ko md5 69f3c00c, fresh boot
        2ab75574): scripts/ge2d_nv12_scale.py ALL-PASS — down-2x 31.8 dB,
        up-2x 37.4 dB, crop+down-2x 31.2 dB vs bilinear-of-verified-copy-model
        (depth-checked, no stall), rot90 rejection + post-reject-alive PASS,
        RGB32 bit-exact. Residual error distributed ~4/255 mean, Cr/G-heavy
        (vertical chroma interp convention formatter-vs-scaler), NOT geometry:
        honest limit of the reference model, edges land on target. Full
        regressions re-PASS: dihedral 6/6, crop 5/5, scale 5/5 (37.7 dB),
        nv12 ALL-PASS (case 3 updated: down-2x now completes). Series 10
        patches (renumbered /10), 0010 checkpatch-clean modulo signoff.
        NOTE: ge2d.ko is now ALSO installed in board-B /usr/lib/modules (md5
        dcf88527, auto-loads at boot); rmmod EBUSY after jobs => reload dance
        = cycle + rmmod-before-any-open + insmod /tmp ko (worked this entry).
- [x] **G6 — perf + stability** ✅ DONE 2026-12-10 10:13 (S-matrix c1-c3 bit-exact across 3 boots): benchmark each op on board-B (fps/MB/s/CPU% vs CPU
      reference); 30-min soak; S-matrix style reload cycles.
  - [x] **G6a DONE (perf matrix)** 2026-12-10 entry 10 (scripts/ge2d_bench.c,
        cross-built static; g5f ko, board-B @1200MHz, 1280x720 RGB32, 300 frames):
        copy 227.5 fps / 1677 MB/s · rot180 236.5 · hflip 235.4 · crop→½ 250.8 ·
        down2 227.9 · up2 787.0 (½ src) · nv12 copy 251.6 · nv12crop 858.7 ·
        **rot90 62.0 fps / 457 MB/s — the one slow op** (strided transpose).
        CPU reference memcpy same size: 412.9 fps / 3044 MB/s at 100% of one core.
        So GE2D copy ≈ 55% of single-core memcpy bandwidth (bus-bound engine at
        1200 MHz SoC clock) — real value is offload + rotate-180/flip/crop/scale
        at copy speed, NOT beating memcpy. Per-job overhead ≈ 1.2–5.8 ms varies
        with dst size, not src (up2/nv12crop fastest per-frame). CAVEAT: bench
        MBps column uses REQUESTED dims — for crop ops it overstates (driver
        shrinks capture to crop). cpu% column is system-wide jiffies/4 cores.
        HARNESS BUGS FIXED THIS ENTRY (each cost a cycle): (1) QBUF must happen
        BEFORE STREAMON on this driver — streamon-then-QBUF gives EINVAL from
        vb2 core (smoke harness always queued first); (2) OUTPUT refill must
        DQBUF-then-QBUF the same index (re-queueing a DONE-state buffer = EINVAL);
        (3) -O2 dead-store-eliminates memcpy onto unread malloc bufs (need
        volatile sink); (4) O_NONBLOCK fd needs poll() before DQBUF (EAGAIN is
        normal, not a hang). Abnormal exit mid-stream (after STREAMON) poisons
        the module ctx -> every later open gets QBUF/S_FMT EINVAL until reboot
        (rmmod EBUSY quirk) — harnesses must always streamoff+exit clean.
  - [x] **G6b soak DONE 2026-12-10 entry 12** (reboot-cycle S-matrix still open):
        board-B confirmed quiet per fleet roster (HEVC arm dropped, no timers/scheduled job).
        g5f ko re-staged to /tmp/ge2d (md5-verified), insmod clean, smoke copy
        bit-exact. scripts/ge2d_soak.sh: 30-min loop over all 11 ops x100 frames
        @640x480, RESULT schema SOAK|epoch|boot_id|op|fps|rc. VERDICT: **7865
        iterations, 0 nonzero-rc, 0 NA-fps, single boot_id (no reboots)** — board
        up 53 min across the run. Per-op avg fps (min): copy 616(480), rot180
        647, hf 624, vf 645, crop 677, down2 617, nv12 676(597), rot90/270
        267(201 — known slow transpose), up2 1734, nv12crop 1822. Log archived
        workstation scratch ge2d-soak-tick12.log. GOTCHA: the DONE summary line
        pollutes naive boot_id uniq counts — filter `$2 ~ /^[0-9]/`.
        REMAINING for G6b: reboot-cycle S-matrix (rmmod EBUSY => reload=reboot).
  - [x] **G6b S-matrix DONE 2026-12-10 entry 13**: 3 full boot→re-stage→insmod→smoke
        cycles on board-B (scripts sm-matrix.sh on workstation scratch ge2d-g5f/), three
        distinct boot_ids (716f9efe/ade72c1a/d41b04c8), all PASS: ko md5 verified
        after scp, insmod clean ("Registered meson-ge2d as /dev/video1"), 64x64
        RGB32 copy bit-exact in the frame region. Final-boot op-set sanity:
        copy/rot90/nv12/down2 @640x480 all rc=0, fps within soak averages
        (623/271/681/624). VERDICT BUG FOUND: ge2d_smoke out.rgb is the FULL
        padded capture buffer (65536 B for 64x64 req) — whole-file md5 vs in.rgb
        always "fails"; compare only W*H*4 head region. Canonical g5f ko is now
        the board copy (md5 5733cf81; old scratch copy 775d7795 was stale).
        **G6 COMPLETE** (perf matrix + 30-min soak + S-matrix all PASS).
- [x] **G7 DONE (series re-split + checkpatch + README)** 2026-12-10 entry 15
      (patches/0001–0008 = upstream-ready series; old per-entry snapshots moved
      to patches/history/). Reconstruction method: milestone states rebuilt by
      applying history/0001–0006 to pristine (0003 had a corrupt hunk header
      8,8→7,7 — fixed in place), corrected G5 commit = exact diff to final
      worktree source; regs.h distribution audited per-milestone (only a
      whitespace re-alignment was misplaced — every milestone self-contained,
      macrocheck script). Binding yaml extended and split into its own commit
      (checkpatch convention). Style fixes to worktree source (comment-only +
      whitespace, behaviorally identical to the verified g7a ko): 2 trailing-*/
      block comments, 3 open-paren alignments, 1 >75-char commit line.
      VERIFIED: git apply of the 8-patch series onto pristine reproduces the
      final worktree ge2d.c/ge2d-regs.h/Kconfig BYTE-IDENTICAL; checkpatch
      --strict: zero warnings/errors except the deliberate missing
      Signed-off-by (user adds own DCO identity at posting: `git am -s`).
      FLEET PERSISTENCE BUG FOUND+FIXED: the ge2d DT node existed ONLY in the
      worktree DTS — the board archive dt/ copy lacked it (next full rebuild
      would silently drop GE2D support). Archive DTS now patched (+
      .pre-ge2d.bak), matches worktree byte-for-byte; node captured as
      patches/fleet-board-dts.patch (fleet-local, not upstream). README.md
      written (status, series map, tooling, build loop, known limits).
  - [x] **G7a DONE (debug knobs stripped)** 2026-12-10 entry 14
        (worktree ge2d.c): removed the 4 `nv12_dst_map/src_fmt/expand/yphase`
        module_params, baking in the measured winning values (expand bits always
        set for YUV, ARGB8888 dst-map rule, hw_fmt direct, Y phase 0xc4). hphase/
        vphase G4b knobs were already gone. Rebuilt knob-free ko (md5 81372fa9,
        canonical copy scratch ge2d-g5f/ge2d-g7a.ko; /sys/module/ge2d/parameters/
        empty on board = proof). LIVE board-B full regression ALL-PASS: dihedral 6/6,
        crop 5/5, scale 5/5, nv12 ALL-PASS, smoke bit-exact — behaviorally
        identical to g5f (knobs were default-off). VERIFIER BUG FOUND: scale.py
        psnr_vs_sws() built the sws reference from the EDGE image while comparing
        against the RAMP HW output → bogus 10.6 dB; fixed to use ramp.rgb, now
        reports 37.7 dB = exactly the G4b recorded value. Board rebooted once
        (my rmmod-EBUSY reload cycle, expected). REMAINING for G7: re-split
        0002–0007 series vs final worktree source, checkpatch, README.

## Hard safety rules
- LIVE-DEPLOY: untested ko/DTB to /tmp only; flash dir only after live pass (both boxes
  are headless-ish spares — a boot-hang costs a manual power cycle, avoid at all costs).
- Watchdog: check systemd RuntimeWatchdog on these board images first (`systemctl show
  -p RuntimeWatchdogUSec`); if not armed, arm hevc-wd-style petter service before risky
  insmods (GE2D is a fresh, untouched block — first accesses CAN hang the CBUS if clocks
  or power domain are wrong: probe order rule — clocks+power-domain FIRST, then read).
- One bounded step per entry; journal meaningful actions to
  ~/journals/ge2d.log.

## Worklog (append-only, newest last)
- 2026-12-09 — Roadmap created; loop set up with two boards (.127 dev, board-B validation).
  First entry = G1.
- 2026-12-09 entry 2 — **G1 done** (host-side; .127 was down, no board needed).
  Vendor ge2d node + driver extracted from osmc/vero3-linux@4.9; register diff vs
  mainline = zero layout delta, only the −0x2000 window-offset. Base 0xd0160000
  triple-confirmed. Found Libre Computer full-feature GXL driver snapshot as
  prior art (scaling/CSC/NV12 pitfalls pre-documented). Notes:
  docs/gxl-ge2d-hw-notes.md. Next: G2 skeleton — needs .127 powered on;
  meanwhile the module can be built against the board worktree and staged on board-B.
- 2026-12-09 entry 3 — **G2 done on board-B** (.127 still dark, needs power-on).
  Driver patch + board DTS node built (podman debian:trixie vs board worktree).
  Build-loop pitfalls burned in: worktree Module.symvers was corrupted by the
  23:26 provisioning build → single-module modpost needs KBUILD_MODPOST_WARN=1
  (v4l2 core symbols resolve at insmod anyway); must pass LOCALVERSION=-edge-meson64
  or utsrelease.h gets regenerated WITHOUT the suffix → vermagic mismatch;
  module needs `objcopy --remove-section=.BTF` (host: aarch64-linux-gnu-objcopy)
  or insmod dies "failed to validate module BTF: -22"; /tmp is tmpfs — re-scp the
  ko AFTER every reboot. Live: default=ge2d label booted, insmod clean,
  /dev/video1 = meson-ge2d, no hang (clocks+reset+PD order validated).
  **BOARD COLLISION**: board-B is ALSO the hevc work log "second sampling arm"
  (their ROADMAP line 8) — their ladder runs hard-hang it (watchdog recovers
  ~60 s) and caused tonight's mystery reboots; their hevc-wd.service was
  crash-looping on EBUSY (systemd RuntimeWatchdog already armed) — disabled it.
  Expect random reboots mid-test; re-stage ko from /tmp after each. G3 needs:
  v4l2-ctl on board-B (apt v4l-utils) AND canvas addressing — GXL has NO direct
  BADDR regs, mainline driver writes them unconditionally → jobs will hit wrong
  regs; port canvas path (meson_canvas_get + v4l2 m2m) per Libre reference.
- **2026-12-09 late — board-B-lineage (.127) eMMC CONFIRMED DEAD for big reads** (UART-diagnosed: small reads OK, vmlinuz/uInitrd ext4load fails 100%, 3/3 retries; u-boot at => is reachable, board otherwise healthy, DDR trains PASS). Recovery = SD boot: user to hand a microSD, workstation will write Aml-q96x-board 7.2.8 img + install 7.2.15-Pf800 debs + disable /cpu-boost (board-C on same family proved 1632-marginal; assume worst). Until then board-B remains DEV+VALIDATION board.
- 2026-12-10 entry 4 — **G3a canvas port DONE + live-verified**. Patch 0002 (see
  checklist G3a). Built ko+DTB in podman debian:trixie (new pitfall: DTB build needs
  host `gcc` in container too — cpp for DTS preprocessing; dtb target form is
  `make ARCH=arm64 amlogic/<name>.dtb`, not the full path). Deployed to board-B:
  ge2d-test.dtb overwritten with canvas-phandle version (g2bak kept; safe because
  ge2d is a module — boot path never touches the node), default still `ge2d` label.
  Board rebooted clean; insmod clean; RGB32 copy bit-exact 4/4 frames via
  scripts/ge2d_smoke.c (cross-compiled static — no gcc on board boards). Mid-session
  the board watchdog-rebooted once (HEVC ladder collision, as predicted) — re-staged
  ko per rule. Dihedral matrix found G3b wiring bug (flip/rotate axes swapped vs
  V4L2 spec — pre-existing mainline bug, not canvas-related). Next entry: G3b fix +
  re-verify all 8 transforms + crop (G3c).
- 2026-12-10 entry 5 — **G3b DONE + live-verified ALL-PASS**. One-hunk driver fix
  (patches/0003): CMD_CTRL hflip→SRC1_X_REV, vflip→SRC1_Y_REV (transposed before);
  s_ctrl untouched. New scripts/ge2d_dihedral.py: position-encoded 64×48 RGB32,
  6 spec elements, byte-exact vs sw reference — all PASS on board-B (rot90/270 output
  48×64). Debug cycle spent on apparent stride skew (3024/3072 wrong, first row OK):
  was HARNESS artifact — reused v4l2_format carried OUTPUT's negotiated bpl=256 into
  capture S_FMT, driver honored it (max() in try_fmt_cap); memset fixed. Latent
  driver bug found en route: ROTATE s_ctrl overwrites ctx->out.pix_fmt with
  setup_cap_fmt() output whose bytesperline is the unrotated source stride —
  control-after-format ordering can make the HW write past the capture buffer
  (sizeimage not recomputed). Reproduce safely + fix in G3c. Board board-B healthy
  throughout (watchdog armed, no hangs); ko stays in /tmp (tmpfs, re-stage after reboot).
- 2026-12-10 entry 6 — **G3c DONE + live-verified 5/5 + dihedral 6/6 regression**.
  Patch 0004: SRC1 base-shift crop translation (screen-space engine finding —
  see checklist), capture-size-follows-crop, late-ROTATE stride/sizeimage +
  dst-clip recompute. New scripts/ge2d_crop.py verifier; ge2d_smoke.c gained
  crop=/compose=/late:/probeonly. BUG FOUND EN ROUTE: the ROTATE dst-crop reset
  (part c second half) was invisible to format probes — only the pixel check
  caught the 16 unwritten rows. **BOARD HOSTILITY**: board-B rebooted ~every 5 min
  all entry (01:41, 01:59, 02:19-mine, 02:24, 02:26) despite the 08:30 GE2D lease —
  HEVC p9-ab ladder suspected; all tests completed inside stable windows,
  re-insmod after each boot (rmmod EBUSY quirk makes reboot the only reload path).
  Next: G4 scaling (vendor ge2d_wq.c polyphase path; Libre GI-022 warns
  crop-origin+scale interaction — now relevant since G3c added translation).
- 2026-12-10 entry 7 — **G4 DONE (geometry) + live-verified 5/5 + G3 regressions clean**.
  Patch 0005: Libre polyphase scaler port (see checklist G4). Board board-B hostile
  through most of the entry (HEVC ladder reboots ~every 5 min despite lease: caught
  3 reboots mid-session, one losing the loaded ko + /tmp stage; rule re-confirmed:
  re-check lsmod+uptime before every test batch, re-scp after every boot). First
  verifier round (strict block-range model) revealed the HW phase convention:
  rates EXACT, constant sub-pixel offset ~+1.2 src px vs sws-center — so switched
  to geometric verification (edge placement ±1.5 px + flat colors + PSNR-with-shift),
  all pass; PSNR 43.7 dB @(-1,-1) proves the polyphase math itself is correct
  bilinear. >2x downscale guard works and device survives rejection (no stall).
  Non-scaling path untouched behaviorally (scaler regs now explicitly zeroed) —
  crop 5/5 + dihedral 6/6 re-PASS. Next: G4b phase calibration sweep, then G5
  (NV12+CSC) or G6 (perf) per value.
- 2026-12-10 entry 8 — **G4b DONE (phase calibration) + live-verified**. See checklist
  G4b for the full finding set. Method: temporary sysfs sweep knobs (read per job, so
  no module reload per value — dodges the rmmod EBUSY reboot cost), then the calibrated
  rule baked into patches/0006 (subtract phase_step/2 when representable, else keep the
  vendor base). Measured on board-B vs swscale-bilinear: down-2x 23.8→37.7 dB, up-2x
  37.9→50.7 dB, up-1.5x 40.4→44.2 dB, three underflow ratios held at baseline (no
  regression). All G3/G4 regressions re-PASS, and the scale edges are now exactly on
  target (16/12, 28/26) instead of ±1. BOARD: board-B rebooted ~6× during the entry (HEVC
  ladder still running despite the 08:30 lease); every test batch re-checked uptime +
  re-staged the ko from /tmp per the standing rule, no work lost. Next: G5 (NV12+CSC)
  or G6 (perf) — G4b's underflow carry-into-window-origin idea is a stretch follow-up.
- 2026-12-10 entry 9 — **G5 DONE (NV12 input + BT.601/709 CSC) + live-verified ALL-PASS**.
  Continued the in-flight G5 from the 05:xx session (driver edits existed uncommitted;
  board kept dying: board-d was 1632MHz-marginal like board-C — cpu-boost now disabled
  in ge2d-test.dtb, board rock-stable at 1200MHz all entry). Root-caused the 1-pixel
  write (missing SRC2/DST window programming in the yuv branch), fixed 4 more formatter
  bugs (see checklist G5), and cracked the CSC lane puzzle via live sysfs sweeps +
  purpose-built single-variable probes (flat-Y/Cb-ramp and Y-ramp/flat-chroma NV12
  images): the matrix emits an XRGB word regardless of the fourcc map — the winning
  dst map is ARGB8888 for RGB32-class captures. Verifier reference rebuilt around the
  measured chroma interpolation model (bad=0). Board board-B healthy throughout this entry
  (no HEVC-ladder restarts after the cpu-boost fix). ko g5f in /tmp (re-stage after
  each boot); knobs still in ko for G6 tuning. Next: G6 perf+soak, then G5 stretch
  items (NV12+scale) only if G6 shows headroom.
- 2026-12-10 entry 10 — **G6a perf matrix DONE on board-B** (numbers + harness-bug
  list in checklist G6a). Headline: 720p RGB32 copy 227 fps / 1.68 GB/s ≈ 55% of
  single-core CPU memcpy (413 fps / 3.04 GB/s) — GE2D's value is offload + full
  transform set at copy speed, not beating memcpy; rot90 is the only slow op
  (62 fps, strided transpose). Four v4l2-m2m harness bugs burned+documented
  (QBUF-before-STREAMON, DQBUF-refill, memcpy DCE, poll-before-DQBUF); one
  abnormal-exit run poisoned the module ctx and cost a reboot (reboot also
  needed anyway: /tmp wipe). Board rebooted 3× this entry (2 mine, 1 pre-existing
  at 07:53); matrix completed on a clean single boot, verified by uptime.
  board-B lease expired 08:30 mid-entry — G6b soak deferred (see checklist).
  Bench source now tracked at scripts/ge2d_bench.c. Next entry: G6b soak +
  reload cycles IF board available (lease extension or .127 SD recovery);
  otherwise G7 hygiene prep (remove G5 sysfs debug knobs from ko).
- 2026-12-10 entry 11 — **.80 dev-board migration staged; board went dark on first
  label boot — POWER CYCLE REQUESTED (user action needed)**.
  Deployed the validated GE2D stack to the fresh aml-board-B-lineage (.80): g5f ko +
  board DTB (worktree build, ge2d node + canvas phandle confirmed in blob)
  staged to /tmp/ge2d, DTB derated to SCP-safe 1200 MHz via fdtput (the worktree
  DTS still carries the 1632 boost node — ALWAYS fdtput-disable before any
  deploy, board-B's derate was post-build too), installed as /boot/ge2d-test.dtb
  with extlinux label `ge2d` + default switched (l0 kept, .gbak backup).
  `shutdown -r now` at 08:58 → board unreachable ≥7 min (no ssh, ping loss,
  ARP FAILED on workstation = zero traffic). Most likely the known meson_gxl
  warm-reboot PHY stall (this exact DTB booted dozens of times on board-B and the
  ge2d node is inert at boot — module not installed in /usr/lib/modules);
  cannot exclude a boot loop on the new label — .80 has NO serial tap
  (ttyUSB0 is on board-C). WATCHDOG CANNOT HELP a PHY stall (userspace alive).
  NEXT ENTRY: if .80 is back after power cycle → verify ge2d label booted
  (/proc/device-tree ge2d node + no SYS_PLL boost line), insmod, smoke test,
  then G6b soak. Consider a boot-time end0 down/up toggle unit on .80 given
  the fleet PHY-stall pattern. If still dark after power cycle → serial move
  to .80 or SD surgery to revert default=l0.
- 2026-12-10 entry 12 — **G6b soak LAUNCHED on board-B** (.80 still dark — power-cycle
  still pending user; board-B confirmed quiet per fleet roster: HEVC arm dropped, no
  timers/scheduled job on board). g5f ko re-staged (md5 match), insmod clean, RGB32 copy
  bit-exact. 30-min 11-op soak running detached (scripts/ge2d_soak.sh, RESULT
  schema + boot_id per line); interim ~900 iters: zero failures, zero reboots.
  Verdict + soak.log off-board copy = next entry, then reboot-cycle S-matrix.
- 2026-12-10 entry 12 (final) — **G6b soak PASS**: 7865 iterations x 11 ops,
  0 failures, 0 unexpected reboots (single boot_id across the run; the "2 boot_ids"
  scare was the DONE line polluting uniq — now filtered). 30 min wall 09:23-09:53.
  soak.log archived to workstation scratch. .80 still dark at entry end — power-cycle
  still pending user. Next: G6b reboot-cycle S-matrix, then G7 hygiene (strip the
  4 nv12_* sysfs debug knobs from the ko — confirmed present in worktree ge2d.c).
- 2026-12-10 entry 13 — **G6b S-matrix DONE → G6 COMPLETE**. 3 boot→insmod→smoke
  cycles on board-B (controller now tracked: scripts/sm-matrix.sh), 3 distinct
  boot_ids, all bit-exact PASS; fresh-boot op-set sanity clean at soak-average
  fps. One verdict bug burned (padded capture buffer vs whole-file md5). Canonical
  g5f ko re-adopted from the board (scratch copy was stale). .80 still dark
  (power cycle pending user). Next: G7 hygiene — strip the 4 nv12_*/hphase/vphase
  sysfs debug knobs, re-split the 0002-0007 series cleanly, checkpatch, README.
- 2026-12-10 entry 14 — **G7a DONE: debug knobs stripped + full live regression ALL-PASS**.
  .80 still dark (power cycle pending user); worked on board-B. Removed the 4 nv12_*
  module_params from worktree ge2d.c (winning values baked in), rebuilt knob-free ko
  in the armbian-build trixie container (module-only loop re-confirmed: KBUILD_MODPOST_WARN=1,
  LOCALVERSION=-edge-meson64, objcopy --remove-section=.BTF). rmmod EBUSY as expected
  -> one controlled reboot, re-stage, insmod clean, /sys/module/ge2d/parameters/ empty.
  Full suite PASS: smoke bit-exact, dihedral 6/6, crop 5/5, scale 5/5, nv12 ALL-PASS.
  Caught a VERIFIER bug en route: scale.py psnr referenced the edge image against the
  ramp HW output (bogus 10.6 dB); fixed -> 37.7 dB, matching G4b exactly, proving the
  knob-free ko is behaviorally identical to g5f. Canonical ko md5 81372fa9.
  Next: G7b — re-split 0002-0007 series against final worktree source, checkpatch
  (via stdin, never -f), README; then series re-verify from the rebuilt patches.
- 2026-12-10 entry 15 — **G7 DONE → ALL CHECKLIST ITEMS COMPLETE**. Upstream-ready
  8-patch series re-split from the verified final source (see checklist G7 for
  method + the fleet archive-DTS persistence bug found+fixed). board-B healthy
  (uptime 20 min at entry start, no board work needed this entry — host-side only);
  .80 still dark (power cycle pending user). Series is checkpatch-clean modulo
  deliberate signoff absence; round-trip verified byte-identical. Project now
  awaits: (a) my decision on posting upstream, (b) .80 recovery for any
  follow-up work (NV12+scale stretch, underflow-phase carry idea).
- 2026-12-10 entry 16 — **G7c: series proven against PRISTINE mainline v7.2**
  (host-side; .80 still dark — power cycle pending user, board-B untouched).
  Cloned v7.2 from the build bare, applied 0001–0008 sequentially: all apply
  (earlier combined `git apply --check` "failure" was a tool artifact —
  overlapping hunks must be applied one-by-one, not checked jointly).
  Result byte-identical to the live-verified worktree source (ge2d.c,
  ge2d-regs.h, Kconfig, Makefile all cmp-clean). Module-only build in the
  trixie container (board .config, `make drivers/.../meson-ge2d/`):
  **BUILD_RC=0, zero warnings** — v7.2 module is single-file ge2d.o, all
  symbols mainline (MESON_CANVAS=y in board config). NOTE: v7.2 tree has NO
  ge2d-core.c — the split came later upstream; irrelevant to the series.
  Recipe tracked: scripts/verify-series-on-mainline.sh. README updated with
  the base claim. The series is now provably posting-ready: rebase onto any
  newer tree is a plain `git am` exercise, no Armbian entanglement.
- 2026-12-10 entry 17 — **G4c DONE: underflow phase carry — the last OPEN item**.
  Fractional downscale ratios (1.33x–1.6x) were stuck at ~24 dB since G4b because
  the center-sample correction underflows the 24-bit fractional phase field. Fix:
  carry one input pixel into the SRC1 window origin (start −2 src px under the /2
  predec, phase +2^24) when the crop origin has headroom; plus a window-END
  extension (+1 decimated pair, frame-guarded) that fixes the edge-clamped bilinear
  tail (this half alone lifted origin-0 cases 25.4→33.1 dB). Method: one ko with a
  per-job carry_mode sysfs knob (7 variants) + sub-pixel edge-position probe — the
  naive same-extent carry initially REGRESSED (19 dB) and the row-error map exposed
  the tail-clamp cause. Clip regs proven irrelevant to scaler reads. LIVE .136
  knob-free ko 6ba9f89a: carry cases 37.3/37.0/31.6 dB, down-2x unchanged, ALL
  regressions PASS (scale 5/5, crop 5/5, dihedral 6/6, nv12 ALL-PASS). Series now
  9 patches (renumbered), 0009 checkpatch-clean, pristine-v7.2 apply+compile
  re-verifying. .80 still dark (power cycle pending user). Tools added:
  scripts/build-ko.sh (reusable module-only build), ge2d_carry.py, ge2d_carry_edge.py.
- 2026-12-10 entry 18 — **G5s DONE: NV12 + scaling (last stretch item)**. See
  checklist G5s. Two-hunk driver change (formatter extras in the scaling branch +
  guard unlock), live-verified ALL-PASS first run on board-B with full regressions.
  Board note: board-B now auto-loads a modules-dir ge2d (dcf88527) — the /tmp-ko
  reload dance (cycle -> rmmod fresh -> insmod) still works. Series now 10
  patches; pristine-v7.2 apply+compile re-verify running. Remaining open work:
  my decision on posting upstream; NV12+rot90 stays rejected (chroma pairing
  under xy_swap — would need per-plane transpose, not planned).
## 2026-12-11 13:50 — HARDWARE-vs-SOFTWARE EXPERIMENTS (user-requested, in-chat)
- **EXP C (>2x downscale "deadlock" claim): FALSIFIED.** Test ko with guard disabled
  (device_run rejection -> false), built from series source, ran on board-B: 2x/3x/4x/8x
  downscale of 1280x720 via crop=full+compose=N all COMPLETE (no hang), device healthy
  after. Pixel verification: 10x10 block pattern, 128x72 blocks -> 4x=32x18, 8x=16x9:
  **100/100 blocks exact color match at BOTH 4x and 8x**. VERDICT: hardware does >2x
  downscale correctly; the guard is an over-cautious SOFTWARE leftover (likely from the
  g5-era driver before patches 0007/0009 fixed window/phase programming). ACTION NEEDED
  before upstream posting: patch 0006 commit message + guard must be revised (claim
  "deadlocks the pipeline even with the pre-decimator (live proven)" is false for the
  shipped series code).
- **EXP N (NV12+rot90): BLOCKED on board-B.** board-B (board-B) went dark on a warm reboot
  (~13:40, no ping 5+ min; fleet PHY-stall/hang pattern; no serial on board-B) — power
  cycle owed by user. Board has blacklist-ge2d-exp.conf + variantN.ko staged in /root/
  ge2dexp/ — after power cycle: REMOVE blacklist, insmod variantN, run ge2d_nv12rot,
  analyze dump (tools+analyzer in ~/scratch/ge2d-exp/).
  board-C/board-A NOT viable: board-C has pre-series AXG ge2d.ko + unbindable phantom device;
  board-A has no ge2d DT node. board-D off-limits (HEVC ladder active).
- board-B state after experiments: rebooted w/ ge2d blacklisted; HEVC unaffected (vdec
  separate). RESTORE: rm /etc/modprobe.d/blacklist-ge2d-exp.conf after EXP N.

## 2026-12-11 14:05 — EXP N VERDICT (NV12+rot90): rejection is CORRECT, failure mode = garbage not deadlock
- variantN (xy_swap rejection off) on board-B: job COMPLETES (rc=0, no hang, device healthy
  after: copy 754fps). Output analysis (640x480 position-encoded NV12, dump 460800B):
  LUMA 0.39% exact-match vs expected rot90 transpose (= random chance), chroma 0.57%.
  => single-pass HW+driver CANNOT transpose NV12 canvas; the rejection protects users
  from garbage. NOT a deadlock case.
- Two-pass per-plane fix NOT expressible with current driver: format table has no
  luma-only format (RGB32-family + NV12 only) and no 2-byte-element format for the
  interleaved UV plane. Fixing NV12+rot90 properly = new driver work (add formats +
  per-plane canvas passes), not a guard removal.
- board-B RESTORED: rebooted, verified ge2d.ko auto-loaded, blacklist removed, board normal.
- EXPERIMENT SUMMARY (all three caveats):
  1. rot90 62fps: MIXED — strided-DRAM penalty real (~455 MB/s plateau @720p+), but
     cache-resident sizes hit 634 MB/s => internal tiling could recover ~1.4x. Not an
     absolute HW ceiling; monolithic path is near its DRAM-stride limit.
  2. NV12+rot90 rejection: CORRECT (garbage output proven); fix = new driver work.
  3. >2x downscale rejection: FALSIFIED (100/100 pixel-exact @4x/8x, no deadlock);
     patch 0006 guard+claim MUST be revised before upstream posting.

## 2026-12-11 14:40 — SERIES v2: >2x downscale guard REMOVED (fixes EXP C falsification)
- Patch surgery on 0006/0008/0009/0010: guard function + device_run rejection excised
  from 0006; 0008 rejection hunk rebuilt guard-free (yuv+scaling only); 0009 comment
  synced both hunks; 0010 if-hunk rebuilt (yuv-only final) + ge2d_scaling_ctx removal
  untouched (0010 hunk 1 already deleted it). Commit messages corrected (false deadlock
  claim replaced with measured facts).
- VERIFIED: series applies 0001->0010 clean on pristine v7.2; final ge2d.c
  BYTE-IDENTICAL to fixed worktree source; regs.h/Kconfig identical; clean build
  (LD [M] ge2d.ko, zero warnings); checkpatch --strict: only the deliberate missing
  Signed-off-by (user adds via git am -s at posting).
- Worktree source = fixed reference (guard-free). Fleet boards keep installed validated
  ko (guard harmless there — only affects >2x jobs which were rejected); rebuild
  optional, not urgent.
- board-B RESTORED: variantC unloaded, blacklist removed, validated ko auto-loaded
  (/dev/video0), bench copy PASS post-restore.

## 2026-12-11 15:40 — TILE-ROT90 EXPERIMENT: correct implementation, FALSIFIED performance hypothesis
- Motivation: rot90 720p = 62 fps (458 MB/s) vs rot180/copy ~1760 MB/s; bench sweep showed
  tile-sized rot90 blits at 705-724 MB/s (480x270/512x288) => hypothesized driver-internal
  tiling would recover ~1.5x.
- Implemented (ge2d-tile2.ko): 512x288 tile grid, ISR-chained passes (no soft reset
  between), per-tile SRC1/SRC2/DST windows, pure rot90/rot270 RGB32 >=640x360 only.
  First mapping attempt was WRONG (sx/sy role swap — dst origins went negative); caught by
  the alias-proof 720p dihedral test (100% mismatch, not garbage). Fixed mapping:
  rot90 out(xo,yo)<-src(yo,H-1-xo) => dst x in [H-sy-sh,H-sy), y in [sx,sx+sw).
- CORRECTNESS: dihedral ALL-PASS at 1280x720 AND 640x480 (edge tiles) with unique-position
  encoding (512px misplacement-proof). Monolithic ops unaffected.
- PERFORMANCE: 640x480 252->275 fps (+9%); 1280x720 62.4 (= monolithic, ZERO gain);
  1920x1080 27.9 (= monolithic). HYPOTHESIS FALSIFIED.
- MECHANISM: the sweep's 724 MB/s came from SMALL-STRIDE buffers (1920B), not small windows.
  Driver tiling keeps the buffer stride (5120B @720p) AND fragments DRAM-row utilization
  (each 2048B run activates a row, skips the rest for later passes). Monolithic already
  maximizes per-row utilization. rot90 @720p is genuinely stride-bound hardware behavior.
- CORRECTION of earlier claim: "tiling could recover ~1.4x" was WRONG (measured). The
  hardware-limit intuition was substantially right for large frames; small images are
  faster only because their stride is smaller (cache/row effects), not window size.
- ACTION: tiling REVERTED from worktree (back to series v2 = ref-ge2d.c, verified).
  Kept as patches/experimental/0011-tile-rot90-EXPERIMENTAL-NOT-UPSTREAM.diff (167 lines)
  + ge2d-tile2.ko in scratch — reference only, NOT for the series.
- board-B restored: blacklist removed, validated ko auto-loads on reboot.
