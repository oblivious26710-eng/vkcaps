"""在内存里拼一个最小 PE，用于解析器单测。"""
import struct

def build_pe(machine=0x8664, dll="d3d11.dll", func="D3D11CreateDevice", dotnet=False, bits=64):
    size = 0x700
    buf = bytearray(size)
    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, 0x40)

    buf[0x40:0x44] = b"PE\x00\x00"
    coff = 0x44
    # machine, nsections, ts, symptr, nsyms, optsize, chars
    struct.pack_into("<HHIIIHH", buf, coff, machine, 1, 0, 0, 0, 0xF0, 0x22)

    opt = 0x58
    magic = 0x20B if bits == 64 else 0x10B
    dir_base = opt + (112 if bits == 64 else 96)
    struct.pack_into("<H", buf, opt, magic)
    struct.pack_into("<H", buf, opt + 68, 2)          # subsystem GUI
    # data dirs: [1] import, [14] CLR
    struct.pack_into("<II", buf, dir_base + 1 * 8, 0x1000, 0x28)
    struct.pack_into("<II", buf, dir_base + 14 * 8, 0x1080 if dotnet else 0, 8)

    sec = opt + 0xF0
    struct.pack_into("<8sIIII", buf, sec, b".text", 0x200, 0x1000, 0x200, 0x400)

    base = 0x400  # RVA 0x1000 -> 文件偏移 0x400

    def rva(v): return base + (v - 0x1000)

    struct.pack_into("<IIIII", buf, rva(0x1000), 0x1040, 0, 0, 0x1030, 0x1050)
    # 第二个描述符全零（缓冲区本来就是零）

    name = dll.encode() + b"\x00"
    buf[rva(0x1030):rva(0x1030) + len(name)] = name

    if bits == 64:
        struct.pack_into("<Q", buf, rva(0x1040), 0x1060)
        struct.pack_into("<Q", buf, rva(0x1050), 0x1060)
    else:
        struct.pack_into("<I", buf, rva(0x1040), 0x1060)
        struct.pack_into("<I", buf, rva(0x1050), 0x1060)

    hn = b"\x00\x00" + func.encode() + b"\x00"
    off = rva(0x1060)
    buf[off:off + len(hn)] = hn
    return bytes(buf)
