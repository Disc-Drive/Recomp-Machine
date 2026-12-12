import subprocess
import sys
import unittest
import managed_process as p

class ManagedProcessTests(unittest.TestCase):
    def test_capture_and_exit_status(self):
        result = p.run([sys.executable,"-c","print('ready')"],capture_output=True,text=True,timeout=5,check=True)
        self.assertEqual(result.stdout.strip(),"ready")
        self.assertFalse(p._active)
    def test_cancel_process(self):
        proc = p.spawn([sys.executable,"-c","import time; time.sleep(60)"])
        try:
            p.stop(proc)
            self.assertIsNotNone(proc.poll())
        finally:
            p.release(proc)
    def test_timeout_cleanup(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            p.run([sys.executable,"-c","import time; time.sleep(60)"],timeout=.1)
        self.assertFalse(p._active)
