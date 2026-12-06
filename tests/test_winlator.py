import tempfile
import unittest
import zipfile
from pathlib import Path

from agb_core.winlator import analyze, classify, extract_apk, index_apk


def make_apk(path: Path) -> None:
    ls = Path("/bin/ls").read_bytes()
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("assets/box64/box64", ls)
        zf.writestr("assets/wine/bin/wine64", ls)
        zf.writestr("assets/rootfs.tar.xz", b"x" * 128)
        zf.writestr("res/other.txt", b"nope")


class WinlatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.apk = self.root / "winlator.apk"
        make_apk(self.apk)

    def tearDown(self):
        self.tmp.cleanup()

    def test_classify(self):
        self.assertEqual(classify("assets/box64/box64"), "box64")
        self.assertEqual(classify("assets/wine/bin/wine64"), "wine")
        self.assertEqual(classify("assets/rootfs.tar.xz"), "rootfs")
        self.assertEqual(classify("res/other.txt"), "other")

    def test_index_only_assets(self):
        names = [e.name for e in index_apk(self.apk)]
        self.assertTrue(all(n.startswith("assets/") for n in names))
        self.assertEqual(len(names), 3)

    def test_analyze_finds_glibc_binaries(self):
        report = analyze(self.apk)
        self.assertGreaterEqual(len(report.binaries), 2)
        self.assertIn("glibc", report.verdict())

    def test_extract_filtered(self):
        out = self.root / "out"
        files = extract_apk(self.apk, out, {"wine"})
        self.assertEqual(len(files), 1)
        self.assertTrue((out / "wine/bin/wine64").exists())
        self.assertFalse((out / "box64/box64").exists())

    def test_empty_assets(self):
        apk = self.root / "empty.apk"
        with zipfile.ZipFile(apk, "w") as zf:
            zf.writestr("res/x.txt", b"hi")
        report = analyze(apk)
        self.assertEqual(report.components, {})
        self.assertTrue(report.warnings)


if __name__ == "__main__":
    unittest.main()
