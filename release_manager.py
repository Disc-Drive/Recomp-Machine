"""Local release management, authenticated private-repo downloads and Windows replacement."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import managed_process
import sys
import tempfile
import uuid

import core
import dependencies

REPO = "Disc-Drive/Recomp-Machine"
BRANCH = "main"
ASSET = "RecompMachine.exe"
MANIFEST = "release-manifest.json"
CHECKOUT = core.APP_DIR / "release-source"
ADMIN = {"ADMIN", "MAINTAIN"}

def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def parse_version(value):
    if not isinstance(value, str) or not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", value):
        raise ValueError("Expected a version such as 0.2.0.")
    return tuple(map(int, value.split(".")))

def external_env():
    env = dependencies.environment()
    env["GH_HOST"] = "github.com"
    env["GH_PROMPT_DISABLED"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env

def reset_dll_search():
    if os.name == "nt" and getattr(sys, "frozen", False):
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)

def tool(name):
    p = dependencies.tool(name)
    if not p:
        # Winget or Python installers may have updated PATH after app launch.
        raise RuntimeError("Install " + name + " and restart Recomp Machine.")
    return p

def command(args, cwd=None, timeout=180):
    args = [tool(args[0]), *map(str, args[1:])]
    reset_dll_search()
    r = managed_process.run(args, cwd=str(cwd) if cwd else None, env=external_env(),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
        errors="replace", timeout=timeout, check=False,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    if r.returncode:
        raise RuntimeError("%s failed with exit code %d:\n%s" % (Path(args[0]).name, r.returncode, r.stdout[-12000:]))
    return r.stdout.strip()

def gh(*args):
    return command(["gh", *args])

def permission():
    return json.loads(gh("repo", "view", REPO, "--json", "viewerPermission"))["viewerPermission"]

def require_admin():
    p = permission()
    if p not in ADMIN:
        raise PermissionError("Admin or maintainer access required. Current access: " + str(p))
    return p

def start_login():
    if os.name != "nt":
        raise RuntimeError("Interactive sign-in is intended for Windows.")
    reset_dll_search()
    env = external_env()
    env.pop("GH_PROMPT_DISABLED", None)
    managed_process.spawn([tool("gh"), "auth", "login", "--hostname", "github.com", "--web", "--git-protocol", "https"],
        creationflags=subprocess.CREATE_NEW_CONSOLE, env=env)

def git(*args):
    return command(["git", "-C", str(CHECKOUT), *args])

def validate_checkout():
    if not (CHECKOUT / ".git").exists():
        raise RuntimeError("Use Pull latest source first.")
    remote = git("remote", "get-url", "origin").rstrip("/")
    if remote.lower() not in ("https://github.com/disc-drive/recomp-machine.git", "https://github.com/disc-drive/recomp-machine"):
        raise RuntimeError("Unexpected source remote: " + remote)
    if git("branch", "--show-current") != BRANCH or git("status", "--porcelain"):
        raise RuntimeError("Switch to main and save or commit local changes first.")
    return git("rev-parse", "HEAD")

def remote_main():
    return gh("api", "repos/" + REPO + "/git/ref/heads/" + BRANCH, "--jq", ".object.sha")

def sync_source():
    require_admin()
    tool("git")
    core.APP_DIR.mkdir(parents=True, exist_ok=True)
    gh("auth", "setup-git", "--hostname", "github.com")
    if not CHECKOUT.exists():
        gh("repo", "clone", "https://github.com/" + REPO, str(CHECKOUT), "--", "--branch", BRANCH, "--single-branch")
    else:
        validate_checkout()
        git("pull", "--ff-only", "origin", BRANCH)
    return validate_checkout()

def build_source():
    require_admin()
    commit = validate_checkout()
    if commit != remote_main():
        raise RuntimeError("Source is not current. Pull latest source first.")
    log = core.APP_DIR / "release-logs" / ("build-" + uuid.uuid4().hex[:10] + ".log")
    reset_dll_search()
    launcher = dependencies.tool("py")
    python_args = [launcher, "-3"] if launcher else [tool("python")]
    rc = core.run_command([*python_args, str(CHECKOUT / "build_windows.py")], CHECKOUT, log, timeout=7200)
    if rc:
        raise RuntimeError("Local build failed. Log: " + str(log) + "\n" + core.tail(log))
    data = verify_bundle(CHECKOUT / "dist")
    if data["commit"] != commit or validate_checkout() != commit:
        raise RuntimeError("Source changed during build. Pull and rebuild.")
    return data, log

def verify_bundle(directory, tag=None):
    p = Path(directory)
    data = json.loads((p / MANIFEST).read_text(encoding="utf-8"))
    parse_version(data["version"])
    if data.get("schema") != 1 or data.get("asset") != ASSET:
        raise ValueError("Unsupported release manifest.")
    if tag is not None and tag != "v" + data["version"]:
        raise ValueError("Release tag and manifest version differ.")
    if data.get("commit") is not None and not re.fullmatch(r"[0-9a-f]{40}", data["commit"]):
        raise ValueError("Invalid source commit.")
    if not isinstance(data.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", data["sha256"]):
        raise ValueError("Invalid checksum.")
    exe = p / ASSET
    with exe.open("rb") as f:
        if f.read(2) != b"MZ":
            raise ValueError("Asset is not a Windows executable.")
    if digest(exe) != data["sha256"]:
        raise ValueError("Executable checksum mismatch. Do not run it.")
    return data

def publish(notes):
    require_admin()
    commit = validate_checkout()
    if commit != remote_main():
        raise RuntimeError("Main changed since the build. Pull and rebuild.")
    dist = CHECKOUT / "dist"
    data = verify_bundle(dist)
    if data["commit"] != commit:
        raise RuntimeError("Build is stale or was not made from this checkout.")
    tag = "v" + data["version"]
    if git("ls-remote", "--tags", "origin", "refs/tags/" + tag):
        raise RuntimeError("Tag " + tag + " already exists. Increase the version before publishing.")
    # Never overwrite a release or asset. gh creates a draft while uploading assets.
    return gh("release", "create", tag, str(dist / ASSET), str(dist / MANIFEST),
              "--repo", REPO, "--target", commit, "--title", "Recomp Machine " + tag,
              "--notes", notes or "Recomp Machine " + tag)

def latest():
    try:
        data = json.loads(gh("release", "view", "--repo", REPO,
            "--json", "tagName,isDraft,isPrerelease,assets,url,body"))
    except RuntimeError as exc:
        if str(exc).strip().splitlines()[-1:] != ["release not found"]:
            raise
        # Confirm that GitHub allows listing releases before reporting an empty result.
        releases = json.loads(gh("release", "list", "--repo", REPO,
            "--exclude-drafts", "--exclude-pre-releases", "--limit", "1", "--json", "tagName"))
        if not releases:
            return None
        data = json.loads(gh("release", "view", releases[0]["tagName"], "--repo", REPO,
            "--json", "tagName,isDraft,isPrerelease,assets,url,body"))
    if data["isDraft"] or data["isPrerelease"]:
        raise RuntimeError("No stable published release selected.")
    tag = data["tagName"]
    if not tag.startswith("v"):
        raise ValueError("Release must have a vMAJOR.MINOR.PATCH tag.")
    parse_version(tag[1:])
    names = {a["name"] for a in data["assets"]}
    if not {ASSET, MANIFEST}.issubset(names):
        raise RuntimeError("Release is missing the executable or checksum manifest.")
    return data

def newer(tag, installed=core.VERSION):
    if not tag.startswith("v"):
        raise ValueError("Invalid tag.")
    return parse_version(tag[1:]) > parse_version(installed)

def download(tag):
    if not tag.startswith("v"):
        raise ValueError("Invalid tag.")
    parse_version(tag[1:])
    core.APP_DIR.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="download-", dir=core.APP_DIR))
    try:
        gh("release", "download", tag, "--repo", REPO, "--dir", str(stage),
           "--pattern", ASSET, "--pattern", MANIFEST)
        data = verify_bundle(stage, tag)
        if not data["commit"]:
            raise ValueError("Published release lacks source commit.")
        return stage, data
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise

def installed_exe():
    if os.name != "nt" or not getattr(sys, "frozen", False):
        raise RuntimeError("Self-update is available after running the packaged Windows EXE.")
    return Path(sys.executable).resolve()

def backup_path():
    exe = installed_exe()
    return exe.with_name(exe.stem + ".previous.exe")

# Static script; user paths are transferred as base64 JSON, not executable text.
SWAP_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$config = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($payload)) | ConvertFrom-Json
$target = [string]$config.target
$staged = [string]$config.staged
$backup = [string]$config.backup
$log = [string]$config.log
$swapped = $false
try {
    if ((Get-FileHash -LiteralPath $staged -Algorithm SHA256).Hash.ToLowerInvariant() -ne $config.sha256) {
        throw 'Staged executable checksum mismatch.'
    }
    # The PyInstaller bootloader can keep the EXE locked after its child exits.
    $deadline = [DateTime]::UtcNow.AddSeconds(60)
    while (-not $swapped) {
        try {
            [IO.File]::Replace($staged, $target, $backup, $false)
            $swapped = $true
        } catch [IO.IOException] {
            if ([DateTime]::UtcNow -gt $deadline) { throw }
            Start-Sleep -Milliseconds 500
        }
    }
    $env:PYINSTALLER_RESET_ENVIRONMENT = '1'
    Start-Process -FilePath $target -WorkingDirectory ([IO.Path]::GetDirectoryName($target))
    Add-Content -LiteralPath $log -Value ('Installed executable; previous copy: ' + $backup)
} catch {
    $err = $_.Exception.Message
    if ($swapped -and [IO.File]::Exists($backup)) {
        try {
            [IO.File]::Replace($backup, $target, $staged, $false)
            Start-Process -FilePath $target
        } catch { $err += '; restore failed: ' + $_.Exception.Message }
    }
    Add-Content -LiteralPath $log -Value $err
    [void][System.Windows.Forms.MessageBox]::Show($err + [Environment]::NewLine + 'Log: ' + $log, 'Recomp Machine update failed')
}
"""

