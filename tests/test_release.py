import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import release_manager as rm
import build_windows

class ReleaseTests(unittest.TestCase):
    def test_versions(self):
        self.assertTrue(rm.newer("v0.10.0", "0.2.0"))
        self.assertFalse(rm.newer("v0.2.0", "0.2.0"))
        self.assertFalse(rm.newer("v0.1.0", "0.2.0"))
        for value in ("0.2", "v0.2.0", "00.1.2", "0.1.0-beta", "1.2.3/"):
            with self.assertRaises(ValueError):
                rm.parse_version(value)

    def test_manifest_and_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            exe = p / rm.ASSET
            exe.write_bytes(b"MZtest")
            manifest = {"schema": 1, "version": "0.2.0", "commit": "a"*40,
                        "asset": rm.ASSET, "sha256": rm.digest(exe)}
            (p / rm.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(rm.verify_bundle(p, "v0.2.0"), manifest)
            with self.assertRaises(ValueError):
                rm.verify_bundle(p, "v0.3.0")
            exe.write_bytes(b"MZmodified")
            with self.assertRaises(ValueError):
                rm.verify_bundle(p)

    def test_admin_gate(self):
        with patch.object(rm, "permission", return_value="READ"):
            with self.assertRaises(PermissionError):
                rm.require_admin()
        with patch.object(rm, "permission", return_value="ADMIN"):
            self.assertEqual(rm.require_admin(), "ADMIN")

    def test_source_version(self):
        self.assertEqual(build_windows.version_at(build_windows.ROOT), rm.core.VERSION)

    def test_stable_release_only(self):
        release = {"isDraft": False, "isPrerelease": True, "tagName": "v0.3.0",
                   "assets": [{"name": rm.ASSET}, {"name": rm.MANIFEST}]}
        with patch.object(rm, "gh", return_value=json.dumps(release)):
            with self.assertRaises(RuntimeError):
                rm.latest()
        release["isPrerelease"] = False
        with patch.object(rm, "gh", return_value=json.dumps(release)):
            self.assertEqual(rm.latest()["tagName"], "v0.3.0")

if __name__ == "__main__":
    unittest.main()
