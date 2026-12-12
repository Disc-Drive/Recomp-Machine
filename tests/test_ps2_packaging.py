from pathlib import Path
import tempfile
import unittest
import ps2_packaging as p

class PS2PackagingTests(unittest.TestCase):
    def test_remove_desktop_file_only(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            settings=root/"CMakeSettings.json"
            settings.write_text("\ufeff{}")
            cmake=root/"CMakeLists.txt"
            cmake.write_text("project(test)")
            p.remove_desktop_settings(root)
            p.remove_desktop_settings(root)
            self.assertFalse(settings.exists())
            self.assertEqual(cmake.read_text(),"project(test)")

    def test_gradle_uses_existing_pinned_source(self):
        text="                        '-DANDROID_CPP_FEATURES=rtti exceptions',"
        result=p.patch_gradle(text)
        self.assertIn("FETCHCONTENT_SOURCE_DIR_RAYLIB",result)
        self.assertIn("FETCHCONTENT_SOURCE_DIR_SSE2NEON",result)
        self.assertIn(text,result)
        args=p.gradle_arguments(Path("cache"))
        self.assertTrue(args[0].startswith("-Pps2xRaylibDir="))
        self.assertTrue(args[0].endswith("/cache/raylib"))
        self.assertTrue(args[1].endswith("/cache/sse2neon"))
        with self.assertRaises(RuntimeError):
            p.patch_gradle("unexpected layout")
