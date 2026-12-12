import tempfile
import unittest
from pathlib import Path
from analysis_run import analysis_options, analysis_result, CANCELLED, PROCESS_TIMEOUT

class AnalysisRunTests(unittest.TestCase):
    def test_limits(self):
        self.assertEqual(analysis_options("4","15"),(4,15))
        for h,m in ((0,15),(65,15),(2,0),(2,181),("x",15)):
            with self.assertRaises(ValueError):
                analysis_options(h,m)

    def test_partial_despite_successful_export(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t); log=p/"run.log"
            log.write_text("ERROR REPORT: Analysis timed out at 900 seconds\n")
            (p/"summary.txt").write_text("Exported: 1018\nFailed: 28\nCancelled: false\n")
            self.assertEqual(analysis_result(p,log,0),("Partial analysis",1018,28))

    def test_cancel_and_process_timeout(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t); log=p/"run.log"
            (p/"sample.c").touch()
            self.assertEqual(analysis_result(p,log,CANCELLED),("Cancelled",1,0))
            self.assertEqual(analysis_result(p,log,PROCESS_TIMEOUT),("Process timed out",1,0))
            self.assertEqual(analysis_result(p,log,1),("Analysis failed",1,0))

    def test_completed_with_failed_exports(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t); log=p/"run.log"
            (p/"summary.txt").write_text("Exported: 5\nFailed: 1\nCancelled: false\nAnalysis timed out: false\n")
            self.assertEqual(analysis_result(p,log,0),("Complete with failed exports",5,1))
