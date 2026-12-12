"""Collect bounded, local diagnostics without reading game or source contents."""
from collections import Counter, deque
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sys

MAX_SCAN = 8 * 1024 * 1024
MAX_REPORT = 120000

def redact(text, secrets=(), paths=()):
    text = str(text)
    for value in sorted({str(s) for s in secrets if s}, key=len, reverse=True):
        text = text.replace(value, "[redacted]")
    replacements = [(str(p), label) for p,label in paths if p]
    home = str(Path.home())
    replacements.append((home, "[home]"))
    for path,label in sorted(replacements,key=lambda x:len(x[0]),reverse=True):
        if len(path)>3:
            for variant in {path,path.replace("\\","/"),path.replace("\\","\\\\")}:
                text=re.sub(re.escape(variant),lambda m:label,text,flags=re.I)
    text=re.sub(r"(?i)(?:[A-Z]:[\\/]+Users[\\/]+|/home/|/Users/)[^\\/\r\n'\" ]+", "[home]",text)
    text=re.sub(r"(?i)(authorization\s*[:=]\s*(?:bearer\s+)?|(?:api[_-]?key|access[_-]?token|password|secret|token)['\"]?\s*[:=]\s*['\"]?)[^\s,'\";]+",r"\1[redacted]",text)
    text=re.sub(r"\b(?:gh[pousr]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+|sk-[A-Za-z0-9_-]{12,})\b","[redacted]",text)
    text=re.sub(r"(?i)(https?://)[^/\s:@]+:[^/\s@]+@",r"\1[redacted]@",text)
    return text

def json_text(value):
    return json.dumps(value,indent=2,ensure_ascii=False,default=str)

def read_json(path, maximum=2*1024*1024):
    try:
        with Path(path).open("rb") as f:
            data=f.read(maximum+1)
        if len(data)>maximum:
            return {"unavailable":"Metadata exceeds diagnostic limit"}
        value=json.loads(data)
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError):
        return {}

def recent(paths, limit):
    items=[]
    for p in paths:
        try:
            if p.is_file() and not p.is_symlink():
                items.append((p.stat().st_mtime_ns,p))
        except OSError:
            pass
    return [p for _,p in sorted(items,reverse=True)[:limit]]

def inside(path,root):
    try:
        return Path(path).resolve().is_relative_to(Path(root).resolve())
    except (OSError,ValueError):
        return False

def log_summary(path):
    """Preserve the first failure, timing table, command and tail; count repeated errors."""
    first=[]
    last=deque(maxlen=45)
    samples=[]
    recent_errors=deque(maxlen=12)
    commands=deque(maxlen=12)
    timing=[]
    counts=Counter()
    read=0
    with Path(path).open("rb") as f:
        size=os.fstat(f.fileno()).st_size
        while read<MAX_SCAN:
            raw=f.readline(min(32768,MAX_SCAN-read))
            if not raw:
                break
            read+=len(raw)
            line=raw.decode("utf-8","replace").strip()
            if not line:
                continue
            line=line[:3000]
            if len(first)<8:
                first.append(line)
            last.append(line)
            lower=line.lower()
            if line.startswith("Command:"):
                commands.append(line)
            if "manifest " in lower and "still dirty" in lower:
                counts["Ninja manifest regeneration failures"]+=1
            if "filename too long" in lower or "path too long" in lower:
                counts["Path length failures"]+=1
            if "unhandled-instruction" in lower: counts["Unhandled PS2 instruction reports"]+=1
            if "cxx1425" in lower: counts["Android native configuration errors"]+=1
            if "unable to resolve constructor" in lower: counts["Instruction decoding errors"]+=1
            if "invalid instruction address" in lower: counts["Invalid instruction addresses"]+=1
            if "non-existing memory" in lower: counts["Invalid memory references"]+=1
            if "failed to create function" in lower: counts["Function discovery failures"]+=1
            if "analysis timed out" in lower: counts["Analysis timeouts"]+=1
            if re.search(r"\b(?:error|fatal|exception|failed|mismatch|timed out|undefined reference)\b",lower) and "export progress:" not in lower:
                counts["Error or failure lines"]+=1
                recent_errors.append(line)
                if len(samples)<18:
                    samples.append(line)
            if len(timing)<40 and re.search(r"\s+\d+(?:\.\d+)?\s+secs?\b",line):
                timing.append(line)
        if size>read:
            f.seek(max(0,size-24000))
            last=deque((s[:3000] for s in f.read(24000).decode("utf-8","replace").splitlines() if s.strip()),maxlen=45)
    return "\n".join(["Log: "+str(path),"Bytes: "+str(size),
        "Counts cover "+str(read)+" bytes"+(" - partial scan" if read<size else ""),
        json_text(dict(counts)),"Opening lines:","\n".join(first)[:4000],
        "Recent commands:","\n".join(commands)[-6000:],
        "First failure lines:","\n".join(samples)[:4000],
        "Recent failure lines:","\n".join(recent_errors)[-4000:],
        "Analyzer timings:","\n".join(timing)[:4000],"Final lines:","\n".join(last)[-6000:]])

