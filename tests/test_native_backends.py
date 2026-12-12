import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import native_backends as n

class NativeBackendsTests(unittest.TestCase):
    def test_auto_detection_is_not_gba_only(self):
        self.assertEqual(n.detect("game.gba"), n.PROFILES[1])
        self.assertEqual(n.detect("game.Z64"), n.PROFILES[2])
        self.assertEqual(n.detect("game.cue"), n.PROFILES[3])
        self.assertEqual(n.detect("default.xex"), n.PROFILES[4])
        self.assertEqual(n.detect("game.elf"), "Custom")
    def test_configs(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)
            cfg=p/"game config.toml"; cfg.touch()
            hdr=p/"ppc_context.h"; hdr.touch()
            self.assertEqual(n.codegen_command(n.PROFILES[2],"N64Recomp","game",cfg),["N64Recomp",str(cfg.resolve())])
            self.assertEqual(n.codegen_command(n.PROFILES[3],"psxrecomp-game","game",cfg),["psxrecomp-game","--config",str(cfg.resolve())])
            self.assertEqual(n.codegen_command(n.PROFILES[4],"XenonRecomp","game",cfg,hdr),["XenonRecomp",str(cfg.resolve()),str(hdr.resolve())])
    def test_gba_requires_no_config(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory); tool=p/"recomp.exe"; tool.touch()
            (p/"gamedb.sqlite").touch()
            args=n.codegen_command(n.PROFILES[1],tool,"game.gba")
            self.assertEqual(args,[str(tool),"build","game.gba","--ram","--gamedb",str(p/"gamedb.sqlite")])
    def test_only_download_required_backend(self):
        with patch.object(n.dependencies,"location",return_value=None), patch.object(n.dependencies,"tool",return_value=None):
            self.assertEqual(n.missing(n.PROFILES[1],""),("gba_recomp",))
            self.assertEqual(n.missing(n.PROFILES[3],""),("psx_recomp",))
            with self.assertRaises(ValueError):
                n.missing(n.PROFILES[2],"")
