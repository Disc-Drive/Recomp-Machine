import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class StartupTests(unittest.TestCase):
    def test_startup_log_and_console(self):
        with tempfile.TemporaryDirectory() as t:
            env={**os.environ,"LOCALAPPDATA":t,"RECOMP_STARTUP_CONSOLE":"1"}
            result=subprocess.run([sys.executable,"-c",
                "import startup; startup.begin(); startup.stage('Creating workspace'); startup.ready()"],
                cwd=ROOT,env=env,capture_output=True,text=True,timeout=10,check=True)
            self.assertIn("Application ready",result.stdout)
            log=(Path(t)/"RecompMachine"/"startup.log").read_text()
            self.assertIn("Creating workspace",log)
            self.assertIn("Application ready",log)
    def test_launcher_does_not_compile_on_open(self):
        cmd=(ROOT/"Start Recomp Machine.cmd").read_text()
        self.assertIn("echo Starting Recomp Machine",cmd)
        self.assertNotIn("check_source.py",cmd)
        self.assertIn("py -3 -u",cmd)

    def test_no_synchronous_tool_scan_in_init(self):
        import ast
        tree=ast.parse((ROOT/"app.py").read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="App")
        init=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=="__init__")
        calls={n.func.attr for n in ast.walk(init) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)}
        self.assertFalse(calls.intersection({"status","refresh_dependencies","startup_dependencies"}))
