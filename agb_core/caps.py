"""设备能力探测：AGB Core 的 Compatibility Analyzer。

来源：
  · vulkaninfo --json（容器内最可靠）
  · Android 端 dumpsys / 系统属性（后续接入）

只保留 AGB Core 做路由决策需要的字段。
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# PanVK 在 Mesa 里的标识
_PANVK_HINTS = ("panvk", "panfrost", "mali")


@dataclass
class DeviceCaps:
    gpu_name: str = "unknown"
    driver: str = "unknown"          # panvk / proprietary / turnip / swiftshader / unknown
    vulkan_version: tuple[int, int, int] = (0, 0, 0)
    extensions: set[str] = field(default_factory=set)
    source: str = "unknown"

    # ---- 派生能力 ----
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
        return f"{self.gpu_name} / {self.driver} / Vulkan {ver} / {len(self.extensions)} 个扩展"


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


def from_vulkaninfo(data: dict) -> DeviceCaps:
    """解析 `vulkaninfo --json` 的输出。"""
    caps = data.get("capabilities", data)
    props = caps.get("deviceProperties", {}) or {}
    gpu = props.get("deviceName") or props.get("deviceNameString") or "unknown"

    api = props.get("apiVersion") or data.get("apiVersion") or "0.0.0"
    if isinstance(api, str) and api and not api[0].isdigit():
        version = _parse_version(api)
    elif isinstance(api, int):
        version = ((api >> 22) & 0x7F, (api >> 12) & 0x3FF, api & 0xFFF)
    else:
        version = _parse_version(str(api))

    driver_info = str(props.get("driverInfo", "")) + " " + str(props.get("driverName", ""))
    exts = set()
    for group in (
        caps.get("deviceExtensions", {}).get("VK_KHR", []),
        caps.get("deviceExtensions", {}).get("VK_EXT", []),
        caps.get("deviceExtensions", {}).get("other", []),
    ):
        for item in group or []:
            name = item.get("extensionName") if isinstance(item, dict) else str(item)
            if name:
                exts.add(name)

    return DeviceCaps(
        gpu_name=str(gpu),
        driver=detect_driver(str(gpu), driver_info),
        vulkan_version=version,
        extensions=exts,
        source="vulkaninfo",
    )


def load_profile(path: Path) -> DeviceCaps:
    """读取手工/设备端导出的能力档案（测试与无 vulkaninfo 时使用）。"""
    data = json.loads(path.read_text())
    if "capabilities" in data or "deviceProperties" in data:
        return from_vulkaninfo(data)
    return DeviceCaps(
        gpu_name=data.get("gpu_name", "unknown"),
        driver=data.get("driver", "unknown"),
        vulkan_version=tuple(data.get("vulkan_version", (0, 0, 0))),  # type: ignore[arg-type]
        extensions=set(data.get("extensions", [])),
        source=str(path),
    )


def probe_vulkaninfo(timeout: int = 20) -> DeviceCaps | None:
    exe = shutil.which("vulkaninfo")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "--json"], capture_output=True, text=True, timeout=timeout
        )
        if out.returncode != 0 or not out.stdout.strip():
            return None
        return from_vulkaninfo(json.loads(out.stdout))
    except (subprocess.SubprocessError, json.JSONDecodeError):
        return None
