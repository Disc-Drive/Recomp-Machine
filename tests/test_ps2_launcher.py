import unittest
import xml.etree.ElementTree as ET
import ps2_launcher as p

class LauncherTests(unittest.TestCase):
    def test_manifest_launcher_and_isolated_game(self):
        old='<manifest xmlns:android="http://schemas.android.com/apk/res/android"><application android:hasCode="false"><activity android:name="android.app.NativeActivity"><intent-filter/></activity></application></manifest>'
        app=ET.fromstring(p.patch_manifest(old)).find("application")
        self.assertEqual(app.get(p.ANDROID+"hasCode"),"true")
        native,launcher=app.findall("activity")
        self.assertEqual(native.get(p.ANDROID+"process"),":game")
        self.assertEqual(native.get(p.ANDROID+"exported"),"false")
        self.assertEqual(launcher.get(p.ANDROID+"name"),p.ACTIVITY)
        self.assertIsNone(native.find("intent-filter"))
        self.assertIsNotNone(launcher.find("intent-filter"))
    def test_generated_java_identity(self):
        s=p.java_source("SLUS_213.48",True)
        self.assertIn('"SLUS_213.48"',s)
        self.assertNotIn("MessageDigest",s)
        self.assertNotIn("SHA",s)
        self.assertIn("Intent.ACTION_OPEN_DOCUMENT);",s)
        self.assertIn('i.setType("*/*")',s)
        self.assertIn("Ps2Iso.bootName",s)
        self.assertIn("RECOMP_BOOT_FILE",p.GAME_JAVA)
        self.assertIn("boolean DISC = true",s)
        self.assertNotIn("__BOOT__",s)
        with self.assertRaises(ValueError): p.java_source("../game",True)
    def test_native_logging_patch(self):
        old='''        g_logcatThread = std::thread([]()
                                         {
                                             return;
                                         }
                                         char line[1024];
                                             __android_log_write(ANDROID_LOG_INFO, "ps2x", line);
                                         fclose(reader);
        const std::filesystem::path configuredPath = std::filesystem::path(PS2X_DEFAULT_BOOT_ELF);'''
        result=p.patch_main(old)
        self.assertIn(".recomp-runtime.log",result)
        self.assertIn("std::fflush(runtimeLog)",result)
        self.assertIn('std::getenv("RECOMP_GAME_ROOT")',result)
        with self.assertRaises(ValueError): p.patch_main("wrong revision")
