"""Shared PS2Recomp translation and Windows and Android packaging."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib
import core
import dependencies
import managed_process
import android_build
import ps2_host
import ps2_overlay
import ps2_live
import ps2_mmi
import ps2_probe
import compatibility
import ps2_review
import ps2_windows
import ps2_packaging
import ps2_launcher
from analysis_run import CANCELLED

URL = "https://github.com/ran-j/PS2Recomp.git"
REVISION = "a25c97a4284aab547cbf6f50758238c8cf4ac827"
PROFILE = "PlayStation 2 - PS2Recomp"
MAX_ELF = 128 * 1024 * 1024

def required(android=True):
    return (*dependencies.missing_commands(["git","cmake","ninja","clang","clang++"]),
            *(() if not android or dependencies.location("gradle89") else ("gradle89",)))

def identity(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()

def validate_elf(data):
    if len(data)<52 or data[:6]!=b"\x7fELF\x01\x01" or int.from_bytes(data[18:20],"little")!=8:
        raise ValueError("Expected a little-endian 32-bit MIPS PS2 ELF")
    if len(data)>MAX_ELF:
        raise ValueError("PS2 ELF exceeds the supported size")
    if int.from_bytes(data[16:18],"little")!=2:
        raise ValueError("Expected an executable PS2 ELF")
    return data

def member_key(value):
    # ISO9660 revisions may appear with a ;1 suffix. Do not permit traversal.
    value=value.replace("\\","/").removeprefix("./").rstrip("/")
    if not value or value==".":
        return ""
    parts=value.split("/")
    if any(not p or p in (".","..") or ":" in p or any(c in p for c in "\r\n\x00") for p in parts):
        raise ValueError("Unsafe disc file path")
    return "/".join(re.sub(r";[0-9]+$","",p).upper() for p in parts)

def boot_member(cnf, members):
    match=re.search(r"(?im)^\s*BOOT2\s*=\s*cdrom0:\s*[\\/]*([^\r\n]+?)\s*$",cnf)
    if not match:
        raise ValueError("Disc does not have a PS2 BOOT2 entry in SYSTEM.CNF")
    key=member_key(match.group(1).strip())
    found=[p for p in members if member_key(p)==key]
    if len(found)!=1:
        raise ValueError("PS2 boot executable is missing or ambiguous")
    # Upstream maps cdrom0 to the directory containing the executable.
    if "/" in key:
        raise ValueError("Nested PS2 boot executables need a custom runtime")
    return found[0],key

def capture(args,cwd,timeout=120):
    result=managed_process.run(args,cwd=str(cwd),capture_output=True,timeout=timeout,
        env=dependencies.environment(),creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
    if result.returncode:
        raise RuntimeError("Tool failed: "+str(args[0])+"\n"+result.stderr.decode("utf-8","replace")[-4000:])
    return result.stdout

def tar_program():
    # Windows ships bsdtar. Use its existing ISO9660 reader.
    path=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"tar.exe"
    if path.is_file():
        return str(path)
    alternative=shutil.which("bsdtar")
    if alternative:
        return alternative
    raise ValueError("Windows tar.exe or bsdtar is required to read ISO images")

def disc_listing(binary):
    tar=tar_program()
    binary=Path(binary).resolve()
    listing=capture([tar,"-tf",str(binary)],binary.parent,timeout=300).decode("utf-8","replace")
    members=[line.strip() for line in listing.splitlines() if line.strip() not in ("",".","./")]
    keys=[member_key(p) for p in members]
    if len(keys)!=len(set(keys)):
        raise ValueError("Disc contains ambiguous file names")
    cnf=[p for p in members if member_key(p)=="SYSTEM.CNF"]
    if len(cnf)!=1:
        raise ValueError("No unique SYSTEM.CNF found in the ISO")
    text=capture([tar,"-xOf",str(binary),"--",cnf[0]],binary.parent)
    if len(text)>65536:
        raise ValueError("SYSTEM.CNF is unexpectedly large")
    boot,name=boot_member(text.decode("ascii","replace"),members)
    if not re.fullmatch(r"[A-Z0-9_.-]{1,64}",name):
        raise ValueError("Unsupported PS2 boot executable name")
    return members,boot,name

def extract_boot(binary,root):
    binary=Path(binary).resolve()
    if binary.suffix.lower()==".iso":
        _,member,name=disc_listing(binary)
        data=capture([tar_program(),"-xOf",str(binary),"--",member],binary.parent,timeout=300)
    else:
        name=binary.name.upper()
        if not re.fullmatch(r"[A-Z0-9_.-]{1,64}",name):
            name="GAME.ELF"
        if binary.stat().st_size>MAX_ELF:
            raise ValueError("PS2 ELF exceeds the supported size")
        data=binary.read_bytes()
    validate_elf(data)
    root.mkdir(parents=True,exist_ok=True)
    target=root/name
    target.write_bytes(data)
    return target,hashlib.sha256(data).hexdigest()

def analysis_elf(project,binary):
    return extract_boot(binary,Path(project)/"analysis"/"ps2-boot")[0]

def export_disc(project,binary,cancel,log):
    binary=Path(binary).resolve()
    if binary.suffix.lower()!=".iso":
        raise ValueError("Choose a PS2 disc image")
    elf=analysis_elf(project,binary)
    output=Path(project)/"artifacts"/"ps2-data"
    output.mkdir(parents=True,exist_ok=True)
    def run(stage,args,cwd,timeout):
        return core.run_command(args,cwd,log,timeout=timeout,cancel=cancel,append=True)
    key=identity(binary)
    windows=Path(project)/"artifacts"/"windows"
    if (windows/("game-"+key[:12])).is_dir():
        output=windows
    rc,folder=ps2_windows.extract(output,binary,elf,identity(elf),run,cancel,tar_program,identity,key)
    if not rc and not cancel.is_set():
        os.startfile(str(folder))
    return rc,str(folder or output)

def git_text(root,*args):
    git=dependencies.tool("git")
    if not git:raise ValueError("Git is required for PS2Recomp")
    return capture([git,"-C",str(root),*args],root).decode("utf-8","replace").strip()

def replace_once(source,old,new):
    if source.count(old)!=1:
        raise RuntimeError("Pinned PS2Recomp source layout changed")
    return source.replace(old,new,1)

# A single huge translated function can take hours in the optimizer.
# Keep normal flags for the runtime and the large registration table.
LARGE_FUNCTION_OPTIONS = """
if(ANDROID)
    foreach(unit IN LISTS RECOMP_GENERATED)
        if(unit MATCHES "/sub_[^/]+[.]cpp$")
            file(SIZE "${unit}" unit_bytes)
            if(unit_bytes GREATER_EQUAL 1048576)
                set_property(SOURCE "${unit}" APPEND PROPERTY COMPILE_OPTIONS -O0 -g0)
            endif()
        endif()
    endforeach()
