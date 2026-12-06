"""Game Importer：目录扫描、exe 索引、基本完整性检查。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

# Wine 自带的系统 DLL，不需要游戏目录提供
SYSTEM_DLLS = {
    "kernel32.dll", "user32.dll", "gdi32.dll", "advapi32.dll", "shell32.dll",
    "ole32.dll", "oleaut32.dll", "msvcrt.dll", "ucrtbase.dll", "ntdll.dll",
    "winmm.dll", "version.dll", "comdlg32.dll", "comctl32.dll", "ws2_32.dll",
    "d3d9.dll", "d3d11.dll", "d3d12.dll", "dxgi.dll", "opengl32.dll",
    "xinput1_3.dll", "xinput1_4.dll", "dinput8.dll", "dsound.dll",
}

EXE_SUFFIXES = {".exe", ".EXE"}
SKIP_DIRS = {".git", "node_modules", "__pycache__"}


@dataclass
class GameEntry:
    name: str
    path: Path
    executables: list[Path] = field(default_factory=list)
    total_files: int = 0
    total_bytes: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def main_exe(self) -> Path | None:
        if not self.executables:
            return None
        # 经验：主程序通常是体积最大的那个 exe
        return max(self.executables, key=lambda p: p.stat().st_size)


def sha256_of(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def scan(root: Path, name: str | None = None) -> GameEntry:
    root = root.resolve()
    if not root.exists():
        raise FileNotFoundError(root)

    entry = GameEntry(name=name or root.name, path=root)

    for p in root.rglob("*"):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if not p.is_file():
            continue
        entry.total_files += 1
        try:
            entry.total_bytes += p.stat().st_size
        except OSError:
            continue
        if p.suffix in EXE_SUFFIXES:
            entry.executables.append(p)

    if not entry.executables:
        entry.warnings.append("目录里没有 .exe，可能不是解压后的游戏目录")

    return entry


def check_integrity(entry: GameEntry, imports: list[str]) -> list[str]:
    """粗检：exe 依赖的 DLL 在目录里找不到了就报出来。"""
    if not entry.executables:
        return ["没有可执行文件"]

    present = {p.name.lower() for p in entry.path.rglob("*.dll")}
    missing = [
        dll for dll in imports
        if dll.lower() not in present and dll.lower() not in SYSTEM_DLLS
    ]
    return [f"缺少 {dll}" for dll in missing]
