"""Regression tests for dependency prompt timing. No GUI display required."""
import unittest
from unittest.mock import Mock, patch
import app
import core
import dependencies as d

class DependencyFlowTests(unittest.TestCase):
    def test_no_prompt_when_ready(self):
        fake = Mock(busy=False)
        action = Mock()
        with patch.object(app.messagebox, "askyesno") as prompt:
            app.App.with_dependencies(fake, (), action)
            prompt.assert_not_called()
            action.assert_called_once_with()
            fake.download_dependencies.assert_not_called()

    def test_decline_does_not_install_or_continue(self):
        fake = Mock(busy=False)
        action = Mock()
        with patch.object(app.messagebox, "askyesno", return_value=False):
            app.App.with_dependencies(fake, ("ghidra",), action)
        fake.download_dependencies.assert_not_called()
        action.assert_not_called()

    def test_only_requested_tools(self):
        fake = Mock(busy=False)
        action = Mock()
        with patch.object(app.messagebox, "askyesno", return_value=True):
            app.App.with_dependencies(fake, ("java","ghidra","java"), action)
        fake.download_dependencies.assert_called_once_with(("java","ghidra"),action)
        action.assert_not_called()

    def test_ghidra_and_java_already_present(self):
        with patch.object(core,"find_ghidra",return_value="analyzeHeadless.bat"), \
             patch.object(core,"ghidra_java_min",return_value=25), \
             patch.object(d,"find_java",return_value="installed"):
            self.assertEqual(core.missing_ghidra_tools(""),())

    def test_missing_ghidra_only(self):
        with patch.object(core,"find_ghidra",side_effect=ValueError), \
             patch.object(d,"find_java",return_value="installed"):
            self.assertEqual(core.missing_ghidra_tools(""),("ghidra",))

    def test_build_dependencies(self):
        args=["cmake","-G","Ninja","-DCMAKE_C_COMPILER=clang"]
        with patch.object(d,"tool",side_effect=lambda c: "installed" if c=="cmake" else None):
            self.assertEqual(d.missing_commands(d.build_commands(args)),("ninja","llvm"))

    def test_no_startup_install(self):
        import ast
        from pathlib import Path
        tree=ast.parse(Path(app.__file__).read_text(encoding="utf-8"))
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="App")
        init=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=="__init__")
        names={n.attr for n in ast.walk(init) if isinstance(n,ast.Attribute)}
        self.assertFalse(names.intersection({"first_run_dependencies","install_dependencies",
                                             "download_dependencies","with_dependencies","askyesno"}))
