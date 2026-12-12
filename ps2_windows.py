"""Build the pinned PS2Recomp desktop runner with its generated game code."""
from pathlib import Path
import re
import shutil
import tempfile
import android_build
from analysis_run import CANCELLED

def configure(root, boot):
    return ["cmake","-S",str(root),"-B",str(root/"win"),"-G","Ninja",
            "-DCMAKE_BUILD_TYPE=Release","-DCMAKE_C_COMPILER=clang","-DCMAKE_CXX_COMPILER=clang++",
            "-DCMAKE_POLICY_DEFAULT_CMP0168=NEW","-DCMAKE_POLICY_VERSION_MINIMUM=3.5",
            "-DPS2X_BUILD_RECOMP=OFF","-DPS2X_BUILD_ANALYZER=OFF","-DPS2X_BUILD_TEST=OFF",
            "-DPS2X_BUILD_STUDIO=OFF","-DPS2X_BUILD_RUNTIME=ON","-DPS2X_ENABLE_LTO=OFF",
            "-DPS2X_ENABLE_DEBUG_UI=OFF","-DPS2X_ENABLE_FFMPEG=OFF",
            "-DPS2X_ENABLE_RUNNER_UNITY_BUILD=OFF","-DPS2X_ENABLE_RUNNER_PCH=OFF",
            "-DBUILD_SHARED_LIBS=OFF","-DPS2X_DEFAULT_BOOT_ELF="+boot]

def build(project,root,binary,elf,sha,run,cancel,tar,identity,jobs=4):
    output=project/"artifacts"/"windows"
    output.mkdir(parents=True,exist_ok=True)
    disc=binary.suffix.lower()==".iso"
    key=identity(binary) if disc else sha
    data=output/("game-"+key[:12])
    rc=run("Configuring PS2 Windows runtime",configure(root,data.name+"/"+elf.name),root)
    if rc:return rc,[]
    rc=run("Building PS2 Windows runtime",["cmake","--build",str(root/"win"),
           "--target","ps2EntryRunner","--parallel",str(jobs)],root,timeout=14400)
    if rc:return rc,[]
    runner=root/"win"/"ps2xRuntime"/"ps2EntryRunner.exe"
    if not runner.is_file():
        raise RuntimeError("PS2 Windows executable missing")
    rc,data=extract(output,binary,elf,sha,run,cancel,tar,identity,key)
    if rc:return rc,[]
    if cancel.is_set():return CANCELLED,[]
    target=output/(android_build.game_title(binary)+".exe")
    android_build.publish(runner,target)
    return 0,[str(target)]

def extract(output,binary,elf,sha,run,cancel,tar,identity,key):
    disc=binary.suffix.lower()==".iso"
    data=output/("game-"+key[:12])
    boot=data/elf.name
    if not data.exists():
        with tempfile.TemporaryDirectory(dir=output) as temp:
            stage=Path(temp)/"data"
            stage.mkdir()
            if disc:
                rc=run("Extracting PS2 game files",[tar(),"-xf",str(binary),"-C",str(stage)],output,timeout=14400)
                if rc:return rc,None
                for path in stage.rglob("*"):
                    if cancel.is_set():return CANCELLED,None
                    if path.is_symlink() or not (path.is_dir() or path.is_file()):
                        raise ValueError("Unsupported disc entry")
                for path in sorted(stage.rglob("*"),key=lambda p:len(p.parts),reverse=True):
                    name=re.sub(r";[0-9]+$","",path.name)
                    if name in ("",".",".."):
                        raise ValueError("Invalid disc file name")
                    if name!=path.name:
                        target=path.with_name(name)
                        if target.exists():raise ValueError("Duplicate disc file name")
                        path.rename(target)
                if not (stage/"SYSTEM.CNF").is_file():
                    raise ValueError("Disc configuration missing after extraction")
            (stage/elf.name).unlink(missing_ok=True)
            shutil.copyfile(elf,stage/elf.name)
            stage.rename(data)
    if not boot.is_file() or identity(boot)!=sha:
        raise ValueError("Game files do not match the translated executable")
    return 0,data
