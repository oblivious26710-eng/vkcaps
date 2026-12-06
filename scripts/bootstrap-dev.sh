#!/usr/bin/env bash
# 准备构建环境：Android NDK + 常用工具。可重复运行。
set -euo pipefail

NDK_VERSION="${NDK_VERSION:-r27c}"
NDK_ROOT="${NDK_ROOT:-/opt/android-ndk}"

if [[ -f "${NDK_ROOT}/source.properties" ]]; then
  echo "NDK 已存在：${NDK_ROOT}"
  exit 0
fi

mkdir -p "$(dirname "${NDK_ROOT}")"
cd "$(dirname "${NDK_ROOT}")"

echo "下载 Android NDK ${NDK_VERSION} ..."
curl -L --retry 3 -o ndk.zip \
  "https://dl.google.com/android/repository/android-ndk-${NDK_VERSION}-linux.zip"

unzip -q ndk.zip
rm -f ndk.zip
mv "android-ndk-${NDK_VERSION}" "${NDK_ROOT}"

echo "完成：${NDK_ROOT}"
