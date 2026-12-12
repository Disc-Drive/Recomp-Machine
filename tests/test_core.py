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
            root=Path(d)
            binary=root/"test.gba"; binary.write_bytes(b"sample")
            p=core.new_project(str(root/"project"),str(binary))
            self.assertEqual(core.open_project(p),(p,str(binary)))
            self.assertEqual(core.save_source(p,"test.c","int x;").read_text(),"int x;")
            with self.assertRaises(FileExistsError): core.save_source(p,"test.c","overwrite")
            with self.assertRaises(ValueError): core.save_source(p,"../test.c","no")
            with self.assertRaises(ValueError): core.new_project(str(p),str(binary))

    def test_code_fence(self):
        self.assertEqual(core.code_only("\x60\x60\x60c\nint x;\n\x60\x60\x60"),"int x;\n")

    def test_run_command(self):
        import sys
        with tempfile.TemporaryDirectory() as d:
            log=Path(d)/"test.log"
            self.assertEqual(core.run_command([sys.executable,"-c","print('hello')"],d,log),0)
            self.assertIn("hello",core.tail(log))

if __name__ == "__main__": unittest.main()
