import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import workflow as w
import native_backends as n

class WorkflowTests(unittest.TestCase):
    def test_platform_and_target_are_independent(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t); (p/"gradlew.bat").touch();(p/"settings.gradle").touch()
            options={**w.DEFAULTS,"target":"Android","android_runtime":str(p)}
            backend,actions,generate=w.plan(options,"game.z64")
            self.assertEqual(backend,n.PROFILES[2])
            self.assertEqual(actions,["Android ARM64 APK"])
            self.assertFalse(generate)

    def test_no_gba_assumption(self):
        with self.assertRaises(ValueError):
            w.plan(w.DEFAULTS,"game.xex")
        self.assertEqual(w.plan(w.DEFAULTS,"game.gba")[1],["Native translation","Differential verification"])

    def test_project_config_roundtrip(self):
        with tempfile.TemporaryDirectory() as t:
            opts={**w.DEFAULTS,"target":"Windows and Android","runtime":"my source"}
            w.save(t,opts)
            self.assertEqual(w.load(t),opts)

    def test_windows_android_flow(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);root=p/"runtime";root.mkdir()
            (root/"CMakeLists.txt").touch();(root/"gradlew.bat").touch();(root/"settings.gradle").touch()
            opts={**w.DEFAULTS,"target":"Windows and Android","runtime":str(root)}
            with patch.object(w.core,"run_command",return_value=0) as run, \
                 patch.object(w.android_build,"build",return_value=(0,[str(p/"game.apk")])):
                rc,report=w.run(p,"game.z64",opts,"","",threading.Event(),p/"log",lambda s:None)
            self.assertEqual(rc,0)
            self.assertEqual(run.call_count,2)
            self.assertEqual(report["status"],"Build finished")
            self.assertEqual(report["artifacts"],[str(p/"game.apk")])
            self.assertEqual(json.loads((p/"artifacts"/"last-build.json").read_text()),report)

    def test_failure_stops_before_android(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/"CMakeLists.txt").touch();(p/"gradlew.bat").touch();(p/"settings.gradle").touch()
            opts={**w.DEFAULTS,"target":"Windows and Android","runtime":str(p)}
            with patch.object(w.core,"run_command",return_value=1),patch.object(w.android_build,"build") as build:
                rc,report=w.run(p,"game.z64",opts,"","",threading.Event(),p/"log",lambda s:None)
            self.assertEqual(rc,1)
            self.assertEqual(report["status"],"Build failed")
            build.assert_not_called()
