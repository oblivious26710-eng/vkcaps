"""Translation Manager：把「游戏要什么」和「设备有什么」映射成一套可执行的方案。

这是 AGB Core 的核心决策点，规则全部集中在这里，方便单测和后续调参。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .caps import DeviceCaps
from .pe import PEInfo

# 依赖顺序：导入表里出现多个时，取最高版本作为主 API
API_PRIORITY = ["d3d12", "d3d11", "d3d10", "d3d9", "d3d8", "ddraw", "vulkan", "opengl"]

_API_SIGNATURES = {
    "d3d12": ("d3d12.dll", "d3d12core.dll"),
    "d3d11": ("d3d11.dll",),
    "d3d10": ("d3d10.dll", "d3d10_1.dll", "d3d10core.dll"),
    "d3d9": ("d3d9.dll", "d3d9on12.dll"),
    "d3d8": ("d3d8.dll",),
    "ddraw": ("ddraw.dll",),
    "vulkan": ("vulkan-1.dll",),
    "opengl": ("opengl32.dll",),
}

_API_FUNCTIONS = {
    "d3d12": ("D3D12CreateDevice",),
    "d3d11": ("D3D11CreateDevice", "D3D11CreateDeviceAndSwapChain"),
    "d3d10": ("D3D10CreateDevice", "D3D10CreateDeviceAndSwapChain"),
    "d3d9": ("Direct3DCreate9", "Direct3DCreate9Ex"),
    "d3d8": ("Direct3DCreate8",),
    "vulkan": ("vkCreateInstance",),
    "opengl": ("wglCreateContext", "wglMakeCurrent"),
}

# 各个图形后端对 Vulkan 的最低要求
BACKEND_REQUIREMENTS = {
    "vkd3d-proton": {"vk": (1, 3, 0), "exts": ("VK_EXT_descriptor_indexing",), "bc": True},
    "dxvk-2.x": {"vk": (1, 3, 0), "exts": (), "bc": True},
    "dxvk-1.10": {"vk": (1, 1, 0), "exts": (), "bc": True},
    "zink": {"vk": (1, 0, 0), "exts": ()},
    "wined3d": {"vk": (0, 0, 0), "exts": ()},
    "native": {"vk": (1, 0, 0), "exts": ()},
}


@dataclass
class Plan:
    api: str
    backend: str
    components: list[str]
    env: dict[str, str] = field(default_factory=dict)
    supported: bool = True
    confidence: str = "medium"      # high / medium / low
    warnings: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)

    def explain(self) -> str:
        lines = [
            f"图形 API   : {self.api}",
            f"翻译后端   : {self.backend}",
            f"可信度     : {self.confidence}",
            f"可运行     : {'是' if self.supported else '否'}",
            f"组件       : {', '.join(self.components) or '-'}",
        ]
        if self.evidence:
            lines.append("判定依据   : " + "；".join(self.evidence))
        if self.env:
            lines.append("环境变量   :")
            lines += [f"  {k}={v}" for k, v in sorted(self.env.items())]
        if self.warnings:
            lines.append("注意       :")
            lines += [f"  · {w}" for w in self.warnings]
        return "\n".join(lines)


def detect_api(pe: PEInfo) -> tuple[str, list[str]]:
    """从导入表判断主图形 API，返回 (api, 证据)。"""
    hits: dict[str, list[str]] = {}
    lowered = {i.lower() for i in pe.imports}

    for api, dlls in _API_SIGNATURES.items():
        for dll in dlls:
            if dll in lowered:
                hits.setdefault(api, []).append(f"导入 {dll}")

    for api, funcs in _API_FUNCTIONS.items():
        for fn in funcs:
            if fn in pe.import_functions:
                hits.setdefault(api, []).append(f"导入函数 {fn}")

    for api in API_PRIORITY:
        if api in hits:
            return api, hits[api]

    return "none", ["没有图形 API 导入，按纯 Win32 处理"]


def _missing(backend: str, caps: DeviceCaps) -> list[str]:
    req = BACKEND_REQUIREMENTS[backend]
    missing: list[str] = []
    if caps.vulkan_version < req["vk"]:
        need = ".".join(map(str, req["vk"]))
        have = ".".join(map(str, caps.vulkan_version))
        missing.append(f"需要 Vulkan {need}，设备是 {have}")
    for ext in req["exts"]:
        if ext not in caps.extensions:
            missing.append(f"缺少扩展 {ext}")
    if req.get("bc") and caps.texture_compression_bc is False:
        missing.append("设备不支持 BC 纹理压缩（DXVK 硬性要求）")
    return missing


def choose_backend(api: str, caps: DeviceCaps) -> tuple[str, list[str]]:
    """返回 (backend, 说明)。按 API 分派，失败时逐级降级。"""
    if api == "d3d12":
        miss = _missing("vkd3d-proton", caps)
        if not miss:
            return "vkd3d-proton", ["Vulkan 1.3 + descriptor indexing 满足"]
        return "wined3d", [f"VKD3D 条件不满足（{miss[0]}），D3D12 基本不可用"]

    if api in ("d3d11", "d3d10", "d3d9"):
        miss2 = _missing("dxvk-2.x", caps)
        if not miss2:
            return "dxvk-2.x", ["Vulkan 1.3 满足，用 DXVK 2.x"]
        miss1 = _missing("dxvk-1.10", caps)
        if not miss1:
            return "dxvk-1.10", [f"DXVK 2.x 不满足（{miss2[0]}），降级 DXVK 1.10"]
        return "wined3d", [f"DXVK 不可用（{miss1[0]}），降级 wined3d"]

    if api == "d3d8":
        return "d3d8to9", ["D3D8 先经 d3d8to9 转 D3D9，再交给 DXVK"]

    if api == "ddraw":
        return "wined3d", ["DirectDraw 走 wined3d"]

    if api == "opengl":
        if not _missing("zink", caps):
            return "zink", ["用 zink 把 OpenGL 转到 Vulkan"]
        return "wined3d", ["zink 条件不满足，走系统 OpenGL"]

    if api == "vulkan":
        return "native", ["游戏直接用 Vulkan"]

    return "wined3d", ["非图形程序，默认 wined3d 环境"]


def _env_for(backend: str, caps: DeviceCaps) -> dict[str, str]:
    env: dict[str, str] = {
        "WINEDEBUG": "-all",
        "DXVK_STATE_CACHE": "1",
        "DXVK_LOG_LEVEL": "none",
    }

    if backend in ("dxvk-2.x", "dxvk-1.10", "d3d8to9"):
        env["WINEDLLOVERRIDES"] = "d3d9,d3d10core,d3d11,dxgi=n,b"
        env["DXVK_HUD"] = "fps"
    if backend == "vkd3d-proton":
        env["WINEDLLOVERRIDES"] = "d3d12,d3d12core=n,b"
        # 不开 DXR：Mali 上既无硬件光追，PanVK 也没实现对应扩展
        env.setdefault("VKD3D_CONFIG", "")
    if backend == "zink":
        env["MESA_LOADER_DRIVER_OVERRIDE"] = "zink"
        env["GALLIUM_DRIVER"] = "zink"
    if caps.driver == "panvk":
        # 让 Mesa 明确选 PanVK，避免去加载厂商驱动
        env["MESA_VK_DEVICE_SELECT"] = "panvk"
        env["PANVK_DEBUG"] = "no"
    if caps.is_mali:
        env["MESA_NO_ERROR"] = "1"

    return env


def make_plan(pe: PEInfo, caps: DeviceCaps) -> Plan:
    api, evidence = detect_api(pe)
    backend, why = choose_backend(api, caps)
    evidence += why

    components = ["wine", "box64"] if pe.machine in ("x86", "x86_64") else ["wine"]
    if backend in ("dxvk-2.x", "dxvk-1.10"):
        components += ["dxvk", "dxgi"]
    if backend == "d3d8to9":
        components += ["d3d8to9", "dxvk", "dxgi"]
    if backend == "vkd3d-proton":
        components += ["vkd3d-proton"]
    if backend == "zink":
        components += ["mesa-zink"]

    warnings: list[str] = []
    supported = True
    confidence = "medium"

    if not pe.arch_ok_for_box64:
        supported = False
        warnings.append(f"可执行文件是 {pe.machine}，Box64 只能翻译 x86/x86_64")

    if pe.is_dotnet:
        warnings.append("这是 .NET 程序，需要先在 Wine 里装对应版本的 .NET 运行时")

    if backend == "wined3d" and api in ("d3d10", "d3d11", "d3d12"):
        supported = False
        warnings.append("当前设备无法提供该 API 所需的 Vulkan 能力，D3D10+ 基本跑不起来")

    if backend in ("dxvk-2.x", "dxvk-1.10", "d3d8to9", "vkd3d-proton") \
            and caps.texture_compression_bc is None:
        warnings.append("没有探测到 BC 纹理压缩能力，DXVK 可能起不来，先跑 `agb probe`")

    if caps.is_mali and backend in ("dxvk-2.x", "vkd3d-proton"):
        confidence = "low"
        warnings.append("Mali + PanVK 对 DXVK 2.x / VKD3D 的实测覆盖很差，大概率要靠降级")
    elif caps.is_mali:
        confidence = "low" if backend.startswith("dxvk") else "medium"

    if caps.driver == "unknown":
        confidence = "low"
        warnings.append("设备驱动未知，先跑 `agb probe` 拿到真实的 Vulkan 能力")

    if backend == "native" and caps.vulkan_at_least_11:
        confidence = "high"

    return Plan(
        api=api,
        backend=backend,
        components=components,
        env=_env_for(backend, caps),
        supported=supported,
        confidence=confidence,
        warnings=warnings,
        evidence=evidence,
    )
