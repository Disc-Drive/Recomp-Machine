import json
from pathlib import Path
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import unittest
import core

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_json({"data":[{"id":"test-model"}]})
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert data["model"] == "test-model"
        assert data["max_tokens"] == 32
        self.send_json({"choices":[{"message":{"content":"LOCAL_OK"},"finish_reason":"stop"}]})
    def send_json(self, value):
        body=json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self,*args): pass

class CoreTests(unittest.TestCase):
    def test_local_api(self):
        server=HTTPServer(("127.0.0.1",0), Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            llm=core.LocalLLM("http://127.0.0.1:%d/v1"%server.server_port)
            self.assertEqual(llm.models(),["test-model"])
            self.assertEqual(llm.chat("test-model","test",32),("LOCAL_OK","stop"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_no_cloud(self):
        for url in ("https://example.com/v1","http://127.0.0.1@example.com/v1","file:///tmp"):
            with self.assertRaises(ValueError): core.LocalLLM(url)

    def test_project_and_source(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            binary=root/"test.gba"; binary.write_bytes(b"sample")
            p=core.new_project(str(root/"project"),str(binary))
            self.assertEqual(core.open_project(p),(p,str(binary)))
            self.assertEqual(core.save_source(p,"test.c","int x;").read_text(),"int x;")
            with self.assertRaises(FileExistsError): core.save_source(p,"test.c","overwrite")
            with self.assertRaises(ValueError): core.save_source(p,"../test.c","no")
            with self.assertRaises(ValueError): core.new_project(str(p),str(binary))

    def test_code_fence(self):
        self.assertEqual(core.code_only("\x60\x60\x60c\nint x;\n\x60\x60\x60"),"int x;\n")

    def test_ghidra_java_min_and_error(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            (root/"Ghidra").mkdir()
            props=root/"Ghidra"/"application.properties"
            props.write_text("application.version=12.2\napplication.java.min=25\n")
            launcher=root/"support"/"analyzeHeadless.bat"
            self.assertEqual(core.ghidra_java_min(launcher),25)
            props.write_text("application.version=12.1.4\napplication.java.min=21\n")
            self.assertEqual(core.ghidra_java_min(launcher),21)
            log=root/"ghidra.log"
            log.write_text("ERROR: The java command could not be found in your PATH or with JAVA_HOME.\n")
            self.assertEqual(core.ghidra_error(log,1),"Ghidra could not find a compatible JDK.")

    def test_ghidra_paths_without_shell(self):
        import os
        from unittest.mock import patch
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as t:
            root = Path(t) / "Ghidra (test)"
            support = root / "support"
            utility = root / "Ghidra" / "Framework" / "Utility" / "lib"
            support.mkdir(parents=True)
            utility.mkdir(parents=True)
            (support/"LaunchSupport.jar").touch()
            (utility/"Utility.jar").touch()
            home = Path(t)/"Java (test)"
            (home/"bin").mkdir(parents=True)
            java=home/"bin"/("java.exe" if os.name=="nt" else "java")
            java.touch()
            scripts=str(Path(t)/"Recomp-Machine-main (1)"/"ghidra_scripts")
            args=[str(support/"analyzeHeadless.bat"),str(Path(t)/"Project (1)"),"game",
                  "-import",str(Path(t)/"ROM & backup.gba"),"-scriptPath",scripts]
            with patch.object(core.managed_process,"run",side_effect=[
                SimpleNamespace(returncode=0,stdout="TEST_VAR=abc\n",stderr=""),
                SimpleNamespace(returncode=0,stdout="-Djava.system.class.loader=ghidra.GhidraClassLoader\n",stderr="")
            ]) as mock:
                env={"JAVA_HOME":str(home)}
                command=core.ghidra_java_command(args,env)
            self.assertEqual(command[0],str(java))
            self.assertEqual(command[-len(args[1:]):],args[1:])
            self.assertEqual(env["TEST_VAR"],"abc")
            self.assertIn("ghidra.app.util.headless.AnalyzeHeadless",command)
            self.assertTrue(all(call.kwargs["shell"] is False for call in mock.call_args_list))

    def test_run_command(self):
        import sys
        with tempfile.TemporaryDirectory() as d:
            log=Path(d)/"test.log"
            self.assertEqual(core.run_command([sys.executable,"-c","print('hello')"],d,log),0)
            self.assertIn("hello",core.tail(log))

if __name__ == "__main__": unittest.main()
