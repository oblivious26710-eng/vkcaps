"""Winlator 运行时适配层。

思路：不自己编 Wine/Box64，直接复用 Winlator 的产物。
本模块负责：
  · 从 APK 里索引 assets
  · 识别 box64 / wine / rootfs / dxvk 等组件
  · 解包并检查二进制能否在目标环境里跑（ELF 解释器判定）
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .elf import ELFInfo, ELFError, parse_elf

# 组件识别：按文件名关键词匹配（大小写不敏感）
COMPONENT_RULES: dict[str, tuple[str, ...]] = {
    "box64": ("box64",),
    "wine": ("wine", "wineserver"),
    "rootfs": ("rootfs", "imagefs", "ubuntu", "debian"),
    "dxvk": ("dxvk", "d3d11", "d3d9", "dxgi"),
    "turnip": ("turnip", "vulkan.adreno", "vulkan.freedreno"),
    "panvk": ("panvk", "vulkan.panfrost", "vulkan.mali"),
}

ASSET_PREFIXES = ("assets/",)


@dataclass
class AssetEntry:
    name: str
    size: int
    component: str = "other"

    @property
    def basename(self) -> str:
        return self.name.rsplit("/", 1)[-1]


@dataclass
class RuntimeReport:
    source: str
    components: dict[str, list[AssetEntry]] = field(default_factory=dict)
    binaries: list[ELFInfo] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def verdict(self) -> str:
        """一句话结论：这套运行时能不能在我们的 glibc proot 里直接跑。"""
        if not self.binaries:
            return "没找到可执行 ELF，无法判断"

        android = [b for b in self.binaries if b.is_android]
        glibc = [b for b in self.binaries if b.is_glibc]
        static = [b for b in self.binaries if b.is_static]

        if android and not glibc:
            return "全部依赖 Android linker64：必须连同 Winlator 的容器一起用，不能在 Ubuntu proot 直接跑"
        if glibc and not android:
            return "glibc 动态链接：可以直接在 Ubuntu proot 里跑"
        if static:
            return "含静态可执行文件：可以先试静态部分"
        return "混合链接方式，需要逐个验证"


def classify(name: str) -> str:
    low = name.lower()
    for component, keywords in COMPONENT_RULES.items():
        if any(k in low for k in keywords):
            return component
    return "other"


def index_apk(apk: Path) -> list[AssetEntry]:
    entries: list[AssetEntry] = []
    with zipfile.ZipFile(apk) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            if not info.filename.startswith(ASSET_PREFIXES):
                continue
            entries.append(
                AssetEntry(
                    name=info.filename,
                    size=info.file_size,
                    component=classify(info.filename),
                )
            )
    return entries


def summarize(entries: list[AssetEntry]) -> dict[str, list[AssetEntry]]:
    grouped: dict[str, list[AssetEntry]] = {}
    for e in entries:
        grouped.setdefault(e.component, []).append(e)
    return grouped


def extract_apk(apk: Path, dest: Path, components: set[str] | None = None) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with zipfile.ZipFile(apk) as zf:
        for info in zf.infolist():
            if info.is_dir() or not info.filename.startswith(ASSET_PREFIXES):
                continue
            if components and classify(info.filename) not in components:
                continue
            target = dest / info.filename.removeprefix("assets/")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as out:
                out.write(src.read())
            written.append(target)
    return written


def inspect_dir(root: Path, limit: int = 200) -> list[ELFInfo]:
    infos: list[ELFInfo] = []
    for p in root.rglob("*"):
        if not p.is_file() or p.stat().st_size < 64:
            continue
        try:
            infos.append(parse_elf(p))
        except (ELFError, OSError):
            continue
        if len(infos) >= limit:
            break
    return infos


def analyze(apk: Path) -> RuntimeReport:
    entries = index_apk(apk)
    report = RuntimeReport(source=str(apk), components=summarize(entries))

    if not entries:
        report.warnings.append("APK 里没有 assets/，可能资源是运行时下载的")
        return report

    # 看压缩包内直接以 ELF 形式存在的文件（不做解包，读头部即可）
    with zipfile.ZipFile(apk) as zf:
        for entry in entries:
            if entry.size < 64:
                continue
            with zf.open(entry.name) as f:
                head = f.read(4)
            if head != b"\x7fELF":
                continue
            tmp = Path("/tmp") / f"agb-probe-{entry.basename}"
            with zf.open(entry.name) as f:
                tmp.write_bytes(f.read())
            try:
                report.binaries.append(parse_elf(tmp))
            except ELFError:
                pass
            finally:
                tmp.unlink(missing_ok=True)
    return report
