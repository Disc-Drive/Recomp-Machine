"""Build an existing Android native runtime with its own Gradle project."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import managed_process
import struct
import zipfile
import core
import dependencies
from analysis_run import CANCELLED

def gradle_root(folder, allow_no_wrapper=False):
    if not str(folder).strip():
        raise ValueError("Select an Android runtime project")
    root = Path(folder).expanduser().resolve()
    for p in (root, root/"android"):
        if (allow_no_wrapper or (p/"gradlew.bat").is_file()) and any((p/name).is_file() for name in
            ("settings.gradle","settings.gradle.kts")):
            return p
    raise ValueError("Select a runtime with an Android Gradle wrapper")

def sdk_root(chosen=""):
    managed = dependencies.location("android_sdk")
    candidates = [chosen] if chosen else [os.environ.get("ANDROID_HOME"),
        os.environ.get("ANDROID_SDK_ROOT"), Path(os.environ.get("LOCALAPPDATA", str(Path.home())))/"Android"/"Sdk",
        managed.parents[3] if managed else None]
    for value in candidates:
        if value:
            root = Path(value).expanduser().resolve()
            if root.is_dir() and any((root/name).is_dir() for name in
                                     ("platforms","cmdline-tools","build-tools")):
                return root
    raise ValueError("Select an Android SDK folder in Settings")

def java_root(chosen=""):
    managed = dependencies.location("android_java")
    candidates = [chosen] if chosen else [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))/"Android"/"Android Studio"/"jbr",
        os.environ.get("JAVA_HOME"), managed.parent.parent if managed else None, dependencies.find_java(17)]
    for value in candidates:
        if value:
            root = Path(value).expanduser().resolve()
            major = dependencies.java_major(root)
            if (chosen and major >= 17) or 17 <= major <= 21:
                return root
    raise ValueError("Select a Gradle-compatible JDK in Settings")

def environment(sdk, java):
    env = dependencies.environment()
    env.update(ANDROID_HOME=str(sdk), ANDROID_SDK_ROOT=str(sdk), JAVA_HOME=str(java),
               PATH=str(java/"bin")+os.pathsep+str(sdk/"platform-tools")+os.pathsep+env.get("PATH",""))
    return env

def missing(sdk_choice="",java_choice=""):
    keys=[]
    for choice,func,key in ((sdk_choice,sdk_root,"android_sdk"),(java_choice,java_root,"android_java")):
        try:
            func(choice)
        except ValueError:
            if choice:
                raise
            keys.append(key)
    return tuple(keys)

def sdk_manager(sdk):
    preferred=Path(sdk)/"cmdline-tools"/"latest"/"bin"/"sdkmanager.bat"
    if preferred.is_file():
        return preferred
    candidates=sorted(Path(sdk).glob("cmdline-tools/*/bin/sdkmanager.bat"))
    if not candidates:
        raise ValueError("Android SDK Manager is missing")
    return candidates[-1]

def licenses(sdk,java):
    manager=sdk_manager(sdk)
    result=managed_process.run(["cmd.exe","/d","/v:off","/c","sdkmanager.bat","--licenses"],
        cwd=str(manager.parent),env=environment(sdk,java),timeout=1800,
        creationflags=subprocess.CREATE_NEW_CONSOLE)
    if result.returncode:
        raise RuntimeError("SDK license review did not complete")

def signer_jar(sdk):
    candidates = list(Path(sdk).glob("build-tools/*/lib/apksigner.jar"))
    def version(p):
        parts = p.parent.parent.name.split(".")
        return tuple(int(x) if x.isdigit() else -1 for x in parts)
    if not candidates:
        raise ValueError("Install Android SDK Build Tools to verify APK signing")
    return max(candidates,key=version)

def check_apk(path):
    """Check archive integrity, manifest and actual ARM64 ELF payload."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if "AndroidManifest.xml" not in names:
            raise ValueError("APK has no Android manifest")
        libs = [n for n in names if n.startswith("lib/arm64-v8a/") and n.endswith(".so")]
        if not libs:
            raise ValueError("APK has no ARM64 native library")
        for name in libs:
            with archive.open(name) as stream:
                header = stream.read(20)
            if len(header)<20 or header[:6]!=b"\x7fELF\x02\x01" or struct.unpack_from("<H",header,18)[0]!=183:
                raise ValueError("APK contains an invalid ARM64 native library")
        bad = archive.testzip()
        if bad:
            raise ValueError("APK archive is damaged")
    return len(libs)

