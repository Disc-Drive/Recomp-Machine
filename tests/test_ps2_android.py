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

class LargeFunctionTests(unittest.TestCase):
    def test_per_source_options(self):
        import json
        import shutil
        import subprocess
        if not all(shutil.which(tool) for tool in ("cmake","ninja","g++")):
            self.skipTest("Requires CMake, Ninja and g++")
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            sizes={"sub_big.cpp":8361192,"register_functions.cpp":4088551,
                   "sub_small.cpp":1048575,"sub_edge.cpp":1048576}
            for name,size in sizes.items():
                (root/name).write_bytes(b" " * size)
            (root/"CMakeLists.txt").write_text("""
cmake_minimum_required(VERSION 3.18)
project(sample CXX)
file(GLOB RECOMP_GENERATED "${CMAKE_CURRENT_SOURCE_DIR}/*.cpp")
""" + p.LARGE_FUNCTION_OPTIONS + """
add_library(sample STATIC ${RECOMP_GENERATED})
target_compile_options(sample PRIVATE -O2 -g)
""")
            for android in ("ON","OFF"):
                build=root/android
                subprocess.run(["cmake","-S",folder,"-B",str(build),"-G","Ninja",
                    "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON","-DANDROID="+android],
                    check=True,capture_output=True)
                commands=json.loads((build/"compile_commands.json").read_text())
                self.assertEqual(len(commands),len(sizes))
                for item in commands:
                    name=Path(item["file"]).name
                    expected=android=="ON" and name in ("sub_big.cpp","sub_edge.cpp")
                    command=item["command"]
                    self.assertEqual("-O0" in command,expected)
                    self.assertEqual("-g0" in command,expected)
                    if expected:
                        self.assertLess(command.index("-O2"),command.index("-O0"))
