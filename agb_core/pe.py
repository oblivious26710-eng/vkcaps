"""极简 PE 解析：只取 AGB Core 需要的字段。

不追求完整：不解析资源、重定位、异常表，只做
  · 机器类型 / 32-64 位
  · 导入表（DLL 名 + 关键函数名）
  · .NET 标记
用于判断游戏依赖哪些图形 API，以及它能不能被 Box64 翻译。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

MACHINES = {
    0x014C: "x86",
    0x8664: "x86_64",
    0xAA64: "arm64",
    0x01C4: "arm",
}

# Dos header 里 e_lfanew 的位置
_E_LFANEW = 0x3C
_PE_SIG = b"PE\x00\x00"


class PEError(Exception):
    pass


@dataclass(frozen=True)
class Section:
    name: str
    virtual_address: int
    virtual_size: int
    raw_pointer: int
    raw_size: int


@dataclass
class PEInfo:
    path: Path
    machine: str = "unknown"
    bits: int = 0
    is_dotnet: bool = False
    imports: list[str] = field(default_factory=list)
    import_functions: set[str] = field(default_factory=set)
    is_gui: bool = True

    @property
    def arch_ok_for_box64(self) -> bool:
        """Box64 只能翻译 x86 / x86_64。"""
        return self.machine in ("x86", "x86_64")

    def has_import(self, dll: str) -> bool:
        dll = dll.lower()
        return any(i.lower() == dll for i in self.imports)


def _rva_to_offset(rva: int, sections: list[Section]) -> int | None:
    for s in sections:
        if s.virtual_address <= rva < s.virtual_address + max(s.virtual_size, s.raw_size):
            delta = rva - s.virtual_address
            if delta >= s.raw_size:
                return None
            return s.raw_pointer + delta
    return None


def _read_cstr(data: bytes, offset: int, limit: int = 256) -> str:
    if offset < 0 or offset >= len(data):
        return ""
    end = data.find(b"\x00", offset, min(offset + limit, len(data)))
    if end < 0:
        end = min(offset + limit, len(data))
    return data[offset:end].decode("ascii", "replace")


def parse_pe(path: Path) -> PEInfo:
    data = path.read_bytes()
    info = PEInfo(path=path)
    if len(data) < _E_LFANEW + 4:
        raise PEError(f"{path.name}: 文件太小，不是 PE")

    e_lfanew = struct.unpack_from("<I", data, _E_LFANEW)[0]
    if e_lfanew + 24 > len(data) or data[e_lfanew : e_lfanew + 4] != _PE_SIG:
        raise PEError(f"{path.name}: 缺少 PE 签名")

    coff = e_lfanew + 4
    machine_id, nsections, _, _, _, opt_size = struct.unpack_from("<HHIIIH", data, coff)
    info.machine = MACHINES.get(machine_id, f"unknown(0x{machine_id:04x})")

    opt = coff + 20
    if opt_size == 0 or opt + 2 > len(data):
        raise PEError(f"{path.name}: 缺少可选头")
    magic = struct.unpack_from("<H", data, opt)[0]
    if magic == 0x10B:
        info.bits = 32
        dir_offset = opt + 96
    elif magic == 0x20B:
        info.bits = 64
        dir_offset = opt + 112
    else:
        raise PEError(f"{path.name}: 未知可选头 magic 0x{magic:04x}")

    # 子系统：2 = GUI，3 = 控制台
    if opt + 68 + 2 <= len(data):
        subsystem = struct.unpack_from("<H", data, opt + 68)[0]
        info.is_gui = subsystem != 3

    # 数据目录
    dirs: list[tuple[int, int]] = []
    for i in range(16):
        off = dir_offset + i * 8
        if off + 8 > len(data):
            break
        dirs.append(struct.unpack_from("<II", data, off))

    # 段表
    sec_start = opt + opt_size
    sections: list[Section] = []
    for i in range(nsections):
        off = sec_start + i * 40
        if off + 40 > len(data):
            break
        name_raw, vsize, vaddr, rsize, rptr = struct.unpack_from("<8sIIII", data, off)
        sections.append(
            Section(
                name=name_raw.rstrip(b"\x00").decode("ascii", "replace"),
                virtual_address=vaddr,
                virtual_size=vsize,
                raw_pointer=rptr,
                raw_size=rsize,
            )
        )

    if len(dirs) > 14 and dirs[14][0] != 0:
        info.is_dotnet = True

    if len(dirs) > 1 and dirs[1][0] != 0:
        info.imports, info.import_functions = _parse_imports(
            data, dirs[1][0], sections, info.bits
        )

    return info


def _parse_imports(
    data: bytes, rva: int, sections: list[Section], bits: int
) -> tuple[list[str], set[str]]:
    imports: list[str] = []
    functions: set[str] = set()

    off = _rva_to_offset(rva, sections)
    if off is None:
        return imports, functions

    # 每个 IMAGE_IMPORT_DESCRIPTOR 20 字节，全零结束
    for i in range(64):
        desc = off + i * 20
        if desc + 20 > len(data):
            break
        original_first_thunk, _, _, name_rva, first_thunk = struct.unpack_from(
            "<IIIII", data, desc
        )
        if name_rva == 0 and first_thunk == 0:
            break

        name_off = _rva_to_offset(name_rva, sections)
        if name_off is None:
            continue
        dll = _read_cstr(data, name_off)
        if dll:
            imports.append(dll)

        # 只抽少量函数名做启发式，避免大文件开销
        funcs = _parse_thunks(
            data, original_first_thunk or first_thunk, sections, bits, limit=64
        )
        functions.update(funcs)

    return imports, functions


def _parse_thunks(
    data: bytes, thunk_rva: int, sections: list[Section], bits: int = 64, limit: int = 64
) -> set[str]:
    out: set[str] = set()
    off = _rva_to_offset(thunk_rva, sections)
    if off is None:
        return out

    # PE32 的 thunk 是 4 字节，PE32+ 是 8 字节；序数标志分别是 bit31 / bit63
    size = 8 if bits == 64 else 4
    fmt = "<Q" if bits == 64 else "<I"
    ordinal_flag = 1 << 63 if bits == 64 else 1 << 31

    for i in range(limit):
        entry = off + i * size
        if entry + size > len(data):
            break
        value = struct.unpack_from(fmt, data, entry)[0]
        if value == 0:
            break
        if value & ordinal_flag:
            continue
        name_off = _rva_to_offset(value & 0x7FFFFFFF, sections)
        if name_off is None or name_off + 2 > len(data):
            continue
        out.add(_read_cstr(data, name_off + 2, limit=128))
    return out