def apks(root):
    return {p.resolve():(p.stat().st_mtime_ns,p.stat().st_size)
            for p in Path(root).glob("**/build/outputs/apk/**/*.apk") if p.is_file()}

def build(project, folder, sdk_choice, java_choice, cancel, log, notify,
          gradle_args=(), required_library=None, gradle_executable=None, env_override=None):
    root = gradle_root(folder, allow_no_wrapper=bool(gradle_executable))
    sdk, java = sdk_root(sdk_choice), java_root(java_choice)
    env = environment(sdk,java) if env_override is None else dict(env_override)
    before = apks(root)
    notify("Building Android APK")
    # Run the project's trusted wrapper from its own working directory.
    # Arguments are fixed and never derived from AI output.
    command = ([gradle_executable] if gradle_executable else ["cmd.exe","/d","/v:off","/c","gradlew.bat"])+["assembleDebug","--no-daemon",*gradle_args]
    rc = core.run_command(command,root,log,timeout=14400,cancel=cancel,env_override=env,append=True)
    if rc:
        return rc, []
    if cancel.is_set():
        return CANCELLED, []
    after = apks(root)
    debug = {p:stamp for p,stamp in after.items() if "debug" in p.name.lower() or any("debug" in part.lower() for part in p.parts[-4:])}
    fresh = sorted(p for p,stamp in debug.items() if before.get(p)!=stamp)
    # Gradle may legitimately reuse an unchanged up-to-date debug artifact.
    candidates = fresh or sorted(debug)
    accepted = []
    for apk in candidates:
        if cancel.is_set():
            return CANCELLED, []
        try:
            check_apk(apk)
            if required_library:
                with zipfile.ZipFile(apk) as archive:
                    if "lib/arm64-v8a/"+required_library not in archive.namelist():
                        raise ValueError("APK is missing its native game library")
        except (ValueError,zipfile.BadZipFile):
            continue
        notify("Verifying APK signature")
        rc = core.run_command([str(java/"bin"/"java.exe"),"-jar",str(signer_jar(sdk)),
            "verify",str(apk)],root,log,timeout=180,cancel=cancel,env_override=env,append=True)
        if rc == 0:
            accepted.append(apk)
    if not accepted:
        raise RuntimeError("No signed ARM64 APK was produced. See build log.")
    dest = Path(project)/"artifacts"/"android"
    dest.mkdir(parents=True,exist_ok=True)
    outputs = []
    for apk in accepted:
        if cancel.is_set():
            return CANCELLED, outputs
        with apk.open("rb") as stream:
            digest = hashlib.file_digest(stream,"sha256").hexdigest()[:12]
        target = dest/(apk.stem+"-"+digest+".apk")
        if not target.exists():
            tmp = target.with_suffix(".tmp")
            shutil.copyfile(apk,tmp)
            os.replace(tmp,target)
        outputs.append(str(target))
    return 0, outputs

def install(apk, sdk_choice, cancel, log):
    apk = Path(apk).resolve()
    check_apk(apk)
    sdk = sdk_root(sdk_choice)
    adb = sdk/"platform-tools"/"adb.exe"
    if not adb.is_file():
        raise ValueError("Install Android SDK Platform Tools in Settings")
    # ADB reports an error if several devices are connected or none is authorized.
    return core.run_command([str(adb),"install","-r",str(apk)],apk.parent,log,timeout=300,cancel=cancel)
