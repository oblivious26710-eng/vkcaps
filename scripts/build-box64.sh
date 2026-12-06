#!/usr/bin/env bash
# 用 Android NDK 把 Box64 交叉编译成 arm64-v8a 动态库/可执行文件。
set -euo pipefail

NDK="${ANDROID_NDK_HOME:-${ANDROID_NDK_ROOT:-/opt/android-ndk}}"
ABI="${ABI:-arm64-v8a}"
API="${API:-28}"
SRC="${SRC:-box64}"
BUILD="${BUILD:-${SRC}/build-android-${ABI}}"

if [[ ! -f "${NDK}/build/cmake/android.toolchain.cmake" ]]; then
  echo "找不到 NDK 工具链：${NDK}" >&2
  echo "先运行 scripts/bootstrap-dev.sh，或设置 ANDROID_NDK_HOME" >&2
  exit 1
fi

cmake -S "${SRC}" -B "${BUILD}" \
  -DANDROID=1 \
  -DARM64=1 \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DCMAKE_TOOLCHAIN_FILE="${NDK}/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI="${ABI}" \
  -DANDROID_PLATFORM="android-${API}"

cmake --build "${BUILD}" -j"$(nproc)"

echo
echo "产物："
find "${BUILD}" -maxdepth 2 -name 'box64*' -type f
