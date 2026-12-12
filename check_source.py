"""Check every Python file before starting the application or building a release."""
from pathlib import Path
import py_compile
import sys
import tempfile

ROOT = Path(__file__).resolve().parent

def main():
    paths = sorted(ROOT.glob("*.py")) + sorted((ROOT / "packaging_hooks").glob("*.py")) + sorted((ROOT / "tests").rglob("*.py"))
    with tempfile.TemporaryDirectory() as directory:
        for index, path in enumerate(paths):
            py_compile.compile(str(path), cfile=str(Path(directory) / f"{index}.pyc"), doraise=True)
    print("Source check passed")

if __name__ == "__main__":
    try:
        main()
    except py_compile.PyCompileError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
