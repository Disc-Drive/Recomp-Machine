import hashlib
from pathlib import Path
import tempfile
import unittest
import diagnostics as d

class DiagnosticsTests(unittest.TestCase):
    def test_error_counts_timings_and_tail(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"ghidra.log"
            p.write_text("Command: test\nWARN Unable to resolve constructor\n"
                         "WARN Unable to resolve constructor\n"
                         "Create Function 853.639 secs\n"
                         "ERROR REPORT: Analysis timed out at 900 seconds\n"
                         "Export progress: 1805 exported, 220 failed\n")
            result=d.log_summary(p)
            self.assertIn('"Instruction decoding errors": 2',result)
            self.assertIn("853.639 secs",result)
            self.assertIn("1805 exported, 220 failed",result)

    def test_report_uses_hash_and_not_game_contents(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            rom=p/"game.gba"
            rom.write_bytes(b"PRIVATE_ROM_CONTENT")
            log=p/"logs"/"build.log"
            log.parent.mkdir()
            log.write_text("ERROR token=private-token\n"+"Path: "+str(p)+"\n")
            result=d.collect({"project":str(p),"binary":str(rom),"version":"test",
                "logs":[str(log)],"events":[],"options":{},"activity":"private-token"},("private-token",))
            self.assertIn(hashlib.sha256(rom.read_bytes()).hexdigest(),result)
            self.assertIn("[project]",result)
            self.assertNotIn("PRIVATE_ROM_CONTENT",result)
            self.assertNotIn("private-token",result)
            self.assertNotIn(str(p),result)

    def test_redaction_and_path_variants(self):
        result=d.redact(r'C:\\Users\\Example\\Project\\game.log token=abc Authorization: Bearer def github_pat_xyz',
            paths=[(r'C:\Users\Example\Project',"[project]")])
        self.assertIn("[project]",result)
        for value in ("Example","abc","def","github_pat_xyz"):
            self.assertNotIn(value,result)

    def test_outside_logs_excluded(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            p=root/"project";p.mkdir()
            outside=root/"outside.log";outside.write_text("DO NOT INCLUDE THIS")
            result=d.collect({"project":str(p),"binary":"","options":{},"logs":[str(outside)]})
            self.assertNotIn("DO NOT INCLUDE THIS",result)
