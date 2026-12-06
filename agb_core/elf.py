"""最小 ELF 解析：判断架构、解释器、依赖的 .so。

用途：拿到 Winlator 的 wine / box64 二进制后，快速判断它能不能在我们的
Ubuntu proot（glibc）里跑，还是必须依赖 Android 的 linker64。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

ELF_MAGIC = b"\x7fELF"

MACHINES = {
    0x03: "x86",
    0x3E: "x86_64",
    0x28: "arm",
    0xB7: "aarch64",
    0xF3: "riscv",
}

PT_LOAD = 1
PT_DYNAMIC = 2
PT_INTERP = 3

DT_NEEDED = 1
DT_STRTAB = 5
DT_NULL = 0


@dataclass
class ELFInfo:
    path: Path
    machine: str = "unknown"
    bits: int = 0
    interp: str | None = None
    needed: list[str] = field(default_factory=list)

    @property
    def is_android(self) -> bool:
        """链接到 Android linker 的二进制，不能直接在 glibc 环境跑。"""
        if not self.interp:
            return False
        return "linker64" in self.interp or self.interp.startswith("/system/")

    @property
    def is_glibc(self) -> bool:
        return bool(self.interp) and "ld-linux" in (self.interp or "")

    @property
    def is_static(self) -> bool:
        return self.interp is None

    def verdict(self) -> str:
        if self.is_static:
            return "静态链接，可直接运行"
        if self.is_android:
            return "依赖 Android linker64，必须在 Android 容器里跑"
        if self.is_glibc:
            return "glibc 动态链接，Ubuntu proot 可用"
        return f"未知解释器 {self.interp}"


class ELFError(Exception):
    pass


def parse_elf(path: Path) -> ELFInfo:
    data = path.read_bytes()
    if len(data) < 64 or data[:4] != ELF_MAGIC:
        raise ELFError(f"{path.name}: 不是 ELF")

    ei_class = data[4]
    ei_data = data[5]
    if ei_data != 1:
        raise ELFError(f"{path.name}: 只支持小端")

    if ei_class == 2:
        (e_type, e_machine, _, _, e_phoff, e_shoff, _, _, e_phentsize, e_phnum) = (
            struct.unpack_from("<HHIQQQIHHH", data, 16)
        )
        bits = 64
    elif ei_class == 1:
        (e_type, e_machine, _, _, e_phoff, e_shoff, _, _, e_phentsize, e_phnum) = (
            struct.unpack_from("<HHIIIIIHHH", data, 16)
        )
        bits = 32
    else:
        raise ELFError(f"{path.name}: 未知 ELF class {ei_class}")

    info = ELFInfo(path=path, machine=MACHINES.get(e_machine, f"0x{e_machine:x}"), bits=bits)

    phdrs: list[tuple[int, int, int, int, int]] = []  # type, offset, vaddr, filesz, memsz
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if off + e_phentsize > len(data):
            break
        if bits == 64:
            p_type, _, p_offset, p_vaddr, _, p_filesz, p_memsz, p_align = struct.unpack_from(
                "<IIQQQQQQ", data, off
            )
        else:
            p_type, p_offset, p_vaddr, _, p_filesz, p_memsz, p_flags, p_align = struct.unpack_from(
                "<IIIIIIII", data, off
            )
        phdrs.append((p_type, p_offset, p_vaddr, p_filesz, p_memsz))

        if p_type == PT_INTERP and p_filesz:
            raw = data[p_offset : p_offset + p_filesz]
            info.interp = raw.split(b"\x00", 1)[0].decode("utf-8", "replace")

    for p_type, p_offset, _, p_filesz, _ in phdrs:
        if p_type != PT_DYNAMIC or not p_filesz:
            continue
        info.needed = _read_needed(data, p_offset, p_filesz, phdrs, bits)

    return info


def _vaddr_to_offset(vaddr: int, phdrs, bits: int) -> int | None:
    for p_type, p_offset, p_vaddr, p_filesz, _ in phdrs:
        if p_type == PT_LOAD and p_vaddr <= vaddr < p_vaddr + p_filesz:
            return p_offset + (vaddr - p_vaddr)
    return None


def _cstr(data: bytes, off: int) -> str:
    if off < 0 or off >= len(data):
        return ""
    end = data.find(b"\x00", off)
    if end < 0:
        end = len(data)
    return data[off:end].decode("utf-8", "replace")


def _read_needed(data: bytes, dyn_off: int, dyn_size: int, phdrs, bits: int) -> list[str]:
    entries: list[tuple[int, int]] = []
    step = 16 if bits == 64 else 8
    fmt = "<qQ" if bits == 64 else "<iI"

    for off in range(dyn_off, dyn_off + dyn_size, step):
        if off + step > len(data):
            break
        tag, val = struct.unpack_from(fmt, data, off)
        if tag == DT_NULL:
            break
        entries.append((tag, val))

    strtab_vaddr = next((v for t, v in entries if t == DT_STRTAB), None)
    if strtab_vaddr is None:
        return []

    strtab_off = _vaddr_to_offset(strtab_vaddr, phdrs, bits)
    if strtab_off is None:
        return []

    out: list[str] = []
    for tag, val in entries:
        if tag == DT_NEEDED:
            name = _cstr(data, strtab_off + val)
            if name:
                out.append(name)
    return out
