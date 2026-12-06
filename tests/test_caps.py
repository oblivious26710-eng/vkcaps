import unittest

from agb_core.caps import DeviceCaps, from_android_props, from_vulkaninfo


class VulkaninfoParsingTests(unittest.TestCase):
    """真机 vulkaninfo 的结构随版本变化，解析必须容错。"""

    def test_nested_capabilities_shape(self):
        data = {
            "capabilities": {
                "deviceProperties": {
                    "deviceName": "Mali-G720 MC12",
                    "apiVersion": "1.3.275",
                    "driverInfo": "PanVK",
                },
                "deviceFeatures": {"textureCompressionBC": True},
                "deviceExtensions": {
                    "VK_KHR_swapchain": {"extensionName": "VK_KHR_swapchain"},
                    "VK_EXT_descriptor_indexing": {"extensionName": "VK_EXT_descriptor_indexing"},
                },
            }
        }
        caps = from_vulkaninfo(data)
        self.assertEqual(caps.gpu_name, "Mali-G720 MC12")
        self.assertEqual(caps.driver, "panvk")
        self.assertEqual(caps.vulkan_version, (1, 3, 275))
        self.assertIn("VK_KHR_swapchain", caps.extensions)
        self.assertEqual(len(caps.extensions), 2)
        self.assertIs(caps.texture_compression_bc, True)

    def test_flat_shape_with_lists(self):
        data = {
            "VkPhysicalDeviceProperties": {
                "deviceName": "Mali-G715",
                "apiVersion": "1.1.0",
                "driverName": "Mali Proprietary",
            },
            "DeviceExtensions": {
                "VK_KHR": ["VK_KHR_swapchain"],
                "VK_EXT": ["VK_EXT_calibrated_timestamps"],
            },
        }
        caps = from_vulkaninfo(data)
        self.assertEqual(caps.gpu_name, "Mali-G715")
        self.assertEqual(caps.driver, "proprietary")
        self.assertIn("VK_KHR_swapchain", caps.extensions)
        self.assertIn("VK_EXT_calibrated_timestamps", caps.extensions)
        self.assertIsNone(caps.texture_compression_bc)

    def test_bc_false_is_detected(self):
        caps = from_vulkaninfo({"deviceFeatures": {"textureCompressionBC": False}})
        self.assertIs(caps.texture_compression_bc, False)

    def test_empty_json_is_conservative(self):
        caps = from_vulkaninfo({})
        self.assertEqual(caps.gpu_name, "unknown")
        self.assertEqual(caps.extensions, set())
        self.assertIsNone(caps.texture_compression_bc)

    def test_android_props(self):
        caps = from_android_props({"ro.hardware.vulkan": "1.3", "ro.board.platform": "mt6991"})
        self.assertEqual(caps.vulkan_version, (1, 3, 0))
        self.assertEqual(caps.source, "android-props")
        self.assertEqual(caps.extensions, set())


class DeviceCapsTests(unittest.TestCase):
    def test_summary_reports_bc(self):
        caps = DeviceCaps(gpu_name="Mali-G720", driver="panvk",
                          vulkan_version=(1, 3, 0), texture_compression_bc=True)
        self.assertIn("BC 纹理 支持", caps.summary())

    def test_summary_unknown_bc(self):
        self.assertIn("BC 纹理 未知", DeviceCaps().summary())


if __name__ == "__main__":
    unittest.main()
