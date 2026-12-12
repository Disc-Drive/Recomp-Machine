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
        self.assertEqual(args[args.index("-B")+1],str(root/"h3"))

    def test_build_uses_same_directory(self):
        root=Path("runtime")
        args=ps2_host.build_command(root)
        self.assertEqual(args[2],str(root/"h3"))
        self.assertIn("ps2_analyzer",args)
        self.assertIn("ps2_recomp",args)

    def test_dependency_source_disables_submodules(self):
        source='FetchContent_Declare(\n    toml11\n    GIT_REPOSITORY https://example.invalid/toml11.git\n    GIT_TAG v4.4.0\n)'
        result=ps2_host.dependency_source(source)
        self.assertIn('GIT_SUBMODULES ""',result)
        self.assertIn("GIT_SUBMODULES_RECURSE FALSE",result)
        self.assertIn("GIT_TAG v4.4.0",result)
        with self.assertRaises(RuntimeError):
            ps2_host.dependency_source("unexpected layout")

    def test_git_configuration_is_scoped_and_preserved(self):
        original={"GIT_CONFIG_COUNT":"1","GIT_CONFIG_KEY_0":"user.name","GIT_CONFIG_VALUE_0":"Example"}
        result=ps2_host.dependency_environment(original)
        self.assertEqual(original["GIT_CONFIG_COUNT"],"1")
        self.assertEqual(result["GIT_CONFIG_COUNT"],"2")
        self.assertEqual(result["GIT_CONFIG_VALUE_0"],"Example")
        self.assertEqual(result["GIT_CONFIG_KEY_1"],"core.longpaths")
        self.assertEqual(result["GIT_CONFIG_VALUE_1"],"true")
