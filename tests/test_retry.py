import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock
import core
import ps2_android
import ps2_review


class RetryTests(unittest.TestCase):
    def test_stream(self):
        events=[b'data: {"choices":[{"delta":{"reasoning_content":"draft"}}]}',
                b'data: {"choices":[{"delta":{"content":"answer"}}]}',
                b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}',
                b'data: [DONE]']
        result=core.LocalLLM.stream_result(events)
        self.assertEqual(result["choices"][0]["message"]["content"],"answer")
        with self.assertRaises(RuntimeError):
            core.LocalLLM.stream_result(events[:2])

    def test_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/"src"
            src.mkdir()
            dest=root/"installed"
            for name in ["register_functions.cpp","ps2_recompiled_functions.h","ps2_recompiled_stubs.h"]:
                (src/name).touch()
            fn="sub_big.cpp"
            trap='throw std::runtime_error("Unhandled opcode: 0x3F at 0x104040 raw=0xFEDECBA0");'
            event=threading.Event()
            def stage():
                sites=list(ps2_review.inspect(src,event))
                ps2_android.stage_generated(src,dest,{s["source"] for s in sites})
                ps2_review.review(root,dest,"abcd",None,event,Mock(),hybrid=True,sites=sites,raw_folder=src)
            (src/fn).write_text(trap)
            stage()
            path=dest/fn
            self.assertIn("recomp_overlay::repair",path.read_text())
            import os
            os.utime(path,(1000000000,1000000000))
            stamp=path.stat().st_mtime_ns
            stage()
            self.assertEqual(stamp,path.stat().st_mtime_ns)
            (src/fn).write_text(trap.replace("104040","104044"))
            stage()
            self.assertIn("104044",path.read_text())
            (src/fn).write_text("int x;")
            stage()
            self.assertEqual(path.read_text(),"int x;")
