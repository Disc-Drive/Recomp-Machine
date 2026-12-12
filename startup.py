"""Startup diagnostics, independent of Tk and external tools."""
import faulthandler
import os
from pathlib import Path
import sys
import traceback
from datetime import datetime

_stream = None
_console = False

def begin():
    global _stream, _console
    _console = os.environ.get("RECOMP_STARTUP_CONSOLE") == "1"
    try:
        root = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "RecompMachine"
        root.mkdir(parents=True, exist_ok=True)
        _stream = (root / "startup.log").open("w", encoding="utf-8", buffering=1)
        faulthandler.enable(file=_stream)
        faulthandler.dump_traceback_later(20, repeat=True, file=_stream)
    except (OSError, RuntimeError, ValueError):
        pass
    stage("Loading application")

def stage(message):
    if _stream:
        _stream.write(datetime.now().isoformat(timespec="seconds") + " " + message + "\n")
        _stream.flush()
    if _console and sys.stdout is not None:
        print(message, flush=True)

def failure(exc_type, exc, tb):
    if _stream:
        traceback.print_exception(exc_type, exc, tb, file=_stream)
        _stream.flush()
    if sys.stderr is not None:
        traceback.print_exception(exc_type, exc, tb, file=sys.stderr)

def ready():
    faulthandler.cancel_dump_traceback_later()
    stage("Application ready")
