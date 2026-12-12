import unittest
from pathlib import Path
import ps2_host

class PS2HostTests(unittest.TestCase):
    def test_no_nested_fetchcontent_build(self):
        root=Path("runtime")
        args=ps2_host.configure_command(root)
        self.assertIn("-DCMAKE_POLICY_DEFAULT_CMP0168=NEW",args)
        self.assertIn("-DCMAKE_POLICY_VERSION_MINIMUM=3.5",args)
        self.assertIn("-DCMAKE_SUPPRESS_REGENERATION=ON",args)
        self.assertIn("-DPS2X_BUILD_RUNTIME=OFF",args)
        self.assertEqual(args[args.index("-B")+1],str(root/"h2"))

    def test_build_uses_same_directory(self):
        root=Path("runtime")
        args=ps2_host.build_command(root)
        self.assertEqual(args[2],str(root/"h2"))
        self.assertIn("ps2_analyzer",args)
        self.assertIn("ps2_recomp",args)
