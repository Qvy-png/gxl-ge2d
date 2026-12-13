#!/bin/bash
# Module-only build of meson-ge2d against the rouge 7.2 worktree.
# Recipe burned in over ticks 3/14: KBUILD_MODPOST_WARN (clobbered symvers),
# LOCALVERSION must match the running kernel's suffix, BTF section must go.
# usage: build-ko.sh <out-ko-path>
set -e
WT=/home/qvy/Downloads/aml-x96q-rouge-905l/cache/sources/linux-kernel-worktree/7.2__meson64__arm64
OUT=${1:-/tmp/ge2d.ko}
podman run --rm --security-opt label=disable -v "$WT":/k:z debian:trixie bash -c '
  set -e
  apt-get -qq update >/dev/null
  apt-get -qq -y install build-essential gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu >/dev/null 2>&1
  cd /k
  make -j32 ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION=-edge-meson64 \
      CONFIG_DEBUG_INFO_BTF= CONFIG_DEBUG_INFO_BTF_MODULES= \
      KBUILD_MODPOST_WARN=1 M=drivers/media/platform/amlogic/meson-ge2d modules 2>&1 | tail -6
  aarch64-linux-gnu-objcopy --remove-section=.BTF drivers/media/platform/amlogic/meson-ge2d/ge2d.ko
  cp drivers/media/platform/amlogic/meson-ge2d/ge2d.ko /k/.ge2d-built.ko
'
cp "$WT/.ge2d-built.ko" "$OUT"
rm -f "$WT/.ge2d-built.ko"
md5sum "$OUT"
echo BUILD-OK
