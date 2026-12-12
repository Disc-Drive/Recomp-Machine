"""Build a Windows one-file executable using free, local tooling."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
ASSET = "RecompMachine.exe"
MANIFEST = "release-manifest.json"

def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def version_at(root):
    tree = ast.parse((Path(root) / "core.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError("VERSION not found in core.py")

def git_commit():
    if not (ROOT / ".git").exists():
        return None
    def git(*args):
        return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()
    if git("status", "--porcelain"):
        raise RuntimeError("Source checkout is dirty. Commit or remove changes before building a release.")
    return git("rev-parse", "HEAD")

def main():
    if os.name != "nt" or sys.version_info < (3, 11):
        raise SystemExit("Build on Windows with Python 3.11 or later.")
    subprocess.run([sys.executable, str(ROOT / "check_source.py")], check=True, cwd=ROOT)
    import dependencies
    if "--skip-tool-setup" not in sys.argv:
        dependencies.install_all()
        print(dependencies.verify_tools(), flush=True)
    os.environ.update(dependencies.environment())
    commit = git_commit()
    version = version_at(ROOT)
    DIST.mkdir(exist_ok=True)
    (ROOT / "build").mkdir(exist_ok=True)
    (DIST / MANIFEST).unlink(missing_ok=True)
    env_dir = ROOT / ".venv"
    python = env_dir / "Scripts" / "python.exe"
    if not python.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(env_dir)], check=True)
    subprocess.run([str(python), "-m", "pip", "install", "-r", str(ROOT / "requirements-build.txt")], check=True, cwd=ROOT)
    subprocess.run([str(python), "-m", "unittest", "discover", "-s", "tests", "-v"], check=True, cwd=ROOT)
    subprocess.run([str(python), "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
        "--additional-hooks-dir", str(ROOT / "packaging_hooks"),
        "--name", "RecompMachine", "--noupx", "--add-data", str(ROOT / "ghidra_scripts") + ":ghidra_scripts",
        "--distpath", str(DIST), "--workpath", str(ROOT / "build" / "pyinstaller"),
        "--specpath", str(ROOT / "build"), str(ROOT / "app.py")], check=True, cwd=ROOT)
    exe = DIST / ASSET
    subprocess.run([str(exe), "--self-test"], check=True, timeout=120, cwd=DIST)
    if commit != git_commit():
        raise RuntimeError("Source changed during build; rebuild before publishing.")
    manifest = {"schema": 1, "version": version, "commit": commit, "asset": ASSET, "sha256": digest(exe)}
    (DIST / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("Built and smoke-tested:", exe)

if __name__ == "__main__":
    main()
