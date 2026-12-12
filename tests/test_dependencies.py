import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import dependencies as d

class DependencyTests(unittest.TestCase):
    def test_allowlist(self):
        self.assertEqual(d.check_url("https://github.com/a/b"),"https://github.com/a/b")
        for url in ("http://github.com/a","https://evil.example/a","https://github.com@evil.example/a"):
            with self.assertRaises(ValueError): d.check_url(url)

    def test_asset_digest_required(self):
        item = {"name":"test.zip","browser_download_url":"https://github.com/a/b","size":10}
        data = {"assets":[item],"tag_name":"v1"}
        with patch.object(d,"metadata",return_value=data):
            with self.assertRaises(RuntimeError): d.asset_for("a/b",r"test\.zip")
            item["digest"]="sha256:"+"a"*64
            self.assertEqual(d.asset_for("a/b",r"test\.zip")["sha256"],"a"*64)

    def test_zip_traversal(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            dest=root/"out";dest.mkdir()
            archive=root/"bad.zip"
            for name in ("../escape.exe","C:/evil.exe","a/../escape.exe","CON.txt"):
                with zipfile.ZipFile(archive,"w") as z:z.writestr(name,"bad")
                with self.assertRaises(ValueError):d.safe_extract(archive,dest)
            self.assertFalse((root/"escape.exe").exists())

    def test_jdk_version(self):
        import os
        with tempfile.TemporaryDirectory() as t:
            home=Path(t)
            (home/"bin").mkdir()
            for name in ("java","javac"):
                (home/"bin"/(name+".exe" if os.name=="nt" else name)).touch()
            (home/"release").write_text('JAVA_VERSION="25.0.5.1"\n')
            self.assertEqual(d.java_major(home),25)
            with patch.object(d,"BASE",home/"cache"), patch.dict(os.environ,{"JAVA_HOME":str(home)}):
                self.assertEqual(d.find_java(25),home.resolve())
            (home/"release").write_text('JAVA_VERSION="21.0.1"\n')
            self.assertEqual(d.java_major(home),21)

    def test_extract_and_cache(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve(); dest=root/"ghidra-test";dest.mkdir()
            archive=root/"good.zip"
            with zipfile.ZipFile(archive,"w") as z:z.writestr("support/analyzeHeadless.bat","echo test")
            d.safe_extract(archive,dest)
            with patch.object(d,"BASE",root):
                (root/"ghidra.json").write_text(json.dumps({"folder":dest.name,"version":"Ghidra_12.2_build"}))
                self.assertEqual(d.ghidra_root(),str(dest))
                self.assertEqual(d.location("ghidra"),dest/"support/analyzeHeadless.bat")

if __name__=="__main__":unittest.main()
