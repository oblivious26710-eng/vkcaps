"""AGB Core 命令行入口。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .caps import DeviceCaps, load_profile, probe_vulkaninfo
from .importer import check_integrity, scan
from .pe import PEError, parse_pe
from .planner import make_plan
from .runtime import build_launch
from .winlator import analyze, extract_apk, index_apk, summarize
from .winlator_runtime import RuntimeMissing, WinlatorRuntime


def _caps(args: argparse.Namespace) -> DeviceCaps:
    if getattr(args, "caps", None):
        return load_profile(Path(args.caps))
    probed = probe_vulkaninfo()
    if probed:
        return probed
    print("! 没找到 vulkaninfo，使用空能力档案（结果会偏保守）", file=sys.stderr)
    return DeviceCaps()


def _resolve_exe(target: Path) -> Path:
    if target.is_dir():
        entry = scan(target)
        exe = entry.main_exe
        if exe is None:
            raise SystemExit(f"{target} 里没有 .exe")
        return exe
    return target


def cmd_probe(args: argparse.Namespace) -> int:
    caps = _caps(args)
    print(caps.summary())
    if args.json:
        Path(args.json).write_text(
            json.dumps(
                {
                    "gpu_name": caps.gpu_name,
                    "driver": caps.driver,
                    "vulkan_version": list(caps.vulkan_version),
                    "extensions": sorted(caps.extensions),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        print(f"已写入 {args.json}")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    entry = scan(Path(args.directory))
    print(f"游戏: {entry.name}")
    print(f"目录: {entry.path}")
    print(f"文件: {entry.total_files} 个，{entry.total_bytes / 1048576:.1f} MB")
    print(f"可执行: {len(entry.executables)} 个")
    for exe in entry.executables[:10]:
        print(f"  · {exe.relative_to(entry.path)}")
    for w in entry.warnings:
        print(f"! {w}")

    exe = entry.main_exe
    if exe:
        try:
            info = parse_pe(exe)
        except PEError as exc:
            print(f"! {exc}")
            return 1
        print(f"主程序: {exe.name} ({info.machine}, {info.bits} 位)")
        print(f"依赖 DLL: {', '.join(info.imports) or '(无)'}")
        problems = check_integrity(entry, info.imports)
        if problems:
            print("完整性:")
            for p in problems:
                print(f"  ! {p}")
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    exe = _resolve_exe(Path(args.target))
    try:
        info = parse_pe(exe)
    except (PEError, OSError) as exc:
        print(f"! 无法解析 {exe}: {exc}", file=sys.stderr)
        return 1

    caps = _caps(args)
    plan = make_plan(info, caps)

    print(f"目标: {exe.name} ({info.machine})")
    print(f"设备: {caps.summary()}")
    print()
    print(plan.explain())

    if args.json:
        Path(args.json).write_text(
            json.dumps(
                {
                    "api": plan.api,
                    "backend": plan.backend,
                    "components": plan.components,
                    "env": plan.env,
                    "supported": plan.supported,
                    "confidence": plan.confidence,
                    "warnings": plan.warnings,
                    "evidence": plan.evidence,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        print(f"\n已写入 {args.json}")
    return 0 if plan.supported else 2


def cmd_run(args: argparse.Namespace) -> int:
    exe = _resolve_exe(Path(args.target))
    info = parse_pe(exe)
    caps = _caps(args)
    plan = make_plan(info, caps)

    if not plan.supported:
        print("! 这组条件下跑不起来：", file=sys.stderr)
        for w in plan.warnings:
            print(f"  · {w}", file=sys.stderr)
        return 2

    if args.runtime:
        try:
            runtime = WinlatorRuntime.detect(Path(args.runtime))
        except RuntimeMissing as exc:
            print(f"! {exc}", file=sys.stderr)
            return 1
        launch = runtime.launch(plan, exe, caps)
    else:
        launch = build_launch(plan, exe, caps)

    print("将执行:")
    print("  " + launch.shell_line())
    if not args.yes:
        print("\n（试运行，加 --yes 才真正启动）")
        return 0
    from .runtime import run as exec_run
    return exec_run(launch, dry_run=False)


def cmd_runtime(args: argparse.Namespace) -> int:
    from .winlator import ASSET_PREFIXES  # noqa: F401

    apk = Path(args.apk)
    if args.action == "extract":
        if not args.dest:
            print("! extract 需要 --dest", file=sys.stderr)
            return 1
        comps = set(args.components.split(",")) if args.components else None
        files = extract_apk(apk, Path(args.dest), comps)
        print(f"解出 {len(files)} 个文件到 {args.dest}")
        return 0

    entries = index_apk(apk)
    if not entries:
        print("! 这个 APK 里没有 assets/（资源可能由 App 首次启动时下载）")
        return 2

    grouped = summarize(entries)
    total = sum(e.size for e in entries)
    print(f"资产: {len(entries)} 个，{total / 1048576:.1f} MB")
    for comp, items in sorted(grouped.items()):
        size = sum(i.size for i in items)
        print(f"  {comp:8s} {len(items):4d} 个  {size / 1048576:8.1f} MB")

    report = analyze(apk)
    if report.binaries:
        print("\n可执行文件:")
        seen = set()
        for b in report.binaries[:20]:
            key = (b.path.name, b.machine)
            if key in seen:
                continue
            seen.add(key)
            print(f"  {b.path.name}: {b.machine}/{b.bits}位  {b.verdict()}")
    else:
        print("\n没有直接以 ELF 形式存放的可执行文件（可能在压缩包里）")

    print("\n结论: " + report.verdict())
    for w in report.warnings:
        print(f"! {w}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="agb", description="AGB Core：自动 GPU API 适配引擎")
    p.add_argument("--version", action="version", version=f"agb {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    probe = sub.add_parser("probe", help="探测设备 Vulkan 能力")
    probe.add_argument("--json", help="把结果写到指定文件")
    probe.add_argument("--caps", help="改用现成的能力档案")
    probe.set_defaults(func=cmd_probe)

    imp = sub.add_parser("import", help="扫描游戏目录")
    imp.add_argument("directory")
    imp.set_defaults(func=cmd_import)

    plan = sub.add_parser("plan", help="为游戏生成翻译方案")
    plan.add_argument("target", help="exe 或游戏目录")
    plan.add_argument("--caps", help="能力档案 JSON")
    plan.add_argument("--json", help="把方案写到指定文件")
    plan.set_defaults(func=cmd_plan)

    run = sub.add_parser("run", help="按方案启动游戏")
    run.add_argument("target")
    run.add_argument("--caps", help="能力档案 JSON")
    run.add_argument("--yes", action="store_true", help="真正启动")
    run.add_argument("--runtime", help="Winlator 运行时目录（含 box64/ 与 rootfs/）")
    run.set_defaults(func=cmd_run)

    rt = sub.add_parser("runtime", help="检查/解包 Winlator 运行时")
    rt.add_argument("action", choices=["inspect", "extract"])
    rt.add_argument("apk")
    rt.add_argument("--dest", help="extract 的输出目录")
    rt.add_argument("--components", help="只解指定组件，逗号分隔，如 box64,wine")
    rt.set_defaults(func=cmd_runtime)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
