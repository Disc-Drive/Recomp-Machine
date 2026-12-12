"""Install verified portable upstream Windows tools in a per-user cache."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import managed_process
import tempfile
import time
import urllib.parse
import urllib.request
import uuid
import zipfile

BASE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "RecompMachine" / "tools"
# Ghidra 12.2 is paired with JDK 25. Other tools use current stable upstream releases.
SPECS = {
    "java": ("Eclipse Temurin JDK 25", "bin/java.exe"),
    "ghidra": ("Ghidra 12.2", "support/analyzeHeadless.bat"),
    "llvm": ("LLVM-MinGW", "bin/clang.exe"),
    "cmake": ("CMake", "bin/cmake.exe"),
    "ninja": ("Ninja", "ninja.exe"),
    "gh": ("GitHub CLI", "bin/gh.exe"),
    "git": ("MinGit", "cmd/git.exe"),
    "gba_recomp": ("gba-recomp", "recomp.exe"),
    "psx_recomp": ("PSXRecomp", "psxrecomp-game.exe"),
    "android_sdk": ("Android SDK command line tools", "cmdline-tools/latest/bin/sdkmanager.bat"),
    "android_java": ("Eclipse Temurin JDK 17", "bin/java.exe"),
    "gradle89": ("Gradle 8.9", "bin/gradle.bat"),
}
RUNTIME = ("java", "ghidra", "llvm", "cmake", "ninja", "gh", "git")
HOSTS = {"github.com", "api.github.com", "api.adoptium.net", "dl.google.com", "downloads.gradle.org", "services.gradle.org",
         "release-assets.githubusercontent.com", "objects.githubusercontent.com",
         "github-releases.githubusercontent.com"}
MAX_ARCHIVE = 3 * 1024**3
MAX_EXTRACT = 9 * 1024**3

def check_url(url):
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or u.hostname not in HOSTS or u.username or u.password or u.port not in (None,443):
        raise ValueError("Unexpected dependency download host: " + str(u.hostname))
    return url

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def request(url):
    return urllib.request.build_opener(SafeRedirect()).open(
        urllib.request.Request(check_url(url), headers={"User-Agent":"RecompMachine/0.3 dependency setup"}), timeout=60)

def metadata(url):
    with request(url) as response:
        body = response.read(8 * 1024**2 + 1)
    if len(body) > 8 * 1024**2:
        raise ValueError("Dependency metadata too large.")
    return json.loads(body)

def asset_for(repo, pattern, tag=None, allow_prerelease=False):
    endpoint = "https://api.github.com/repos/" + repo + "/releases/" + ("tags/" + tag if tag else "latest")
    release = metadata(endpoint)
    if release.get("draft") or (release.get("prerelease") and not allow_prerelease):
        raise ValueError("Expected a stable dependency release.")
    matches = [a for a in release["assets"] if re.fullmatch(pattern, a["name"], re.I)]
    if len(matches) != 1:
        raise RuntimeError("Expected one Windows x64 ZIP for " + repo)
    a = matches[0]
    expected = a.get("digest") or ""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected):
        raise RuntimeError("Upstream has not supplied a SHA-256 digest for " + a["name"] + "; refusing unverified download.")
    return {"url":check_url(a["browser_download_url"]), "sha256":expected[7:],
            "size":int(a["size"]), "version":release["tag_name"]}

def resolve(key):
    if key in ("java", "android_java"):
        major = "25" if key == "java" else "17"
        entries = metadata("https://api.adoptium.net/v3/assets/latest/"+major+"/hotspot?architecture=x64&image_type=jdk&os=windows&vendor=eclipse")
        entry = entries[0]
        pkg = entry["binary"]["package"]
        return {"url":check_url(pkg["link"]), "sha256":pkg["checksum"].lower(), "size":int(pkg["size"]), "version":entry["release_name"]}
    if key == "gradle89":
        return {"url":"https://downloads.gradle.org/distributions/gradle-8.9-bin.zip",
                "sha256":"d725d707bfabd4dfdc958c624003b3c80accc03f7037b5122c4b1d0ef15cecab",
                "size":None,"max_size":256*1024**2,"version":"8.9"}
    if key == "android_sdk":
        return {"url":"https://dl.google.com/android/repository/commandlinetools-win-15859902_latest.zip",
                "sha256":"90ae805d20434428bffcb699c290860f19bb5f66a67e6b330067e3de801fb04a",
                "size":None,"max_size":256*1024**2,"version":"15859902"}
    if key == "ghidra":
        return asset_for("NationalSecurityAgency/ghidra", r"ghidra_12\.2_PUBLIC_\d+\.zip", "Ghidra_12.2_build")
    if key == "llvm":
        return asset_for("mstorsjo/llvm-mingw", r"llvm-mingw-\d+-ucrt-x86_64\.zip")
    if key == "cmake":
        return asset_for("Kitware/CMake", r"cmake-[\d.]+-windows-x86_64\.zip")
    if key == "ninja":
        return asset_for("ninja-build/ninja", r"ninja-win\.zip")
    if key == "gh":
        return asset_for("cli/cli", r"gh_[\d.]+_windows_amd64\.zip")
    if key == "git":
        return asset_for("git-for-windows/git", r"MinGit-[\d.]+-64-bit\.zip")
    if key == "gba_recomp":
        return asset_for("JRickey/gba-recomp", r"gba-recomp-cli-0\.4-x86_64-pc-windows-msvc\.zip", "v0.4")
    if key == "psx_recomp":
        return asset_for("RetroPortingToolKit/psxrecomp", r"psxrecomp-cli-windows-x86_64\.zip", "v0.3.7-alpha", allow_prerelease=True)
    raise ValueError("Unknown dependency.")

def marker(key):
    return BASE / (key + ".json")

def location(key):
    try:
        data = json.loads(marker(key).read_text(encoding="utf-8"))
        root = (BASE / data["folder"]).resolve()
        if root.parent != BASE.resolve() or not root.name.startswith(key + "-"):
            return None
        if key == "ghidra" and data.get("version") != "Ghidra_12.2_build":
            return None
        if key in ("gba_recomp", "psx_recomp") and data.get("version") != {"gba_recomp":"v0.4","psx_recomp":"v0.3.7-alpha"}[key]:
            return None
        if key == "java" and java_major(root) < 25:
            return None
        if key == "gradle89" and data.get("version") != "8.9":
            return None
        if key == "android_java" and java_major(root) != 17:
            return None
        path = root / SPECS[key][1]
        return path if path.is_file() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None

def java_major(home):
    try:
        home = Path(home)
        java = home / "bin" / ("java.exe" if os.name == "nt" else "java")
        javac = home / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        if not java.is_file() or not javac.is_file():
            return 0
        # The release file is generated by JDK distributions.
        data = (home / "release").read_text(encoding="utf-8", errors="replace")
        m = re.search(r'(?m)^JAVA_VERSION="(\d+)',data)
        return int(m.group(1)) if m else 0
    except (OSError, ValueError, TypeError):
        return 0

def find_java(minimum=25):
    candidates = []
    managed = location("java")
    if managed:
        candidates.append(managed.parent.parent)
    for home in (os.environ.get("JAVA_HOME"),):
        if home:
            candidates.append(Path(home))
    exe = shutil.which("java")
    if exe:
        candidates.append(Path(exe).resolve().parent.parent)
    if os.name == "nt":
        # Fresh installs may not be visible in the current process environment.
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                home = winreg.QueryValueEx(key,"JAVA_HOME")[0]
                if home:
                    candidates.append(Path(os.path.expandvars(home)))
        except OSError:
            pass
        for var in ("ProgramW6432", "ProgramFiles", "LOCALAPPDATA"):
            base = os.environ.get(var)
            if not base:
                continue
            for vendor in ("Eclipse Adoptium","Java","Microsoft","Amazon Corretto","Programs/Eclipse Adoptium"):
                candidates.extend(Path(base).joinpath(vendor).glob("jdk*"))
    for home in candidates:
        if java_major(home) >= minimum:
            return home.resolve()
    return None

def status():
    state = {key: location(key) for key in SPECS}
    java = find_java(25)
    state["java"] = java / "bin" / ("java.exe" if os.name == "nt" else "java") if java else None
    return state

def environment(env=None):
    env = dict(os.environ if env is None else env)
    paths = []
    for key in ("java","llvm","cmake","ninja","gh","git"):
        home = find_java(25) if key == "java" else None
        p = home / "bin" / ("java.exe" if os.name == "nt" else "java") if home else location(key)
        if p:
            paths.append(str(p.parent))
            if key == "java":
                env["JAVA_HOME"] = str(p.parent.parent)
    if paths:
        env["PATH"] = os.pathsep.join(paths + [env.get("PATH", "")])
    return env

def tool(name):
    return shutil.which(name, path=environment()["PATH"])

COMMAND_TOOLS = {
    "clang": "llvm", "clang++": "llvm", "clang-cl": "llvm",
    "llvm-ar": "llvm", "ld.lld": "llvm", "lld-link": "llvm",
    "cmake": "cmake", "ninja": "ninja", "gh": "gh", "git": "git",
}

def command_key(command):
    name = Path(command).name.lower().removesuffix(".exe")
    return COMMAND_TOOLS.get(name)

def missing_commands(commands):
    result = []
    for command in commands:
        key = command_key(command)
        if key and not tool(command) and key not in result:
            result.append(key)
    return tuple(result)

def build_commands(args):
    commands = [args[0]]
    if command_key(args[0]) == "cmake":
        if any(a == "Ninja" or a == "-GNinja" for a in args):
            commands.append("ninja")
        for arg in args:
            if arg.startswith(("-DCMAKE_C_COMPILER=", "-DCMAKE_CXX_COMPILER=")):
                commands.append(arg.split("=", 1)[1])
    return commands

def ghidra_root():
    p = location("ghidra")
    return str(p.parent.parent) if p else ""

def download(spec, dest, progress):
    size = spec["size"]
    maximum = size if size is not None else spec["max_size"]
    if not 0 < maximum <= MAX_ARCHIVE or not re.fullmatch(r"[0-9a-f]{64}", spec["sha256"]):
        raise ValueError("Invalid upstream size or digest.")
    count = 0
    h = hashlib.sha256()
    last = 0.0
    with request(spec["url"]) as response, dest.open("wb") as f:
        while True:
            data = response.read(1024 * 1024)
            if not data:
                break
            count += len(data)
            if count > maximum:
                raise ValueError("Download exceeds expected length.")
            h.update(data)
            f.write(data)
            if time.monotonic() - last > .4:
                progress("Downloading: %.1f MB" % (count/1e6) if size is None else "Downloading: %.1f / %.1f MB" % (count/1e6,size/1e6))
                last = time.monotonic()
    if (size is not None and count != size) or h.hexdigest() != spec["sha256"]:
        raise ValueError("Download size or SHA-256 mismatch.")

def safe_extract(archive, root):
    with zipfile.ZipFile(archive) as z:
        members = z.infolist()
        if sum(i.file_size for i in members) > MAX_EXTRACT:
            raise ValueError("Dependency archive exceeds extraction limit.")
        seen = set()
        for info in members:
            name = info.filename.replace("\\","/")
            p = PurePosixPath(name)
            parts = p.parts
            if p.is_absolute() or not parts or any(
                x in (".","..") or x.endswith((" ",".")) or any(c in x for c in ':*?"<>|') or
                x.split(".")[0].upper() in {"CON","PRN","AUX","NUL", *("COM"+str(n) for n in range(1,10)), *("LPT"+str(n) for n in range(1,10))}
                for x in parts):
                raise ValueError("Unsafe dependency archive path: " + name)
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError("Unexpected symbolic link in Windows dependency ZIP.")
            canonical = "/".join(parts).casefold()
            if canonical in seen:
                raise ValueError("Duplicate dependency archive path.")
            seen.add(canonical)
            target = root.joinpath(*parts)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src,dst,1024*1024)

def find_root(extracted, key):
    rel = SPECS[key][1]
    if key == "android_sdk":
        source = extracted/"cmdline-tools"
        if not (source/"bin"/"sdkmanager.bat").is_file():
            raise ValueError("Android SDK Manager was not found")
        root = extracted/"sdk-root"
        (root/"cmdline-tools").mkdir(parents=True)
        source.rename(root/"cmdline-tools"/"latest")
        return root
    for p in [extracted, *[c for c in extracted.iterdir() if c.is_dir()]]:
        if (p / rel).is_file():
            return p
    if key in ("gba_recomp", "psx_recomp"):
        matches = list(extracted.rglob(rel))
        if len(matches) == 1 and matches[0].is_file():
            return matches[0].parent
    raise ValueError("Expected executable was not found in " + key + " ZIP.")

def install_one(key, progress):
    existing = status()[key]
    if existing:
        progress(SPECS[key][0] + " already installed")
        return existing
    progress("Checking " + SPECS[key][0] + "")
    spec = resolve(key)
    if shutil.disk_usage(BASE).free < (spec["size"] or spec["max_size"]) * 5 + 512*1024**2:
        raise RuntimeError("Insufficient free disk space for " + key)
    with tempfile.TemporaryDirectory(prefix=".setup-", dir=BASE) as tmp:
        stage = Path(tmp)
        archive = stage / "download.zip"
        download(spec, archive, lambda msg: progress(SPECS[key][0] + ": " + msg))
        progress("Extracting " + SPECS[key][0] + "")
        extracted = stage / "unpacked"
        extracted.mkdir()
        safe_extract(archive, extracted)
        root = find_root(extracted, key)
        dest = BASE / (key + "-" + uuid.uuid4().hex[:10])
        root.rename(dest)
        record = {"folder":dest.name,"version":spec["version"],"sha256":spec["sha256"],"source":spec["url"]}
        temp = BASE / (key + ".json.tmp")
        temp.write_text(json.dumps(record,indent=2), encoding="utf-8")
        os.replace(temp, marker(key))
        progress("Installed " + SPECS[key][0])
        return location(key)

def install_all(progress=lambda msg: print(msg, flush=True), keys=RUNTIME):
    if os.name != "nt":
        raise RuntimeError("Automatic dependency setup currently supports Windows 11 x64 only.")
    arch = os.environ.get("PROCESSOR_ARCHITEW6432", os.environ.get("PROCESSOR_ARCHITECTURE","")).upper()
    if arch not in ("AMD64","X86_64"):
        raise RuntimeError("Automatic tool downloads currently support x64 Windows only.")
    BASE.mkdir(parents=True, exist_ok=True)
    # Lock auto-released by Windows if a setup process exits unexpectedly.
    import msvcrt
    with (BASE / ".install.lock").open("a+b") as lock:
        lock.seek(0)
        if not lock.read(1):
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as e:
            raise RuntimeError("Dependency setup is already running in another copy.") from e
        try:
            for key in keys:
                install_one(key, progress)
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
    return status()

def verify_tools():
    """Smoke-test installed command-line tools, including real native compilation."""
    env = environment()
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    if getattr(__import__("sys"), "frozen", False) and os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    reports = []
    for key, args in (("java",["-version"]),("llvm",["--version"]),("cmake",["--version"]),
                      ("ninja",["--version"]),("gh",["--version"]),("git",["--version"])):
        p = status()[key]
        if not p:
            raise RuntimeError("Missing tool: " + key)
        r = managed_process.run([str(p), *args], env=env, capture_output=True, text=True, errors="replace", timeout=60, creationflags=flags)
        if r.returncode:
            raise RuntimeError(key + " failed: " + r.stderr)
        reports.append(key + ": " + (r.stdout or r.stderr).splitlines()[0])
    if not ghidra_root():
        raise RuntimeError("Ghidra launcher missing.")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p/"test.c").write_text("int main(void){return 0;}\n", encoding="ascii")
        r = managed_process.run([str(location("llvm")), str(p/"test.c"), "-o", str(p/"test.exe")], env=env,
                           capture_output=True, text=True, errors="replace", timeout=90, creationflags=flags)
        if r.returncode:
            raise RuntimeError("Compiler/linker test failed: " + r.stderr)
        managed_process.run([str(p/"test.exe")], env=env, check=True, timeout=30, creationflags=flags)
    reports.append("Compiler test passed.")
    reports.append("Ghidra installed. Analysis not tested.")
    return "\n".join(reports)

def install_admin_python():
    for name, args in (("py", ["-3"]), ("python", [])):
        p = tool(name)
        if p and "WindowsApps" not in p:
            try:
                r = managed_process.run([p, *args, "-c", "import sys; raise SystemExit(sys.version_info < (3,11))"], creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
                if r.returncode == 0:
                    return "Python already available."
            except (OSError, subprocess.TimeoutExpired):
                pass
    winget = shutil.which("winget")
    if not winget:
        raise RuntimeError("Install Windows App Installer from Microsoft Store.")
    flags = subprocess.CREATE_NO_WINDOW
    r = managed_process.run([winget,"install","--id","Python.Python.3.13","--exact","--source","winget",
                        "--scope","user","--accept-package-agreements","--accept-source-agreements"],
                       capture_output=True, text=True, errors="replace", timeout=1200, creationflags=flags)
    if r.returncode:
        raise RuntimeError("Python installation failed:\n" + r.stdout[-4000:] + r.stderr[-4000:])
    return "Python installed. Restart Recomp Machine to refresh PATH."

if __name__ == "__main__":
    install_all()
    print(verify_tools())
