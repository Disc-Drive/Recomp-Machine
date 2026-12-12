import tempfile
import unittest
from pathlib import Path
from live_log import LiveLog

class LiveLogTests(unittest.TestCase):
    def test_incremental_and_split_progress(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"ghidra.log"
            r=LiveLog(p)
            self.assertEqual(r.read(),"")
            p.write_bytes(b"Starting\nExport pro")
            self.assertEqual(r.read(),"Starting\nExport pro")
            with p.open("ab") as f:
                f.write(b"gress: 25 exported, 2 failed\n")
            self.assertEqual(r.read(),"gress: 25 exported, 2 failed\n")
            self.assertEqual(r.progress,(25,2))
            self.assertEqual(r.read(),"")
            r.finished=True
            self.assertEqual(r.read(),"")
            self.assertTrue(r.drained)

    def test_split_utf8_and_bounded_reads(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"log"
            p.write_bytes("aéz".encode())
            r=LiveLog(p)
            self.assertEqual(r.read(2),"a")
            r.finished=True
            self.assertEqual(r.read(2),"éz")
            self.assertFalse(r.drained)
            self.assertEqual(r.read(2),"")
            self.assertTrue(r.drained)
