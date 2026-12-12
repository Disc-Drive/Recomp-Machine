"""Project settings, reference catalog and shared build orchestration."""
import hashlib
import json
from pathlib import Path
import os
import core
import dependencies
import native_backends as native
import android_build
import ps2_android
from analysis_run import CANCELLED

TARGETS = ("Windows","Android","Windows and Android")
FIELDS = ("target","backend","tool","config","header","runtime","android_runtime","executable","generate_first")
DEFAULTS = {"target":"Windows","backend":"Automatic","tool":"","config":"","header":"",
            "runtime":"","android_runtime":"","executable":"","generate_first":"false"}
REFERENCES = {
    native.PROFILES[1]: [("gba-recomp","https://github.com/JRickey/gba-recomp"),
        ("GBARecomp","https://github.com/mstan/gbarecomp")],
    native.PROFILES[2]: [("N64Recomp","https://github.com/N64Recomp/N64Recomp"),
        ("Zelda64Recomp","https://github.com/Mr-Wiseguy/Zelda64Recomp")],
    native.PROFILES[3]: [("PSXRecomp","https://github.com/RetroPortingToolKit/psxrecomp")],
    native.PROFILES[4]: [("XenonRecomp","https://github.com/hedge-dev/XenonRecomp")],
    ps2_android.PROFILE: [("PS2Recomp","https://github.com/ran-j/PS2Recomp"),
        ("God of War Recomp","https://github.com/CodeAbhi826/God-Of-War-Recomp")],
}
# Only exact known cartridge revisions qualify as matches.
KNOWN = {"f3ae088181bf583e55daf962a92bb46f4f1d07b7":
    ("Pokemon Emerald USA","https://github.com/mstan/EmeraldRecomp")}

def load(project):
    try:
        data=json.loads((Path(project)/"recomp-workflow.json").read_text(encoding="utf-8"))
        result={**DEFAULTS,**{k:v for k,v in data.items() if k in FIELDS and isinstance(v,str)}}
    except (OSError,ValueError,AttributeError):
        result=DEFAULTS.copy()
    if result["target"] not in TARGETS:
        result["target"]="Windows"
    if result["backend"] not in native.PROFILES:
        result["backend"]="Automatic"
    return result

def atomic_json(path, data):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    os.replace(temp,path)

def save(project, options):
    atomic_json(Path(project)/"recomp-workflow.json",{k:options[k] for k in FIELDS})

def profile(options,binary):
    value=options["backend"]
    return native.detect(binary) if value=="Automatic" else value

def targets(options):
    target=options["target"]
    if target not in TARGETS:
        raise ValueError("Select a build target")
    return ("Windows","Android") if target=="Windows and Android" else (target,)

def identify(binary, backend):
    binary=Path(binary)
    if not binary.is_file():
        raise ValueError("Select a game file")
    with binary.open("rb") as stream:
        digest=hashlib.file_digest(stream,"sha1").hexdigest()
    matched=KNOWN.get(digest)
    return matched,REFERENCES.get(backend,[])

def plan(options,binary):
    selected=targets(options)
    backend=profile(options,binary)
    runtime=options["runtime"].strip()
    android=options["android_runtime"].strip() or runtime
    actions=[]
    generate=options["generate_first"]=="true"
    if "Windows" in selected:
        if runtime:
            actions.append("Windows runtime build")
        elif backend==ps2_android.PROFILE:
            actions.append("PS2 native Windows build")
            generate=False
        elif backend==native.PROFILES[1]:
            actions.extend(("Native translation","Differential verification"))
            generate=False
        else:
            raise ValueError("Select an existing Windows runtime project")
    if "Android" in selected:
        if not android and backend==ps2_android.PROFILE:
            actions.append("PS2 native Android build")
            if selected==("Android",):generate=False
        else:
            if not android:
                raise ValueError("Select a runtime with an Android Gradle project")
            android_build.gradle_root(android)
        actions.append("Android ARM64 APK")
    if generate:
        if backend=="Custom":
            raise ValueError("Select a code generation backend or disable Generate code first")
        if backend!=native.PROFILES[1]:
            native.existing_file(options["config"],"game configuration TOML")
            if backend==native.PROFILES[4]:
                native.existing_file(options["header"],"ppc_context.h")
        actions.insert(0,"Native code generation")
    if runtime and "Windows" in selected and not (Path(runtime)/"CMakeLists.txt").is_file():
        raise ValueError("Select a Windows CMake runtime project")
    return backend,actions,generate

