"""AGB Core —— 自动 GPU API 适配引擎。

流水线：
    Game Importer → API Detection → Compatibility Analyzer → Translation Manager → Runtime Manager
"""

__version__ = "0.1.0"

from .caps import DeviceCaps, load_profile, probe_vulkaninfo
from .importer import GameEntry, check_integrity, scan
from .pe import PEInfo, PEError, parse_pe
from .planner import Plan, detect_api, make_plan
from .runtime import Launch, build_env, build_launch

__all__ = [
    "__version__",
    "DeviceCaps",
    "load_profile",
    "probe_vulkaninfo",
    "GameEntry",
    "check_integrity",
    "scan",
    "PEInfo",
    "PEError",
    "parse_pe",
    "Plan",
    "detect_api",
    "make_plan",
    "Launch",
    "build_env",
    "build_launch",
]