def game_info(binary):
    p=Path(binary)
    if not binary or not p.is_file():
        return {"selected":False}
    info={"name":p.name,"bytes":p.stat().st_size,"extension":p.suffix.lower()}
    # Hash only reasonably sized images. Never include their contents in the report.
    if info["bytes"]<=128*1024*1024:
        with p.open("rb") as f:
            info["sha256"]=hashlib.file_digest(f,"sha256").hexdigest()
    else:
        info["sha256"]="Not calculated for images over 128 MB"
    return info

def metadata_summary(project):
    sections=[]
    build_path=project/"artifacts"/"last-build.json"
    build=read_json(build_path) if inside(build_path,project) else {}
    if build:
        files=[]
        for value in build.get("artifacts",[]):
            if not isinstance(value,str):continue
            path=Path(value)
            try:
                files.append({"path":str(path),"exists":path.is_file(),
                              "bytes":path.stat().st_size if path.is_file() else None})
            except OSError:
                files.append({"path":str(path),"exists":"Unknown"})
        sections.append("Last guided build on disk\n"+json_text(build)[:12000])
        sections.append("Reported artifact inventory\n"+json_text(files)[:6000])
    summaries=recent((project/"analysis").glob("*/functions/summary.txt"),3)
    for p in summaries:
        if not inside(p,project):continue
        with p.open("rb") as f:
            summary=f.read(4096).decode("utf-8","replace")
        sections.append("Analysis "+p.parent.parent.name+"\n"+summary+
                        "\nC files on disk: "+str(sum(1 for _ in p.parent.glob("*.c"))))
    manifests=recent((project/"reconstruction").glob("*/*/results.json"),2)
    for p in manifests:
        if not inside(p,project):continue
        data=read_json(p)
        funcs=data.get("functions",{})
        if not isinstance(funcs,dict):continue
        counts=Counter(str(v.get("state","unknown")) for v in funcs.values() if isinstance(v,dict))
        failures=[{"function":k,"state":v.get("state"),"detail":str(v.get("detail",""))[:1500]}
            for k,v in funcs.items() if isinstance(v,dict) and v.get("state")!="compiled"][:8]
        sections.append("AI reconstruction "+p.parent.parent.name+"\n"+json_text({
            "model":data.get("model"),"states":dict(counts),"examples":failures}))
    return sections

def collect(snapshot, secrets=()):
    """Snapshot is plain data from the GUI. This function never accesses Tk."""
    project=Path(snapshot["project"]) if snapshot.get("project") else None
    binary=snapshot.get("binary","")
    options=snapshot.get("options",{})
    paths=[(project,"[project]"),(binary,"[game]/"+Path(binary).name if binary else "[game]")]
    for key in ("runtime","android_runtime"):
        if options.get(key):
            paths.append((options[key],"["+key+"]"))
    sections=["RECOMP MACHINE DIAGNOSTIC REPORT",
        "Generated: "+datetime.now(timezone.utc).isoformat(),
        "Application: "+str(snapshot.get("version","Unknown")),
        "System: "+platform.platform()+" | "+platform.machine()+" | Python "+sys.version.split()[0],
        "CPU threads: "+str(os.cpu_count()),
        "Current task and settings\n"+json_text({k:v for k,v in snapshot.items() if k not in
            ("project","binary","logs","events","tools","activity")}),
        "Recent task history\n"+json_text(snapshot.get("events",[])),
        "Tool inventory\n"+json_text(snapshot.get("tools",{}))]
    try:
        sections.append("Original game identity\n"+json_text(game_info(binary)))
    except OSError as e:
        sections.append("Game identity unavailable: "+str(e))
    runtime_checks={}
    for key in ("runtime","android_runtime"):
        if options.get(key):
            root=Path(options[key])
            runtime_checks[key]={"directory_exists":root.is_dir(),
                "cmake":(root/"CMakeLists.txt").is_file(),
                "gradle_wrapper":(root/"gradlew.bat").is_file() or (root/"android"/"gradlew.bat").is_file()}
    sections.append("Runtime availability\n"+json_text(runtime_checks))
    if project and project.is_dir():
        try:
            disk=shutil.disk_usage(project)
            sections.append("Project disk free GB: %.2f" % (disk.free/1024**3))
            sections.extend(metadata_summary(project))
        except (OSError,ValueError) as e:
            sections.append("Project metadata unavailable: "+str(e))
        candidates=[]
        for value in snapshot.get("logs",[]):
            if value:
                path=Path(value)
                if inside(path,project) and path.suffix.lower()==".log" and path.is_file():
                    candidates.append(path)
        for pattern in ("logs/*.log","analysis/*/ghidra.log","reconstruction/*/*/logs/*.log"):
            candidates.extend(recent(project.glob(pattern),2))
        seen=set()
        for path in candidates:
            if len(seen)>=6:break
            if path.resolve() in seen or not inside(path,project):continue
            seen.add(path.resolve())
            try:
                sections.append(log_summary(path))
            except OSError as e:
                sections.append("Log unavailable: "+str(e))
    activity=snapshot.get("activity","")
    if activity:
        sections.append("Recent application activity\n"+activity[-12000:])
    report=redact("\n\n".join(sections),secrets,paths)
    if len(report)>MAX_REPORT:
        report=report[:MAX_REPORT-100]+"\n\nReport truncated at diagnostic limit."
    return report+"\n"
