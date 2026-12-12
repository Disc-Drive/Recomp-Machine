"""Adapters to existing native recompilers. No game-specific addresses are guessed."""
import hashlib
from pathlib import Path
import core
import dependencies

PROFILES = ("Automatic", "GBA - gba-recomp", "Nintendo 64 - N64Recomp",
            "PlayStation - PSXRecomp", "Xbox 360 - XenonRecomp", "Custom", "PlayStation 2 - PS2Recomp")
TOOLS = dict(zip(PROFILES[1:5], ("recomp.exe", "N64Recomp.exe",
                                 "psxrecomp-game.exe", "XenonRecomp.exe")))
KEYS = {PROFILES[1]:"gba_recomp", PROFILES[3]:"psx_recomp"}

def detect(binary):
    ext = Path(binary).suffix.lower()
    return {".gba":PROFILES[1], ".z64":PROFILES[2], ".n64":PROFILES[2],
            ".v64":PROFILES[2], ".cue":PROFILES[3], ".psx":PROFILES[3],
            ".xex":PROFILES[4], ".iso":PROFILES[6]}.get(ext, "Custom")

def existing_file(path, label):
    if not str(path).strip():
        raise ValueError("Select " + label)
    result = Path(path).expanduser().resolve()
    if not result.is_file():
        raise ValueError("File not found: " + label)
    return result

def executable(profile, chosen):
    if chosen:
        return existing_file(chosen, "recompiler executable")
    key = KEYS.get(profile)
    if key:
        managed = dependencies.location(key)
        if managed:
            return managed
    name = TOOLS.get(profile)
    path = dependencies.tool(name) if name else None
    if path:
        return Path(path).resolve()
    raise ValueError("Select the installed recompiler executable")

def missing(profile, chosen):
    if chosen:
        executable(profile, chosen)
        return ()
    key = KEYS.get(profile)
    if key and not dependencies.location(key) and not dependencies.tool(TOOLS[profile]):
        return (key,)
    executable(profile, chosen)
    return ()

def codegen_command(profile, tool, binary, config="", header=""):
    tool = str(tool)
    if profile == PROFILES[1]:
        args = [tool, "build", str(binary), "--ram"]
        database = Path(tool).parent/"gamedb.sqlite"
        if config:
            args.extend(["--labels", str(existing_file(config, "label map"))])
        elif database.is_file():
            args.extend(["--gamedb", str(database)])
        return args
    cfg = existing_file(config, "game configuration TOML")
    if profile == PROFILES[2]:
        return [tool, str(cfg)]
    if profile == PROFILES[3]:
        return [tool, "--config", str(cfg)]
    if profile == PROFILES[4]:
        return [tool, str(cfg), str(existing_file(header, "ppc_context.h"))]
    raise ValueError("Select a recompiler or use Run command for a custom tool")

def gba_play_command(tool, binary, config=""):
    if config:
        raise ValueError("Play uses automatic label discovery. Clear the explicit label map or use Generate code.")
    args = [str(tool), "play", str(binary), "--no-bios", "--status", "--record-labels"]
    database = Path(tool).parent/"gamedb.sqlite"
    if database.is_file():
        args.extend(["--gamedb", str(database)])
    return args

def gba_environment():
    env = dependencies.environment()
    compiler = dependencies.tool("clang")
    if not compiler:
        raise ValueError("Install a C compiler first")
    env["GBA_RECOMP_CC"] = compiler
    env["RECOMP_KEEP_C"] = "1"
    env.setdefault("RECOMP_JOBS", "4")
    return env

def gba_workspace(project, binary, config=""):
    with Path(binary).open("rb") as stream:
        digest = hashlib.file_digest(stream,"sha256").hexdigest()
    label_hash = ""
    if config:
        with existing_file(config, "label map").open("rb") as stream:
            label_hash = "-" + hashlib.file_digest(stream,"sha256").hexdigest()[:12]
    p = Path(project)/"native"/"gba"/(digest[:16]+label_hash)
    p.mkdir(parents=True, exist_ok=True)
    return p

def run(profile, action, project, binary, chosen, config, header, cancel, log, append=False):
    binary = existing_file(binary, "game file")
    tool = executable(profile, chosen)
    if profile == PROFILES[1]:
        cwd = gba_workspace(project, binary, config)
        env = gba_environment()
        artifact = cwd/"out"/(binary.stem+".dll")
        if action == "play":
            args = gba_play_command(tool, binary, config)
        elif action == "verify":
            if not artifact.is_file():
                raise ValueError("Generate code before verifying")
            args = [str(tool),"verify",str(binary),"--frames","600","--reuse"]
        else:
            args = codegen_command(profile, tool, binary, config, header)
            artifact.unlink(missing_ok=True)
        rc = core.run_command(args,cwd,log,timeout=86400,cancel=cancel,env_override=env,append=append)
        if rc == 0 and action == "generate" and not artifact.is_file():
            raise RuntimeError("Native library was not produced")
        if rc == 0 and action == "verify" and "verify MATCH" not in core.tail(log,100000):
            raise RuntimeError("Verification did not report a match")
        return rc, str(cwd)
    if action != "generate":
        raise ValueError("Build and launch the game's runtime project for this backend")
    cfg = existing_file(config,"game configuration TOML")
    args = codegen_command(profile,tool,binary,config,header)
    return core.run_command(args,cfg.parent,log,timeout=86400,cancel=cancel,append=append),str(cfg.parent)
