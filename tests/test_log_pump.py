import tempfile
import threading
import time
import unittest
from pathlib import Path
from live_log import LogPump

class LogPumpTests(unittest.TestCase):
    def wait_for(self, predicate):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.02)
        self.fail("Condition did not occur")

    def test_blocked_reader_does_not_block_consumer(self):
        entered = threading.Event()
        release = threading.Event()

        class BlockedReader:
            def __init__(self, path):
                self.drained = False
            def read(self):
                entered.set()
                release.wait(3)
                return ""

        pump = LogPump("unused", BlockedReader)
        try:
            self.assertTrue(entered.wait(2))
            start = time.monotonic()
            self.assertEqual(pump.take(), [])
            self.assertLess(time.monotonic() - start, 0.25)
        finally:
            pump.close()
            release.set()
            pump.thread.join(2)

    def test_transient_read_error_recovers(self):
        class FlakyReader:
            def __init__(self, path):
                self.calls = 0
                self.drained = False
                self.stage = "Exporting functions"
                self.progress = (25, 1)
            def read(self):
                self.calls += 1
                if self.calls == 1:
                    raise PermissionError("temporarily locked")
                self.drained = True
                return "Export progress: 25 exported, 1 failed"

        pump = LogPump("unused", FlakyReader)
        try:
            self.wait_for(lambda: not pump.thread.is_alive())
            items = pump.take()
            self.assertIn("temporarily locked", items[0][3])
            self.assertEqual(items[1][1:3], ("Exporting functions", (25, 1)))
        finally:
            pump.close()

    def test_finish_drains_file(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "log"
            p.write_text("Export progress: 25 exported, 0 failed\n")
            pump = LogPump(p)
            try:
                pump.finish()
                self.wait_for(lambda: not pump.thread.is_alive())
                self.assertEqual(pump.take()[0][2], (25, 0))
            finally:
                pump.close()