endif()
"""

def configure_runner(root,package):
    # Start from the exact upstream tracked files, not earlier generated patches.
    cmake_path="ps2xRuntime/CMakeLists.txt"
    cmake=git_text(root,"show","HEAD:"+cmake_path)
    anchor='set(RUNNER_MAIN_CPP "${CMAKE_CURRENT_SOURCE_DIR}/src/runner/main.cpp")'
    cmake=replace_once(cmake,anchor,
        'list(REMOVE_ITEM RUNNER_SRC_FILES "${CMAKE_CURRENT_SOURCE_DIR}/src/runner/register_functions.cpp")\n'
        'file(GLOB RECOMP_GENERATED CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/recomp-generated/*.cpp")\n'
        'list(APPEND RUNNER_SRC_FILES ${RECOMP_GENERATED})\n'+LARGE_FUNCTION_OPTIONS+anchor)
    anchor2='if(PS2X_ENABLE_RUNNER_UNITY_BUILD)\n'
    cmake=replace_once(cmake,anchor2,
        'target_include_directories(ps2EntryRunner PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/recomp-generated")\n'+anchor2)
    changed=cmake+"\n"
    if (root/cmake_path).read_text(encoding="utf-8")!=changed:
        (root/cmake_path).write_text(changed,encoding="utf-8")
    gradle_path="android/app/build.gradle"
    gradle=git_text(root,"show","HEAD:"+gradle_path)
    gradle=replace_once(gradle,"applicationId 'com.ps2x.runner'","applicationId '"+package+"'")
    gradle=replace_once(gradle,"abiFilters 'arm64-v8a', 'x86_64'","abiFilters 'arm64-v8a'")
    # Generated functions are independent translation units; keep memory use bounded.
    gradle=replace_once(gradle,"'-DPS2X_RUNNER_UNITY_BUILD_BATCH_SIZE=32',",
        "'-DPS2X_ENABLE_RUNNER_UNITY_BUILD=OFF',\n                        '-DPS2X_ENABLE_RUNNER_PCH=OFF',\n                        '-DPS2X_ENABLE_LTO=OFF',")
    gradle=ps2_packaging.patch_gradle(gradle)
    changed=gradle+"\n"
    if (root/gradle_path).read_text(encoding="utf-8")!=changed:
        (root/gradle_path).write_text(changed,encoding="utf-8")

def stage_generated(source,dest, deferred=()):
    files=list(source.glob("*.cpp"))
    if not (source/"register_functions.cpp").is_file() or len(files)<2:
        raise RuntimeError("PS2Recomp did not produce game functions")
    headers=[source/"ps2_recompiled_functions.h",source/"ps2_recompiled_stubs.h"]
    if not all(p.is_file() for p in headers):
        raise RuntimeError("PS2Recomp did not produce its generated headers")
    dest.mkdir(parents=True,exist_ok=True)
    expected={path.name for path in files+headers}
    for old in dest.iterdir():
        if old.is_file() and old.suffix in (".cpp",".h") and old.name not in expected:old.unlink()
    for path in files+headers:
        if path.name in deferred:continue
        target=dest/path.name
        if not target.is_file() or identity(target)!=identity(path):
            shutil.copyfile(path,target)
    return len(files)-1

def use_config(config,elf,out):
    # An explicit config may be supplied for this exact ELF. Never silently
    # apply a different game's stubs or addresses.
    data=tomllib.loads(Path(config).read_text(encoding="utf-8"))
    general=data.get("general",{})
    if not isinstance(general,dict) or not general.get("input"):
        raise ValueError("PS2 TOML needs a general.input ELF")
    source=(Path(config).resolve().parent/str(general["input"])).resolve()
    if not source.is_file() or identity(source)!=identity(elf):
        raise ValueError("PS2 TOML input does not match this boot executable")
    text=Path(config).read_text(encoding="utf-8")
    pattern=r'(?m)^\s*output\s*=\s*[^\r\n]+'
    if len(re.findall(pattern,text))!=1:
        raise ValueError("PS2 TOML needs one general.output path")
    text=re.sub(pattern,lambda m:"output = "+json.dumps(str(out)),text)
    # Preserve relative paths by running from the original config directory.
    target=out.parent/"config.toml"
    target.write_text(text,encoding="utf-8")
    return target,Path(config).resolve().parent

def build(project,binary,options,sdk_choice,java_choice,cancel,log,notify,windows=False):
    project=Path(project).resolve()
    binary=Path(binary).resolve()
    short=hashlib.sha256(str(project).encode()).hexdigest()[:12]
    cache=core.APP_DIR/"ps2-android"/short
    cache.mkdir(parents=True,exist_ok=True)
    notify("Reading PS2 boot executable")
    elf,sha=extract_boot(binary,cache/"boot")
    package="com.recompmachine.ps2.g"+sha[:16]
    root=cache/("source-"+sha[:12]+"-"+REVISION[:8])
    if cancel.is_set():return CANCELLED,[],{}
    def run(stage,args,cwd,timeout=7200,env=None):
        if cancel.is_set():return CANCELLED
        notify(stage)
        return core.run_command(args,cwd,log,timeout=timeout,cancel=cancel,
            append=True,env_override=ps2_host.dependency_environment(dependencies.environment() if env is None else env))
    if not (root/".git").is_dir():
        if root.exists() and any(root.iterdir()):
            raise ValueError("Incomplete PS2Recomp checkout: "+str(root))
        rc=run("Initializing PS2Recomp source",["git","-c","core.longpaths=true","init",str(root)],cache)
        if rc:return rc,[],{}
        rc=run("Configuring upstream source",["git","remote","add","origin",URL],root)
        if rc:return rc,[],{}
    if git_text(root,"remote","get-url","origin")!=URL:
        raise ValueError("Unexpected PS2Recomp source origin")
    try:
        current=git_text(root,"rev-parse","HEAD")
    except RuntimeError:
        current=""
    if current!=REVISION:
        rc=run("Downloading pinned PS2Recomp source",["git","-c","core.longpaths=true","fetch","--depth","1","origin",REVISION],root)
        if rc:return rc,[],{}
        rc=run("Selecting PS2Recomp revision",["git","-c","core.longpaths=true","checkout","--detach",REVISION],root)
        if rc:return rc,[],{}
    if git_text(root,"rev-parse","HEAD")!=REVISION:
        raise ValueError("Unexpected PS2Recomp revision")
    tracked=git_text(root,"diff","--name-only","HEAD").splitlines()
    if set(tracked)-{"ps2xRuntime/CMakeLists.txt","android/app/build.gradle",ps2_host.HOST_CMAKE,ps2_packaging.DESKTOP_SETTINGS,ps2_launcher.MANIFEST,ps2_launcher.MAIN_CPP,ps2_overlay.SCHEDULER}:
        raise ValueError("Managed PS2Recomp checkout has unexpected local changes")
    original=git_text(root,"show","HEAD:"+ps2_host.HOST_CMAKE)
    patched=ps2_host.dependency_source(original)+"\n"
    host_cmake=root/ps2_host.HOST_CMAKE
    if host_cmake.read_text(encoding="utf-8")!=patched:
        host_cmake.write_text(patched,encoding="utf-8")
    host=root/ps2_host.HOST_DIRECTORY
    rc=run("Configuring PS2 host tools",ps2_host.configure_command(root),root)
    if rc:return rc,[],{}
    rc=run("Building PS2 analyzer and recompiler",ps2_host.build_command(root),root)
    if rc:return rc,[],{}
    analyzer=host/"ps2xAnalyzer"/"ps2_analyzer.exe"
    translator=host/"ps2xRecomp"/"ps2_recomp.exe"
    if not analyzer.is_file() or not translator.is_file():
        raise RuntimeError("PS2 host tools were not produced")
    config=options.get("config","").strip()
    # Explicit function maps can reference mutable CSV files. Do not reuse cached
    # translation for a user-supplied configuration without verifying every input.
    config_id=identity(config) if config else "analyzer"
    work=root/("translation-"+config_id[:12])
    work.mkdir(exist_ok=True)
    generated=work/"output"
    installed=root/"ps2xRuntime"/"recomp-generated"
    stamp=work/"source-ready.json"
    valid={"elf":sha,"revision":REVISION,"config":config_id}
    try:previous=json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError,ValueError):previous=None
    if config or previous!=valid or not (generated/"register_functions.cpp").is_file():
        stamp.unlink(missing_ok=True)
        if generated.exists():shutil.rmtree(generated)
        if config:
            cfg,cwd=use_config(config,elf,generated)
        else:
            cfg=work/"config.toml";cwd=work
            rc=run("Analyzing PS2 executable", [str(analyzer),str(elf),str(cfg)],work)
            if rc:return rc,[],{}
        rc=run("Translating PS2 machine code",[str(translator),str(cfg)],cwd,timeout=14400)
        if rc:return rc,[],{}

    else:
        notify("Reusing PS2 native source")
    notify("Checking PS2 instruction coverage")
    target="Windows" if windows else "Android"
    history=compatibility.History("PS2",REVISION,target,sha)
    # Compare the final instrumented text, never overwrite it with raw source first.
    sites=list(ps2_review.inspect(generated,cancel))
    if cancel.is_set():return CANCELLED,[],{}
    count=stage_generated(generated,installed,{site["source"] for site in sites})
    if not stamp.exists():stamp.write_text(json.dumps(valid),encoding="utf-8")
    ai=options.get("review") if options.get("ps2_review") else None
    coverage=ps2_review.review(project,installed,sha,ai,cancel,notify,hybrid=True,
                               sites=sites,raw_folder=generated)
    if cancel.is_set():return CANCELLED,[],{}
    notify("Preparing PS2 runtime for dynamically loaded code")
    scheduler=root/ps2_overlay.SCHEDULER
    source=git_text(root,"show","HEAD:"+ps2_overlay.SCHEDULER)
    vector_code=ps2_mmi.generate(git_text(root,"show","HEAD:"+ps2_mmi.ENUMS),
                                 git_text(root,"show","HEAD:"+ps2_mmi.HELPERS))
    rc=ps2_probe.verify(root,vector_code,run,history)
    if rc:return rc,[],{"coverage":coverage,"elf_sha256":sha}
    patched=ps2_overlay.patch(source,ps2_overlay.load_ranges(elf),vector_code,ps2_live.HELPERS)+"\n"
    if scheduler.read_text(encoding="utf-8")!=patched:
        scheduler.write_text(patched,encoding="utf-8")
    configure_runner(root,package)
    workers={}
    def checked(build_target):
        result=ps2_review.compile_with_retry(build_target,installed,log,options.get("review"),cancel,notify,history,workers)
        if not cancel.is_set():
            history.record("build",core.VERSION,coverage["distinct_addresses"],"passed" if result[0]==0 else "failed")
        return result
    if windows:
        main=root/ps2_launcher.MAIN_CPP
        original=git_text(root,"show","HEAD:"+ps2_launcher.MAIN_CPP)+"\n"
        if main.read_text(encoding="utf-8")!=original:
            main.write_text(original,encoding="utf-8")
        rc,paths=checked(lambda:ps2_windows.build(project,root,binary,elf,sha,run,cancel,tar_program,identity,**workers))
        return rc,paths,{"elf_sha256":sha,"generated_units":count,"coverage":coverage,
                         "validation":"Gameplay unverified"}
    notify("Preparing Android runtime configuration")
    ps2_packaging.remove_desktop_settings(root)
    ps2_launcher.write(root,lambda name:git_text(root,"show","HEAD:"+name),elf.name,binary.suffix.lower()==".iso",android_build.game_title(binary))
    # Fetch the existing Android dependencies outside CMake so the SDK's
    # older CMake does not launch nested Ninja dependency builds on Windows.
    android_sources=cache/"a4"
    android_sources.mkdir(exist_ok=True)
    for name,url,revision,required_file,_ in ps2_packaging.SOURCES:
        folder=android_sources/name
        if not (folder/".git").is_dir():
            if folder.exists() and any(folder.iterdir()):
                raise ValueError("Unexpected Android dependency directory: "+str(folder))
            rc=run("Preparing "+name,["git","init",str(folder)],android_sources)
            if rc:return rc,[],{}
        try:
            origin=git_text(folder,"remote","get-url","origin")
        except RuntimeError:
            rc=run("Configuring "+name,["git","remote","add","origin",url],folder)
            if rc:return rc,[],{}
            origin=git_text(folder,"remote","get-url","origin")
        if origin!=url:
            raise ValueError("Unexpected Android dependency origin: "+name)
        try:
            current=git_text(folder,"rev-parse","HEAD")
        except RuntimeError:
            current=""
        if current!=revision:
            rc=run("Downloading "+name,["git","fetch","--depth","1","origin",revision],folder)
            if rc:return rc,[],{}
            rc=run("Checking out "+name,["git","checkout","--detach",revision],folder)
            if rc:return rc,[],{}
        if git_text(folder,"rev-parse","HEAD")!=revision or not (folder/required_file).is_file():
            raise RuntimeError("Incomplete Android dependency: "+name)
        changed=set(git_text(folder,"diff","--name-only","HEAD").splitlines())
        allowed={ps2_packaging.RAYLIB_CMAKE} if name=="raylib" else set()
        if changed-allowed:
            raise ValueError("Android dependency has local modifications: "+name)
        if name=="raylib":
            original=git_text(folder,"show","HEAD:"+ps2_packaging.RAYLIB_CMAKE)
            patched=ps2_packaging.patch_raylib(original)+"\n"
            target=folder/ps2_packaging.RAYLIB_CMAKE
            if target.read_text(encoding="utf-8")!=patched:
                target.write_text(patched,encoding="utf-8")
    sdk=android_build.sdk_root(sdk_choice)
    java=android_build.java_root(java_choice)
    env=android_build.environment(sdk,java)
    gradle=dependencies.location("gradle89")
    if not gradle:raise ValueError("Gradle 8.9 is required")
    # SDK Manager uses the accepted licenses. Gradle provisions remaining
    # project SDK and NDK components automatically.
    if not (sdk/"platform-tools"/"adb.exe").is_file():
        manager=android_build.sdk_manager(sdk)
        rc=run("Installing Android platform tools",[str(manager),"--install","platform-tools"],
            manager.parent,timeout=1800,env=env)
        if rc:return rc,[],{}
    device_root="/storage/emulated/0/Android/data/"+package+"/files"
    def android_target():
        build_env=ps2_host.dependency_environment(env)
        args=["-Pps2xBootElf="+device_root+"/"+elf.name,*ps2_packaging.gradle_arguments(android_sources,cache/"b"/sha[:12])]
        if "jobs" in workers:
            jobs=str(workers["jobs"])
            args.append("--max-workers="+jobs)
            build_env["CMAKE_BUILD_PARALLEL_LEVEL"]=jobs
        return android_build.build(project,root,sdk_choice,java_choice,cancel,log,notify,
            gradle_args=args,required_library="libps2EntryRunner.so",gradle_executable=str(gradle),
            env_override=build_env,game=binary)
    rc,paths=checked(android_target)
    result={"coverage":coverage,"source":URL,"revision":REVISION,"elf":str(elf),"elf_sha256":sha,
        "package":package,"device_root":device_root,"generated_units":count,
        "launcher":ps2_launcher.ACTIVITY,
        "analysis":"Custom function map" if config else "Upstream heuristic analyzer",
        "validation":"Signed ARM64 APK. Gameplay not verified." if rc==0 and paths else "APK not produced or verified."}
    return rc,paths,result

def install(apk,binary,info,sdk_choice,cancel,log,notify):
    if not re.fullmatch(r"com\.recompmachine\.ps2\.g[0-9a-f]{16}",info.get("package","")):
        raise ValueError("Invalid PS2 build package")
    elf=Path(info["elf"])
    if not elf.is_file() or identity(elf)!=info["elf_sha256"]:
        raise ValueError("PS2 boot executable changed. Rebuild the APK.")
    if Path(binary).suffix.lower()==".iso":
        # Re-read the disc identity before copying the game files.
        _,member,name=disc_listing(binary)
        data=capture([tar_program(),"-xOf",str(Path(binary).resolve()),"--",member],Path(binary).parent,300)
        if hashlib.sha256(data).hexdigest()!=info["elf_sha256"]:
            raise ValueError("Disc executable does not match the APK")
    sdk=android_build.sdk_root(sdk_choice)
    adb=sdk/"platform-tools"/"adb.exe"
    rc=android_build.install(apk,sdk_choice,cancel,log)
    if rc:return rc
    if cancel.is_set():return CANCELLED
    device=info["device_root"]
    if device!="/storage/emulated/0/Android/data/"+info["package"]+"/files":
        raise ValueError("Unexpected Android data directory")
    def run(args,cwd):
        return core.run_command(args,cwd,log,timeout=14400,cancel=cancel,append=True)
    rc=run([str(adb),"shell","mkdir","-p",device],elf.parent)
    if rc:return rc
    if Path(binary).suffix.lower()==".iso":
        notify("Extracting disc files for Android")
        # bsdtar's default secure extraction rejects absolute paths,
        # dot-dot traversal and symlink traversal. Use a fresh directory.
        with tempfile.TemporaryDirectory(prefix="disc-",dir=elf.parent) as temp:
            binary=Path(binary).resolve()
            rc=run([tar_program(),"-xf",str(binary),"-C",temp],elf.parent)
            if rc:return rc
            for path in Path(temp).rglob("*"):
                if path.is_symlink():
                    raise ValueError("Unsupported link in disc image")
            notify("Copying game data to Android")
            rc=run([str(adb),"push",str(Path(temp))+"/.",device+"/"],elf.parent)
            if rc:return rc
    # Use the canonical serial name even if the ISO reader changed casing.
    notify("Copying PS2 boot executable")
    rc=run([str(adb),"push",str(elf),device+"/"+elf.name],elf.parent)
    if rc:return rc
    notify("Launching PS2 Android build")
    return run([str(adb),"shell","am","start","-W","-n",info["package"]+"/"+info.get("launcher","android.app.NativeActivity")],elf.parent)
