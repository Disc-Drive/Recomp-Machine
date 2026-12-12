import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

import android_build
import ps2_android as ps2
import ps2_launcher
import ps2_review
import ps2_windows
import reconstruction
import workflow

TRAP='throw std::runtime_error("Unhandled opcode: 0x3F at 0x104040 raw=0xFEDECBA0");'

class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name).resolve()
        self.folder=self.p/"recomp-generated"
        self.folder.mkdir()
        self.cpp=self.folder/"game.cpp"
        self.cancel=threading.Event()
        self.log=self.p/"build.log"
        self.elf=self.p/"SLUS_123.45"
        raw=bytearray(52)
        raw[:6]=b"\x7fELF\x01\x01"
        raw[16:20]=b"\x02\x00\x08\x00"
        self.elf.write_bytes(raw)
        self.sha=ps2.identity(self.elf)
        self.iso=self.p/"Yakuza.iso"
        self.iso.write_bytes(b"fixture")

    def test_windows_and_both(self):
        options={**workflow.DEFAULTS,"target":"Windows and Android"}
        self.assertEqual(workflow.plan(options,self.iso)[1],
                     ["PS2 native Windows build","PS2 native Android build","Android ARM64 APK"])
        with patch.object(ps2,"build",side_effect=[(0,["game.exe"],{}),(0,["game.apk"],{})]) as build:
            rc,report=workflow.run(self.p,self.iso,options,"","",self.cancel,self.log,Mock())
        self.assertEqual(rc,0)
        self.assertEqual(report["artifacts"],["game.exe","game.apk"])
        self.assertTrue(build.call_args_list[0].kwargs["windows"])
        self.assertNotIn("windows",build.call_args_list[1].kwargs)

    def test_iso_analysis_and_export_identity(self):
        with patch.object(ps2,"disc_listing",return_value=([],self.elf.name,self.elf.name)), \
             patch.object(ps2,"tar_program",return_value="tar"),patch.object(ps2,"capture",return_value=self.elf.read_bytes()):
            path=ps2.analysis_elf(self.p,self.iso)
        self.assertEqual(ps2.identity(path),self.sha)
        export=self.p/"analysis"/"old"/"functions"
        export.mkdir(parents=True)
        (export/"summary.txt").touch()
        (export/"a.c").touch()
        self.assertIsNone(reconstruction.latest_export(self.p,self.sha))
        (export.parent/"boot.sha256").write_text("wrong")
        self.assertIsNone(reconstruction.latest_export(self.p,self.sha))
        (export.parent/"boot.sha256").write_text(self.sha)
        self.assertEqual(reconstruction.latest_export(self.p,self.sha),export)

    def test_staged_windows_disc(self):
        def run(stage,args,cwd,**kwargs):
            if "-xf" in args:
                dest=Path(args[-1])
                (dest/"SYSTEM.CNF;1").write_text("test")
                (dest/"DATA.BIN;1").write_bytes(b"game data")
            return 0
        runner=self.p/"win"/"ps2xRuntime"/"ps2EntryRunner.exe"
        runner.parent.mkdir(parents=True)
        runner.write_bytes(b"fixture")
        args=(self.p,self.p,self.iso,self.elf,self.sha,run,self.cancel,lambda:"tar",ps2.identity)
        rc,paths=ps2_windows.build(*args)
        self.assertEqual(rc,0)
        game=Path(paths[0])
        self.assertEqual(game.name,"Yakuza Recomp.exe")
        data=next(game.parent.glob("game-*"))
        self.assertTrue((data/"DATA.BIN").is_file())
        (data/self.elf.name).write_bytes(b"other game")
        with self.assertRaises(ValueError):
            ps2_windows.build(*args)

    def test_label_and_rebuild(self):
        title=android_build.game_title("R & B Recomp.iso")
        self.assertEqual(title,"R & B Recomp")
        xml='<manifest xmlns:android="http://schemas.android.com/apk/res/android"><application><activity android:name="android.app.NativeActivity"/></application></manifest>'
        app=ET.fromstring(ps2_launcher.patch_manifest(xml,title)).find("application")
        self.assertEqual(app.get(ps2_launcher.ANDROID+"label"),title)
        dest=self.p/"Yakuza Recomp.apk"
        dest.write_bytes(b"old")
        android_build.publish(self.elf,dest)
        self.assertEqual(dest.read_bytes(),self.elf.read_bytes())
        with self.assertRaises(FileNotFoundError):
            android_build.publish(self.p/"missing",dest)
        self.assertEqual(dest.read_bytes(),self.elf.read_bytes())

    def test_review_after_ai_error(self):
        self.cpp.write_text(TRAP+"\n"+TRAP)
        client=Mock()
        client.chat.side_effect=RuntimeError("unavailable")
        result=ps2_review.review(self.p,self.folder,self.sha,(client,"model",500),self.cancel,Mock())
        self.assertEqual(result["exception_sites"],2)
        self.assertEqual(result["distinct_addresses"],1)
        report=json.loads(Path(result["report"]).read_text())
        self.assertEqual(report["sites"][0]["address"],"00104040")
        self.assertEqual(report["review_error"],"RuntimeError")
        self.assertIn(TRAP,self.cpp.read_text())

    @unittest.skipUnless(shutil.which("g++"),"Needs a host C++ compiler")
    def test_compiled_trap(self):
        self.cpp.write_text('#include <stdexcept>\nint main(){try{'+TRAP+'}catch(const std::runtime_error&){return 7;}return 0;}')
        ps2_review.review(self.p,self.folder,self.sha,None,self.cancel,Mock())
        exe=self.p/"probe.exe"
        subprocess.run(["g++","-std=c++17",str(self.cpp),"-o",str(exe)],check=True)
        result=subprocess.run([str(exe)],cwd=self.p,capture_output=True)
        self.assertEqual(result.returncode,7)
        self.assertIn("0x104040 raw=0xFEDECBA0",(self.p/".recomp-trap.txt").read_text())

    def try_repair(self,choice,success):
        self.cpp.write_text("original")
        model=Mock()
        model.chat.return_value=(choice,"stop")
        def build():
            if self.cpp.read_text().startswith("#include"):
                return (0,["ok"]) if success else (2,[])
            with self.log.open("a") as f:
                f.write("recomp-generated/game.cpp:4:5: error: no member named 'memcpy' in namespace 'std'\n")
            return 1,[]
        return ps2_review.compile_with_retry(build,self.folder,self.log,(model,"test",64),self.cancel,Mock())

    def test_verified_retry(self):
        self.assertEqual(self.try_repair("cstring",True),(0,["ok"]))
        self.assertEqual(self.cpp.read_text(),"#include <cstring>\noriginal")

    def test_rollback(self):
        self.assertEqual(self.try_repair("cstring",False),(2,[]))
        self.assertEqual(self.cpp.read_text(),"original")

    def test_reject_untrusted_model_text(self):
        self.assertEqual(self.try_repair("cstring\n#include <other>",True),(1,[]))
        self.assertEqual(self.cpp.read_text(),"original")
