import os
from pathlib import Path
import struct
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile
import android_build as a

class AndroidBuildTests(unittest.TestCase):
    def make_apk(self,p,machine=183):
        header=bytearray(20)
        header[:6]=b"\x7fELF\x02\x01"
        struct.pack_into("<H",header,18,machine)
        with zipfile.ZipFile(p,"w") as z:
            z.writestr("AndroidManifest.xml",b"manifest")
            z.writestr("lib/arm64-v8a/libgame.so",header)

    def test_arm64_payload(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"game.apk"
            self.make_apk(p)
            self.assertEqual(a.check_apk(p),1)
            self.make_apk(p,62)
            with self.assertRaises(ValueError):a.check_apk(p)

    def test_gradle_project_detection(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t); root=p/"android";root.mkdir()
            (root/"gradlew.bat").touch()
            (root/"settings.gradle.kts").touch()
            self.assertEqual(a.gradle_root(p),root.resolve())
            self.assertEqual(a.gradle_root(root),root.resolve())
            with self.assertRaises(ValueError):a.gradle_root("")

    def test_build_checks_and_copies(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t); root=p/"runtime";root.mkdir()
            (root/"gradlew.bat").touch();(root/"settings.gradle").touch()
            sdk=p/"sdk";java=p/"jdk";jar=p/"apksigner.jar";jar.touch()
            apk=root/"app/build/outputs/apk/debug/app-debug.apk"
            def command(args,cwd,log,**kwargs):
                if args[0]=="cmd.exe":
                    apk.parent.mkdir(parents=True,exist_ok=True)
                    self.make_apk(apk)
                return 0
            with patch.object(a,"sdk_root",return_value=sdk),patch.object(a,"java_root",return_value=java), \
                 patch.object(a,"environment",return_value={}),patch.object(a,"signer_jar",return_value=jar), \
                 patch.object(a.core,"run_command",side_effect=command) as run:
                rc,files=a.build(p,root,"","",threading.Event(),p/"log",lambda s:None,game="Yakuza.iso")
            self.assertEqual(rc,0)
            self.assertEqual(len(files),1)
            self.assertEqual(Path(files[0]).name,"Yakuza Recomp.apk")
            self.assertEqual(a.check_apk(files[0]),1)
            self.assertEqual(run.call_count,2)
            self.assertIn("assembleDebug",run.call_args_list[0].args[0])
            self.assertIn("verify",run.call_args_list[1].args[0])
            self.assertEqual(Path(files[0]).parent,p/"artifacts"/"android")
