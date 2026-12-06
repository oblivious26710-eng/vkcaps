import tempfile, unittest
from pathlib import Path

from agb_core.pe import PEError, parse_pe
from tests.pe_builder import build_pe


class PEParserTests(unittest.TestCase):
    def _parse(self, **kw):
        data = build_pe(**kw)
        with tempfile.NamedTemporaryFile(suffix=".exe", delete=False) as f:
            f.write(data)
            p = Path(f.name)
        try:
            return parse_pe(p)
        finally:
            p.unlink()

    def test_machine_and_bits(self):
        info = self._parse(machine=0x8664)
        self.assertEqual(info.machine, "x86_64")
        self.assertEqual(info.bits, 64)
        self.assertTrue(info.arch_ok_for_box64)

    def test_imports_and_functions(self):
        info = self._parse()
        self.assertEqual(info.imports, ["d3d11.dll"])
        self.assertIn("D3D11CreateDevice", info.import_functions)

    def test_arm64_not_translatable(self):
        info = self._parse(machine=0xAA64)
        self.assertFalse(info.arch_ok_for_box64)

    def test_not_pe(self):
        with self.assertRaises(PEError):
            parse_pe(Path("/etc/hostname"))


if __name__ == "__main__":
    unittest.main()


class PE32Tests(unittest.TestCase):
    """32 位 PE 的 thunk 是 4 字节，之前的实现按 8 字节读会错位。"""

    def _parse(self, **kw):
        import tempfile
        data = build_pe(bits=32, machine=0x014C, **kw)
        with tempfile.NamedTemporaryFile(suffix=".exe", delete=False) as f:
            f.write(data)
            p = Path(f.name)
        try:
            return parse_pe(p)
        finally:
            p.unlink()

    def test_pe32_bits(self):
        info = self._parse()
        self.assertEqual(info.bits, 32)
        self.assertEqual(info.machine, "x86")

    def test_pe32_imports_parsed(self):
        info = self._parse(dll="d3d9.dll", func="Direct3DCreate9")
        self.assertEqual(info.imports, ["d3d9.dll"])
        self.assertIn("Direct3DCreate9", info.import_functions)
