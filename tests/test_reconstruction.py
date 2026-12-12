import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock
from reconstruction import reconstruct

class ReconstructionTests(unittest.TestCase):
    def test_resume_success_and_retry_failed(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)
            export=p/"analysis"/"one"/"functions"; export.mkdir(parents=True)
            for name in ("a.c","b.c"):
                (export/name).write_text("int foo(void){return 1;}")
            model=Mock()
            model.chat.return_value=("int foo(void){return 1;}","stop")
            cancel=threading.Event()
            def compiler(src,obj,log,event):
                if src.name=="a.c":
                    obj.touch()
                    return 0
                return 1
            result=reconstruct(p,export,model,"local",256,cancel,lambda msg:None,compiler)
            self.assertEqual((result["compiled"],result["review"]),(1,1))
            self.assertEqual(model.chat.call_count,2)
            result=reconstruct(p,export,model,"local",256,cancel,lambda msg:None,compiler)
            self.assertEqual(model.chat.call_count,3)
            self.assertEqual(result["compiled"],1)
    def test_cancel_before_inference(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)
            export=p/"analysis"/"one"/"functions"; export.mkdir(parents=True)
            (export/"a.c").write_text("int x;")
            cancel=threading.Event(); cancel.set()
            model=Mock()
            result=reconstruct(p,export,model,"local",256,cancel,lambda msg:None,Mock())
            self.assertTrue(result["cancelled"])
            model.chat.assert_not_called()
