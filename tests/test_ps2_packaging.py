from pathlib import Path
import tempfile
import unittest
import ps2_packaging as p

class PS2PackagingTests(unittest.TestCase):
    def test_remove_desktop_file_only(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            settings=root/"CMakeSettings.json"
            settings.write_text("\ufeff{}", encoding="utf-8")
            cmake=root/"CMakeLists.txt"
            cmake.write_text("project(test)")
            p.remove_desktop_settings(root)
            p.remove_desktop_settings(root)
            self.assertFalse(settings.exists())
            self.assertEqual(cmake.read_text(),"project(test)")

    def test_gradle_uses_existing_pinned_source(self):
        text="                        '-DANDROID_CPP_FEATURES=rtti exceptions',\n            path '../../CMakeLists.txt'"
        result=p.patch_gradle(text)
        self.assertIn("FETCHCONTENT_SOURCE_DIR_RAYLIB",result)
        self.assertIn("FETCHCONTENT_SOURCE_DIR_SSE2NEON",result)
        self.assertIn("CMAKE_OBJECT_PATH_MAX=200",result)
        self.assertIn("buildStagingDirectory file(project.property",result)
        self.assertIn("path '../../CMakeLists.txt'",result)
        args=p.gradle_arguments(Path("cache"),Path("short")/"game")
        self.assertTrue(args[0].startswith("-Pps2xRaylibDir="))
        self.assertTrue(args[0].endswith("/cache/raylib"))
        self.assertTrue(args[1].endswith("/cache/sse2neon"))
        self.assertTrue(args[2].startswith("-Pps2xNativeDir="))
        self.assertTrue(args[2].endswith("/short/game"))
        with self.assertRaises(RuntimeError):
            p.patch_gradle("unexpected layout")

    def test_raylib_glue_source_is_copied_not_reimplemented(self):
        source='    list(APPEND raylib_sources ${ANDROID_NDK}/sources/android/native_app_glue/android_native_app_glue.c)'
        result=p.patch_raylib(source)
        self.assertIn('configure_file("${ANDROID_NDK}/sources/android/native_app_glue/android_native_app_glue.c"',result)
        self.assertIn('"${CMAKE_CURRENT_BINARY_DIR}/android_native_app_glue.c" COPYONLY)',result)
        self.assertIn('list(APPEND raylib_sources "${CMAKE_CURRENT_BINARY_DIR}/android_native_app_glue.c")',result)
        self.assertNotIn(source,result)
        with self.assertRaises(RuntimeError):
            p.patch_raylib("unexpected layout")