def required(options,binary):
    backend,actions,generate=plan(options,binary)
    keys=[]
    if generate or "Native translation" in actions:
        keys.extend(native.missing(backend,options["tool"]))
        if backend==native.PROFILES[1]:
            keys.extend(dependencies.missing_commands(["clang"]))
    if "Windows runtime build" in actions:
        keys.extend(dependencies.missing_commands(["cmake","ninja","clang","clang++"]))
    if "PS2 native Android build" in actions:
        keys.extend(ps2_android.required())
    elif "PS2 native Windows build" in actions:
        keys.extend(ps2_android.required(android=False))
    return tuple(dict.fromkeys(keys))

def run(project,binary,options,sdk,java,cancel,log,notify):
    project=Path(project)
    backend,actions,generate=plan(options,binary)
    report={"target":options["target"],"backend":backend,"game":str(binary),"steps":[],"artifacts":[],
            "log":str(log),"status":"Building"}
    state=project/"artifacts"/"last-build.json"
    atomic_json(state,report)
    def step(name,work):
        if cancel.is_set():
            report["status"]="Cancelled"
            atomic_json(state,report)
            return CANCELLED
        notify(name)
        entry={"name":name,"status":"Running"}
        report["steps"].append(entry)
        atomic_json(state,report)
        try:
            rc=work()
        except Exception as error:
            entry.update(status="Failed",error=str(error))
            report["status"]="Build failed"
            atomic_json(state,report)
            raise
        entry.update(status="Complete" if rc==0 else "Cancelled" if cancel.is_set() else "Failed",exit_code=rc)
        if rc:
            report["status"]="Cancelled" if cancel.is_set() else "Build failed"
        atomic_json(state,report)
        return rc
    def ps2_stage(message):
        report["current_stage"]=message
        report.setdefault("stage_history",[]).append(message)
        atomic_json(state,report)
        notify(message)
    def translate(action):
        # A separate backend log is appended by core.run_command for multi-step runs.
        rc,folder=native.run(backend,action,project,binary,options["tool"],
            options["config"],options["header"],cancel,log,append=True)
        report["native_folder"]=folder
        return rc
    if generate:
        rc=step("Generating code",lambda:translate("generate"))
        if rc:return rc,report
    for target in targets(options):
        if target=="Windows":
            runtime=options["runtime"].strip()
            if not runtime and backend==ps2_android.PROFILE:
                def make_windows():
                    rc,paths,info=ps2_android.build(project,binary,options,sdk,java,cancel,log,ps2_stage,windows=True)
                    report["ps2_windows"]=info
                    report["artifacts"].extend(paths)
                    return rc
                rc=step("PS2 Windows build",make_windows)
                if rc:return rc,report
            elif not runtime:
                rc=step("Translating game",lambda:translate("generate"))
                if rc:return rc,report
                rc=step("Comparing 600 frames",lambda:translate("verify"))
                if rc:return rc,report
                folder=Path(report["native_folder"])
                report["artifacts"].extend(str(p) for p in (folder/"out").glob("*.dll"))
                report["validation"]="600-frame differential check"
            else:
                root=Path(runtime).resolve()
                out=root/"build-recomp-machine"
                rc=step("Configuring Windows runtime",lambda:core.run_command(
                    ["cmake","-S",str(root),"-B",str(out),"-G","Ninja","-DCMAKE_BUILD_TYPE=Release",
                     "-DCMAKE_C_COMPILER=clang","-DCMAKE_CXX_COMPILER=clang++"],
                    root,log,timeout=7200,cancel=cancel,append=True))
                if rc:return rc,report
                rc=step("Building Windows runtime",lambda:core.run_command(
                    ["cmake","--build",str(out),"--parallel"],root,log,timeout=7200,cancel=cancel,append=True))
                if rc:return rc,report
                report["runtime_build"]=str(out)
                candidates=[p for p in out.rglob("*.exe") if "CMakeFiles" not in p.parts and p.is_file()]
                chosen=Path(options["executable"]).resolve() if options["executable"] else None
                if chosen and chosen in candidates:
                    report["artifacts"].append(str(chosen))
                elif len(candidates)==1:
                    report["artifacts"].append(str(candidates[0]))
        else:
            root=options["android_runtime"] or options["runtime"]
            def make_apk():
                if not root and backend==ps2_android.PROFILE:
                    rc,paths,info=ps2_android.build(project,binary,options,sdk,java,cancel,log,ps2_stage)
                    report["ps2_android"]=info
                else:
                    rc,paths=android_build.build(project,root,sdk,java,cancel,log,notify,game=binary)
                report["artifacts"].extend(paths)
                return rc
            rc=step("PS2 Android build" if not root and backend==ps2_android.PROFILE else "Packaging Android runtime",make_apk)
            if rc:return rc,report
        atomic_json(state,report)
    report["status"]="Build finished"
    atomic_json(state,report)
    return 0,report