def schedule_swap(source, expected):
    target = installed_exe()
    source = Path(source)
    if digest(source) != expected:
        raise ValueError("Source checksum changed.")
    # Stage on the same volume so File.Replace can perform an atomic swap.
    fd, name = tempfile.mkstemp(prefix=".recomp-update-", suffix=".exe", dir=target.parent)
    os.close(fd)
    staged = Path(name)
    try:
        shutil.copyfile(source, staged)
        if digest(staged) != expected:
            raise ValueError("Staging checksum mismatch.")
        core.APP_DIR.mkdir(parents=True, exist_ok=True)
        config = {"target": str(target), "staged": str(staged), "backup": str(backup_path()),
                  "log": str(core.APP_DIR / "update.log"), "sha256": expected}
        payload = base64.b64encode(json.dumps(config).encode()).decode("ascii")
        script = "$payload = '" + payload + "'\n" + SWAP_SCRIPT
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        reset_dll_search()
        # This is a bundled, fixed script; no release-provided script is executed.
        subprocess.Popen([tool("powershell.exe"), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            env=external_env(), creationflags=subprocess.CREATE_NO_WINDOW)
    except Exception:
        staged.unlink(missing_ok=True)
        raise

def install(stage, tag):
    data = verify_bundle(stage, tag)
    if not newer(tag):
        raise RuntimeError("Not a newer release.")
    schedule_swap(Path(stage) / ASSET, data["sha256"])
    shutil.rmtree(stage, ignore_errors=True)

def rollback():
    p = backup_path()
    if not p.is_file():
        raise RuntimeError("No previous executable is available.")
    schedule_swap(p, digest(p))
