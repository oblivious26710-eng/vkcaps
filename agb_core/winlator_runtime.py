"""把已验证的 Winlator 运行时接进 AGB Core。

目录约定（由 scripts/verify_winlator_runtime.py 生成）：

    runtime/
      box64/usr/local/bin/box64
      rootfs/opt/wine/bin/wine
      prefix/                 # wine 前缀，首次运行自动创建
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .caps import DeviceCaps
from .planner import Plan
from .runtime import Launch

# box64 的 ELF 解释器写死在这个路径，运行时必须能从这儿找到 rootfs
WINLATOR_ROOT = Path("/data/data/com.winlator/files/rootfs")

_LIB_DIRS = ("lib", "usr/lib", "lib/x86_64-linux-gnu", "usr/lib/x86_64-linux-gnu")


class RuntimeMissing(Exception):
    pass


@dataclass
class WinlatorRuntime:
    root: Path

    @classmethod
    def detect(cls, path: Path) -> "WinlatorRuntime":
        root = path.resolve()
        rt = cls(root=root)
        missing = [p for p in (rt.box64, rt.wine) if not p.exists()]
        if missing:
            raise RuntimeMissing(
                "运行时缺少文件：" + "，".join(str(p) for p in missing) +
                "\n先运行 python3 scripts/verify_winlator_runtime.py <apk>"
            )
        return rt

    @property
    def box64(self) -> Path:
        return self.root / "box64/usr/local/bin/box64"

    @property
    def wine(self) -> Path:
        return self.root / "rootfs/opt/wine/bin/wine"

    @property
    def rootfs(self) -> Path:
        return self.root / "rootfs"

    @property
    def prefix(self) -> Path:
        return self.root / "prefix"

    def prepare(self) -> None:
        """box64 链接器路径写死，必须把 rootfs 放到它期望的位置。"""
        if WINLATOR_ROOT.exists():
            return
        WINLATOR_ROOT.parent.mkdir(parents=True, exist_ok=True)
        WINLATOR_ROOT.symlink_to(self.rootfs)

    def env(self, plan: Plan, caps: DeviceCaps) -> dict[str, str]:
        """只返回覆盖项，调用方负责和 os.environ 合并。"""
        env = dict(plan.env)
        env["BOX64_LD_LIBRARY_PATH"] = ":".join(str(self.rootfs / d) for d in _LIB_DIRS)
        env.setdefault("WINEPREFIX", str(self.prefix))
        return {k: str(v) for k, v in env.items()}

    def launch(self, plan: Plan, exe: Path, caps: DeviceCaps) -> Launch:
        self.prepare()
        argv = [str(self.box64), str(self.wine), str(exe)]
        return Launch(argv=argv, env=self.env(plan, caps), cwd=exe.parent)
