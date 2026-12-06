import unittest
from pathlib import Path

from agb_core.elf import ELFError, parse_elf


class ELFTests(unittest.TestCase):
    def test_system_binary_is_glibc_aarch64(self):
        info = parse_elf(Path("/bin/ls"))
        self.assertEqual(info.machine, "aarch64")
        self.assertEqual(info.bits, 64)
        self.assertTrue(info.interp and "ld-linux" in info.interp)
        self.assertFalse(info.is_android)
        self.assertTrue(info.is_glibc)
        self.assertIn("glibc", info.verdict())

    def test_not_elf(self):
        with self.assertRaises(ELFError):
            parse_elf(Path("/etc/hostname"))


if __name__ == "__main__":
    unittest.main()
