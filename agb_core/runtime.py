"""Runtime Manager：把 Plan 变成真正的启动命令与环境变量。"""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .caps import DeviceCaps
from .planner import Plan


@dataclass
class Launch:
    argv: list[str]
    env: dict[str, str]
    cwd: Path

    def shell_line(self) -> str:
        exports = " ".join(f"{k}={shlex.quote(v)}" for k, v in sorted(self.env.items()))
        return f"env {exports} {shlex.join(self.argv)}"


def build_env(plan: Plan, caps: DeviceCaps, base: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(base if base is not None else os.environ)
    env.update(plan.env)
    env.setdefault("WINEPREFIX", str(Path.home() / ".vkcaps" / "prefix"))
    if caps.driver == "panvk":
        env.setdefault("VK_ICD_FILENAMES", "/usr/share/vulkan/icd.d/panvk_icd.aarch64.json")
    return {k: str(v) for k, v in env.items()}


def build_launch(plan: Plan, exe: Path, caps: DeviceCaps, wine: str = "wine") -> Launch:
    argv: list[str] = []

    # x86/x86_64 的 PE 需要先过 Box64；arm64 原生 PE 不需要
    if exe.suffix.lower() == ".exe" and plan.components and "box64" in plan.components:
        argv += ["box64"]

    argv += [wine, str(exe)]
    return Launch(argv=argv, env=build_env(plan, caps), cwd=exe.parent)


def run(launch: Launch, dry_run: bool = True) -> int:
    if dry_run:
        return 0
    proc = subprocess.run(launch.argv, env=launch.env, cwd=launch.cwd)
    return proc.returncode
