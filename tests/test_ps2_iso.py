"""Run the actual APK reader against a sparse disc above the 4 GiB boundary."""
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

import ps2_iso


def record(name, sector, size, flags=0):
    length = (34 + len(name)) & ~1
    data = bytearray(length)
    data[0] = length
    struct.pack_into("<I", data, 2, sector)
    struct.pack_into("<I", data, 10, size)
    data[25] = flags
    data[32] = len(name)
    data[33:33+len(name)] = name
    return data


def fixture(path):
    descriptor = bytearray(2048)
    descriptor[:7] = b"\x01CD001\x01"
    struct.pack_into("<H", descriptor, 128, 2048)
    descriptor[156:190] = record(b"\0", 20, 2048, 2)
    cnf = b"BOOT2 = cdrom0:\\OTHER_123.45;1\r\n"
    directory = (record(b"SYSTEM.CNF;1", 21, len(cnf)) +
                 record(b"OTHER_123.45;1", 22, 3) +
                 record(b"DATA", 23, 2048, 2))
    with path.open("wb") as out:
        out.truncate(4369940480)
        for sector, data in [(16, descriptor), (20, directory), (21, cnf), (22, b"elf"),
                             (23, record(b"FILE.BIN;1", 2100000, 4)), (2100000, b"late")]:
            out.seek(sector*2048)
            out.write(data)


PROBE = r'''package com.ps2x.runner;
import java.io.*;
import java.nio.file.Files;
public class Probe {
    public static void main(String[] args) throws Exception {
        File folder=new File("import");
        folder.mkdir();
        try(FileInputStream in=new FileInputStream("game.iso")) {
            new Ps2Iso(in.getChannel(),folder).extract((done,total) -> {});
        }
        if(!Ps2Iso.bootName(folder,"SLUS_213.48").equals("OTHER_123.45"))
            throw new AssertionError("Did not follow the selected disc");
        byte[] data=Files.readAllBytes(new File(folder,"DATA/FILE.BIN").toPath());
        if(!new String(data,"US-ASCII").equals("late")) throw new AssertionError("Invalid data");
    }
}
'''


class IsoTest(unittest.TestCase):
    def test_iso_import(self):
        java = shutil.which("java")
        compiler = shutil.which("javac")
        if not java:
            self.skipTest("Java unavailable")
        if compiler:
            command = [compiler]
        elif "jdk.compiler@" in subprocess.run([java,"--list-modules"],capture_output=True,text=True).stdout:
            command = [java,"-m","jdk.compiler/com.sun.tools.javac.Main"]
        else:
            self.skipTest("Java compiler unavailable")
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            fixture(root/"game.iso")
            (root/"Ps2Iso.java").write_text(ps2_iso.SOURCE, encoding="utf-8")
            (root/"Probe.java").write_text(PROBE, encoding="utf-8")
            subprocess.run(command+["-d",".","Ps2Iso.java","Probe.java"],cwd=root,check=True)
            subprocess.run([java,"-cp",".","com.ps2x.runner.Probe"],cwd=root,check=True)
