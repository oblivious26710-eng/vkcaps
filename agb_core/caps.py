"""设备能力探测：AGB Core 的 Compatibility Analyzer。

数据来源优先级：
  1. vulkaninfo --json（最完整）
  2. Android 系统属性（只有版本和设备名，扩展未知）

真实 vulkaninfo 的 JSON 结构在不同版本、不同驱动下会变，所以这里不按固定
路径取值，而是递归扫描键名和取值，宁可以保守方式解析，也不要因为字段名
对不上就静默拿到空能力。
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

_VK_EXT_RE = re.compile(r"^VK_[A-Za-z0-9_]+$")
_VERSION_RE = re.compile(r"^\d+\.\d+(\.\d+)?")


@dataclass
class DeviceCaps:
    gpu_name: str = "unknown"
    driver: str = "unknown"          # panvk / proprietary / turnip / swiftshader / unknown
    vulkan_version: tuple[int, int, int] = (0, 0, 0)
    extensions: set[str] = field(default_factory=set)
    # DXVK 硬性要求 BC 纹理压缩；None 表示没探测到，不能假设支持
    texture_compression_bc: bool | None = None
    source: str = "unknown"

    @property
    def vulkan_at_least_11(self) -> bool:
        return self.vulkan_version >= (1, 1, 0)

    @property
    def vulkan_at_least_12(self) -> bool:
        return self.vulkan_version >= (1, 2, 0)

    @property
    def vulkan_at_least_13(self) -> bool:
        return self.vulkan_version >= (1, 3, 0)

    def has(self, *exts: str) -> bool:
        return all(e in self.extensions for e in exts)

    @property
    def is_mali(self) -> bool:
        return "mali" in self.gpu_name.lower() or self.driver == "panvk"

    def summary(self) -> str:
        ver = ".".join(str(x) for x in self.vulkan_version)
        bc = {True: "支持", False: "不支持", None: "未知"}[self.texture_compression_bc]
        return (
            f"{self.gpu_name} / {self.driver} / Vulkan {ver} / "
            f"{len(self.extensions)} 个扩展 / BC 纹理 {bc}"
        )


def detect_driver(gpu_name: str, driver_info: str = "") -> str:
    text = f"{gpu_name} {driver_info}".lower()
    if "panvk" in text or "panfrost" in text:
        return "panvk"
    if "turnip" in text or "freedreno" in text or "adreno" in text:
        return "turnip"
    if "swiftshader" in text or "llvmpipe" in text:
        return "swiftshader"
    if "mali" in text:
        return "proprietary"
    return "unknown"


def _parse_version(text: str) -> tuple[int, int, int]:
    nums = [int(x) for x in re.findall(r"\d+", text)[:3]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:3])  # type: ignore[return-value]


def _walk(obj: Any, path: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], Any]]:
    """递归遍历 JSON，产出 (键路径, 叶子值)。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk(v, path + (str(k),))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, path + (str(i),))
    else:
        yield path, obj


def _find(pairs: list[tuple[tuple[str, ...], Any]], *names: str) -> Any | None:
    for path, value in pairs:
        if path and path[-1].lower() in names:
            return value
    return None


def from_vulkaninfo(data: dict) -> DeviceCaps:
    """解析 `vulkaninfo --json`，不依赖固定层级。"""
    pairs = list(_walk(data))

    gpu = _find(pairs, "devicename", "devicenamestring")
    api = _find(pairs, "apiversion", "api_version")
    driver_info = " ".join(
        str(v) for v in (_find(pairs, "driverinfo"), _find(pairs, "drivername")) if v
    )

    exts: set[str] = set()
    for path, value in pairs:
        if isinstance(value, str) and _VK_EXT_RE.match(value):
            exts.add(value)
        if path and _VK_EXT_RE.match(path[-1]):
            exts.add(path[-1])

    if isinstance(api, int):
        version = ((api >> 22) & 0x7F, (api >> 12) & 0x3FF, api & 0xFFF)
    else:
        version = _parse_version(str(api)) if api else (0, 0, 0)

    bc = _find(pairs, "texturecompressionbc")
    bc_value: bool | None = bool(bc) if isinstance(bc, bool) else None

    return DeviceCaps(
        gpu_name=str(gpu) if gpu else "unknown",
        driver=detect_driver(str(gpu or ""), driver_info),
        vulkan_version=version,
        extensions=exts,
        texture_compression_bc=bc_value,
        source="vulkaninfo",
    )


def load_profile(path: Path) -> DeviceCaps:
    data = json.loads(path.read_text())
    if "gpu_name" in data:
        bc = data.get("texture_compression_bc")
        return DeviceCaps(
            gpu_name=data.get("gpu_name", "unknown"),
            driver=data.get("driver", "unknown"),
            vulkan_version=tuple(data.get("vulkan_version", (0, 0, 0))),  # type: ignore[arg-type]
            extensions=set(data.get("extensions", [])),
            texture_compression_bc=bc if isinstance(bc, bool) else None,
            source=str(path),
        )
    return from_vulkaninfo(data)


def from_android_props(props: dict[str, str]) -> DeviceCaps:
    """从 Android 系统属性推断（没有扩展列表，必须保守）。"""
    raw_version = props.get("ro.hardware.vulkan", "")
    version = _parse_version(raw_version) if raw_version else (0, 0, 0)
    gpu = props.get("ro.hardware.gpu", props.get("ro.board.platform", "unknown"))
    return DeviceCaps(
        gpu_name=gpu or "unknown",
        driver=detect_driver(gpu or ""),
        vulkan_version=version,
        extensions=set(),
        texture_compression_bc=None,
        source="android-props",
    )


def probe_vulkaninfo(timeout: int = 20) -> DeviceCaps | None:
    exe = shutil.which("vulkaninfo")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--json"], capture_output=True, text=True, timeout=timeout)
        if out.returncode != 0 or not out.stdout.strip():
            return None
        return from_vulkaninfo(json.loads(out.stdout))
    except (subprocess.SubprocessError, json.JSONDecodeError):
        return None
