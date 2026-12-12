import json
import unittest
from unittest.mock import Mock, patch
import release_manager as rm
from release_panel import ReleasePanel

class UpdateTests(unittest.TestCase):
    def test_empty_release_list(self):
        missing = RuntimeError("gh.EXE failed with exit code 1:\nrelease not found\n")
        with patch.object(rm, "gh", side_effect=[missing,"[]"]):
            self.assertIsNone(rm.latest())
        with patch.object(rm, "gh", side_effect=[missing,RuntimeError("access denied")]):
            with self.assertRaisesRegex(RuntimeError,"access denied"):
                rm.latest()

    def test_fallback_release(self):
        release={"isDraft":False,"isPrerelease":False,"tagName":"v1.0.0",
                 "assets":[{"name":rm.ASSET},{"name":rm.MANIFEST}]}
        with patch.object(rm,"gh",side_effect=[RuntimeError("release not found"),
                '[{"tagName":"v1.0.0"}]',json.dumps(release)]):
            self.assertEqual(rm.latest(),release)

    def test_install_state(self):
        panel=ReleasePanel.__new__(ReleasePanel)
        panel.install_button=Mock()
        panel.app=Mock()
        panel.available=Mock()
        panel.with_tools=lambda tools,action:action()
        panel.app.task=lambda label,work,done:done(work())
        with patch.object(rm,"latest",return_value={"tagName":"v1.0.0"}) as latest:
            with patch.object(rm,"installed_exe",return_value="test.exe"):
                panel.check_update()
                panel.install_button.configure.assert_called_with(state="normal")
            with patch.object(rm,"installed_exe",side_effect=RuntimeError()):
                panel.check_update()
                panel.install_button.configure.assert_called_with(state="disabled")
            latest.return_value=None
            panel.check_update()
            self.assertIsNone(panel.info)
            panel.install_button.configure.assert_called_with(state="disabled")
