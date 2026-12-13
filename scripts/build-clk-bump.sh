#!/bin/bash
# build clk_bump.ko against the rouge 7.2 worktree (same recipe as build-ko.sh)
set -e
WT=/home/qvy/Downloads/aml-x96q-rouge-905l/cache/sources/linux-kernel-worktree/7.2__meson64__arm64
podman run --rm --security-opt label=disable -v "$WT":/k:z -v "$PWD":/p:z debian:trixie bash -c '
  set -e
  apt-get -qq update >/dev/null
  apt-get -qq -y install build-essential gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu bc libelf-dev dwarves >/dev/null 2>&1
  cd /k
  make -j32 ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION=-edge-meson64 modules_prepare >/dev/null 2>&1 || true
  mkdir -p /m && cp /p/clk_bump.c /m/Makefile_x /m/ 2>/dev/null || true
  cp /p/clk_bump.c /tmp/ 2>/dev/null
  cd /m && printf "obj-m += clk_bump.o\n" > Makefile && cp /p/clk_bump.c .
  make -C /k ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION=-edge-meson64 M=/m modules 2>&1 | tail -3
  cp /m/clk_bump.ko /p/clk_bump.ko
'
md5sum "$PWD/clk_bump.ko"
echo BUILD-OK
