#!/usr/bin/env python3
"""合理性检验：把 Winlator 的转译运行时拉到本机，跑一个真正的 Windows 程序。

用法：
    python3 scripts/verify_winlator_runtime.py Winlator_11.2.apk [--workdir DIR]

它做四件事：
  1. 从 APK 里解出 box64 与 rootfs（.tzst）
  2. 把 rootfs 挂到 box64 期望的路径 /data/data/com.winlator/files/rootfs
  3. 跑 `box64 wine --version`
  4. 跑 `box64 wine cmd /c echo ...`，验证真正的 Windows PE 能执行

任何一步失败都会明确报出来，并给出原因。
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

WINLATOR_ROOT = Path("/data/data/com.winlator/files/rootfs")


def log(msg: str) -> None:
    print(f"[agb] {msg}", flush=True)


def need(mod: str, hint: str) -> None:
    try:
        __import__(mod)
    except ImportError:
        sys.exit(f"缺少 {mod}：{hint}")


def extract_tzst(apk: Path, member: str, dest: Path) -> Path:
    import zstandard

    log(f"解包 {member} → {dest}")
    with zipfile.ZipFile(apk) as zf:
        raw = zf.read(member)
    data = zstandard.ZstdDecompressor().decompress(raw, max_output_size=1024**3)
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        tf.extractall(dest, filter="data")
    return dest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("apk", type=Path)
    ap.add_argument("--workdir", type=Path, default=Path("runtime"))
    args = ap.parse_args()

    need("zstandard", "pip install zstandard")

    work = args.workdir.resolve()
    work.mkdir(parents=True, exist_ok=True)

    # 1. 组件
    box_dir = work / "box64"
    root_dir = work / "rootfs"
    if not (box_dir / "usr/local/bin/box64").exists():
        extract_tzst(args.apk, "assets/box64/box64-0.4.4.tzst", box_dir)
    if not (root_dir / "opt/wine/bin/wine").exists():
        extract_tzst(args.apk, "assets/rootfs.tzst", root_dir)

    box64 = box_dir / "usr/local/bin/box64"
    wine = root_dir / "opt/wine/bin/wine"
    box64.chmod(0o755)

    # 2. box64 的解释器写死在这个路径
    if not WINLATOR_ROOT.exists():
        WINLATOR_ROOT.parent.mkdir(parents=True, exist_ok=True)
        WINLATOR_ROOT.symlink_to(root_dir)
        log(f"链接 {WINLATOR_ROOT} → {root_dir}")

    env = {
        **os.environ,
        "BOX64_LD_LIBRARY_PATH": ":".join(
            str(root_dir / p)
            for p in ("lib", "usr/lib", "lib/x86_64-linux-gnu", "usr/lib/x86_64-linux-gnu")
        ),
        "WINEPREFIX": str(work / "prefix"),
        "WINEDEBUG": "-all",
    }

    # 3. wine 自检
    log("运行 box64 wine --version ...")
    r = subprocess.run([str(box64), str(wine), "--version"], env=env, capture_output=True, text=True)
    version = (r.stdout or r.stderr).strip().splitlines()
    if r.returncode != 0 or not version:
        print(r.stdout, r.stderr)
        sys.exit("✗ wine 起不来")
    log(f"✓ {version[0]}")

    # 4. 真跑一个 Windows 程序
    log("运行 Windows cmd.exe ...")
    r = subprocess.run(
        [str(box64), str(wine), "cmd", "/c", "echo", "AGB_OK"],
        env=env, capture_output=True, text=True, timeout=900,
    )
    out = (r.stdout or "") + (r.stderr or "")
    if "AGB_OK" not in out:
        print(out[-2000:])
        sys.exit("✗ Windows 程序没有正常输出")
    log("✓ Windows cmd.exe 正常执行")

    log("")
    log("结论：Winlator 的转译运行时可以在 glibc 环境里独立运行。")
    log("      AGB Core 可以直接复用，不需要连整个 Android App 一起改。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
