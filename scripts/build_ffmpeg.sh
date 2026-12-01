#!/usr/bin/env bash
# Biên dịch ffmpeg arm64 (Android) gọn nhẹ, không phụ thuộc thư viện ngoài.
# Cần: Android NDK (GitHub runner có sẵn). Kết quả: ./ffmpeg_arm64.bin
set -euo pipefail

FF_VER="${FF_VER:-6.1.1}"
API=26
NDK="${ANDROID_NDK_LATEST_HOME:-${ANDROID_NDK_ROOT:-${ANDROID_NDK_HOME:-}}}"
[ -d "$NDK" ] || { echo "Không tìm thấy Android NDK (ANDROID_NDK_LATEST_HOME)"; exit 1; }
TC="$NDK/toolchains/llvm/prebuilt/linux-x86_64"
OUT="$(pwd)"

echo "== NDK: $NDK"
curl -fL --retry 3 -o /tmp/ffmpeg.tar.xz "https://ffmpeg.org/releases/ffmpeg-${FF_VER}.tar.xz"
rm -rf /tmp/ffsrc && mkdir /tmp/ffsrc && tar -xf /tmp/ffmpeg.tar.xz -C /tmp/ffsrc --strip-components=1
cd /tmp/ffsrc

./configure \
  --prefix=/tmp/ffout \
  --enable-cross-compile --target-os=android --arch=aarch64 --cpu=armv8-a \
  --cc="$TC/bin/aarch64-linux-android${API}-clang" \
  --cxx="$TC/bin/aarch64-linux-android${API}-clang++" \
  --ar="$TC/bin/llvm-ar" --nm="$TC/bin/llvm-nm" \
  --ranlib="$TC/bin/llvm-ranlib" --strip="$TC/bin/llvm-strip" \
  --enable-pic --disable-shared --enable-static \
  --disable-doc --disable-htmlpages --disable-manpages --disable-podpages --disable-txtpages \
  --disable-ffplay --disable-ffprobe --disable-avdevice --disable-debug \
  --disable-autodetect --disable-symver \
  --extra-cflags="-O2 -fPIE" --extra-ldflags="-pie"

make -j"$(nproc)" ffmpeg
"$TC/bin/llvm-strip" -o "$OUT/ffmpeg_arm64.bin" ffmpeg
ls -l "$OUT/ffmpeg_arm64.bin"
file "$OUT/ffmpeg_arm64.bin" || true
