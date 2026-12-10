#!/bin/bash
# Compile-test the G7 series against PRISTINE mainline v7.2:
# ge2d-clean10 = full v7.2 checkout with the 10-patch series applied
# (verified byte-identical to the live worktree source).
set -e
SRC=/home/qvy/.hermes/cache/scratch/ge2d-clean10
WT=/home/qvy/Downloads/aml-x96q-rouge-905l/cache/sources/linux-kernel-worktree/7.2__meson64__arm64
cp $WT/.config $SRC/.config
podman run --rm --security-opt label=disable -v $SRC:/k:z debian:trixie bash -c '
  set -e
  apt-get -qq update >/dev/null
  apt-get -qq -y install build-essential gcc-aarch64-linux-gnu flex bison libssl-dev bc rsync kmod >/dev/null 2>&1
  cd /k
  make olddefconfig ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- >/dev/null
  make -j32 modules_prepare ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION=-cleantest >/dev/null
  make -j32 ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION=-cleantest \
      KBUILD_MODPOST_WARN=1 M=drivers/media/platform/amlogic/meson-ge2d modules 2>&1 | tail -15
  ls -la drivers/media/platform/amlogic/meson-ge2d/ge2d.ko && echo COMPILE-TEST-PASS
'
