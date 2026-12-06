import unittest

from agb_core.caps import DeviceCaps
from agb_core.pe import PEInfo
from agb_core.planner import detect_api, make_plan
from pathlib import Path

VK13 = (1, 3, 0)
VK11 = (1, 1, 0)
VK10 = (1, 0, 0)


def pe(machine="x86_64", imports=("d3d11.dll",), funcs=(), dotnet=False):
    return PEInfo(path=Path("game.exe"), machine=machine, bits=64,
                  imports=list(imports), import_functions=set(funcs), is_dotnet=dotnet)


def caps(version=VK13, exts=(), gpu="Mali-G720", driver="panvk"):
    return DeviceCaps(gpu_name=gpu, driver=driver, vulkan_version=version,
                      extensions=set(exts))


class DetectionTests(unittest.TestCase):
    def test_priority_picks_highest_api(self):
        api, _ = detect_api(pe(imports=("d3d11.dll", "d3d9.dll")))
        self.assertEqual(api, "d3d11")

    def test_d3d12(self):
        api, _ = detect_api(pe(imports=("d3d12.dll",)))
        self.assertEqual(api, "d3d12")

    def test_no_graphics(self):
        api, _ = detect_api(pe(imports=("kernel32.dll",)))
        self.assertEqual(api, "none")


class PlannerTests(unittest.TestCase):
    def test_d3d11_on_vk13_gets_dxvk2(self):
        plan = make_plan(pe(), caps())
        self.assertEqual(plan.backend, "dxvk-2.x")
        self.assertTrue(plan.supported)

    def test_d3d11_on_vk11_downgrades(self):
        plan = make_plan(pe(), caps(version=VK11))
        self.assertEqual(plan.backend, "dxvk-1.10")
        self.assertTrue(plan.supported)

    def test_d3d11_on_vk10_unsupported(self):
        plan = make_plan(pe(), caps(version=VK10))
        self.assertEqual(plan.backend, "wined3d")
        self.assertFalse(plan.supported)

    def test_d3d12_needs_descriptor_indexing(self):
        plan = make_plan(pe(imports=("d3d12.dll",)), caps())
        self.assertEqual(plan.backend, "wined3d")
        self.assertFalse(plan.supported)

        ok = make_plan(pe(imports=("d3d12.dll",)), caps(exts=("VK_EXT_descriptor_indexing",)))
        self.assertEqual(ok.backend, "vkd3d-proton")
        self.assertTrue(ok.supported)
        self.assertEqual(ok.confidence, "low")  # Mali 上结论不可靠

    def test_d3d8_goes_through_d3d8to9(self):
        plan = make_plan(pe(imports=("d3d8.dll",)), caps())
        self.assertEqual(plan.backend, "d3d8to9")
        self.assertIn("d3d8to9", plan.components)

    def test_opengl_uses_zink(self):
        plan = make_plan(pe(imports=("opengl32.dll",)), caps())
        self.assertEqual(plan.backend, "zink")
        self.assertEqual(plan.env.get("GALLIUM_DRIVER"), "zink")

    def test_arm64_binary_rejected(self):
        plan = make_plan(pe(machine="arm64"), caps())
        self.assertFalse(plan.supported)

    def test_mali_marks_low_confidence(self):
        plan = make_plan(pe(), caps())
        self.assertEqual(plan.confidence, "low")
        self.assertTrue(any("Mali" in w for w in plan.warnings))

    def test_unknown_driver_warns(self):
        plan = make_plan(pe(), caps(driver="unknown", gpu="unknown"))
        self.assertEqual(plan.confidence, "low")

    def test_dotnet_warning(self):
        plan = make_plan(pe(dotnet=True), caps())
        self.assertTrue(any(".NET" in w for w in plan.warnings))

    def test_panvk_env(self):
        plan = make_plan(pe(), caps())
        self.assertEqual(plan.env.get("MESA_VK_DEVICE_SELECT"), "panvk")


if __name__ == "__main__":
    unittest.main()


class FalsePositiveTests(unittest.TestCase):
    def test_gdi32_only_is_not_opengl(self):
        api, _ = detect_api(pe(imports=("kernel32.dll", "gdi32.dll", "user32.dll")))
        self.assertEqual(api, "none")

    def test_opengl_still_detected(self):
        api, _ = detect_api(pe(imports=("opengl32.dll", "gdi32.dll")))
        self.assertEqual(api, "opengl")


class BackwardCompatibilityTests(unittest.TestCase):
    def test_no_bc_support_blocks_dxvk(self):
        device = caps()
        device.texture_compression_bc = False
        plan = make_plan(pe(), device)
        self.assertEqual(plan.backend, "wined3d")
        self.assertFalse(plan.supported)
        self.assertTrue(any("BC 纹理" in w for w in plan.evidence + plan.warnings))

    def test_unknown_bc_warns_but_proceeds(self):
        plan = make_plan(pe(), caps())  # 默认 None
        self.assertEqual(plan.backend, "dxvk-2.x")
        self.assertTrue(any("BC" in w for w in plan.warnings))

    def test_vkd3d_has_no_dxr_config(self):
        device = caps(exts=("VK_EXT_descriptor_indexing",))
        plan = make_plan(pe(imports=("d3d12.dll",)), device)
        self.assertEqual(plan.backend, "vkd3d-proton")
        self.assertNotIn("dxr", plan.env.get("VKD3D_CONFIG", ""))
