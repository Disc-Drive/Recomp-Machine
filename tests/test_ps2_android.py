import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import ps2_android as p
import workflow as w

class PS2AndroidTests(unittest.TestCase):
    def test_disc_boot(self):
        members=["SYSTEM.CNF","SLUS_203.12;1","DATA/FILE.BIN"]
        self.assertEqual(p.boot_member("BOOT2 = cdrom0:\\SLUS_203.12;1\nVER = 1.00",members),
            ("SLUS_203.12;1","SLUS_203.12"))
        with self.assertRaises(ValueError):p.boot_member("BOOT = cdrom:\\PSX.EXE",members)
        with self.assertRaises(ValueError):p.member_key("../bad")
    def test_elf_identity(self):
        data=bytearray(52);data[:6]=b"\x7fELF\x01\x01"
        data[16:18]=(2).to_bytes(2,"little");data[18:20]=(8).to_bytes(2,"little")
        self.assertEqual(p.validate_elf(bytes(data)),bytes(data))
        data[18]=62
        with self.assertRaises(ValueError):p.validate_elf(bytes(data))
    def test_ps2_android_plan(self):
        opts={**w.DEFAULTS,"target":"Android"}
        backend,actions,generate=w.plan(opts,"game.iso")
        self.assertEqual(backend,p.PROFILE)
        self.assertEqual(actions,["PS2 native Android build","Android ARM64 APK"])
        self.assertFalse(generate)
    def test_generated_files_required(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);src=root/"src";src.mkdir();dst=root/"dest"
            with self.assertRaises(RuntimeError):p.stage_generated(src,dst)
            for name in ("register_functions.cpp","fun.cpp","ps2_recompiled_functions.h","ps2_recompiled_stubs.h"):
                (src/name).write_text("test")
            self.assertEqual(p.stage_generated(src,dst),1)
            self.assertTrue((dst/"fun.cpp").is_file())
