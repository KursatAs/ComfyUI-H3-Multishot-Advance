import importlib.util
import pathlib
import unittest


MODULE_PATH = (pathlib.Path(__file__).parents[1]
               / "nodes" / "h3_episode_tools.py")
SPEC = importlib.util.spec_from_file_location("h3_episode_tools_test", MODULE_PATH)
EPISODE_TOOLS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EPISODE_TOOLS)


class H3StudioResolutionTests(unittest.TestCase):
    def test_official_resolution_table_at_point_98_mp(self):
        expected = {
            "1:1 (Square)": (1024, 1024),
            "2:3 (Portrait Photo)": (832, 1248),
            "3:2 (Photo)": (1248, 832),
            "3:4 (Portrait Standard)": (864, 1184),
            "4:3 (Standard)": (1184, 864),
            "9:16 (Portrait Widescreen)": (768, 1344),
            "16:9 (Widescreen)": (1344, 768),
            "21:9 (Ultrawide)": (1536, 672),
        }
        for aspect_ratio, resolution in expected.items():
            with self.subTest(aspect_ratio=aspect_ratio):
                self.assertEqual(
                    EPISODE_TOOLS._h3_studio_resolution(
                        aspect_ratio, 0.98),
                    resolution)

    def test_official_resolution_table_at_two_mp(self):
        expected = {
            "1:1 (Square)": (1440, 1440),
            "2:3 (Portrait Photo)": (1184, 1760),
            "3:2 (Photo)": (1760, 1184),
            "3:4 (Portrait Standard)": (1248, 1664),
            "4:3 (Standard)": (1664, 1248),
            "9:16 (Portrait Widescreen)": (1088, 1920),
            "16:9 (Widescreen)": (1920, 1088),
            "21:9 (Ultrawide)": (2208, 960),
        }
        for aspect_ratio, resolution in expected.items():
            with self.subTest(aspect_ratio=aspect_ratio):
                self.assertEqual(
                    EPISODE_TOOLS._h3_studio_resolution(
                        aspect_ratio, 2.0),
                    resolution)

    def test_all_outputs_use_h3_32_pixel_grid(self):
        for aspect_ratio in EPISODE_TOOLS._H3_STUDIO_ASPECT_RATIOS:
            for megapixels in (0.1, 0.7, 0.98, 1.0, 2.0, 16.0):
                with self.subTest(
                        aspect_ratio=aspect_ratio,
                        megapixels=megapixels):
                    width, height = EPISODE_TOOLS._h3_studio_resolution(
                        aspect_ratio, megapixels)
                    self.assertEqual(width % 32, 0)
                    self.assertEqual(height % 32, 0)

    def test_schema_has_fixed_grid_and_hundredth_mp_precision(self):
        required = EPISODE_TOOLS.MultishotAdvanceControls.INPUT_TYPES()[
            "required"]
        self.assertNotIn("multiple", required)
        self.assertEqual(required["megapixels"][1]["default"], 0.98)
        self.assertEqual(required["megapixels"][1]["step"], 0.01)
        self.assertEqual(required["megapixels"][1]["round"], 0.01)


if __name__ == "__main__":
    unittest.main()
