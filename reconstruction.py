"""Resumable per-function reconstruction and compilation checks."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import core
from analysis_run import analysis_result

SCHEMA = 1
MAX_INPUT = 60000

def latest_export(project, boot_sha=None):
    runs = Path(project) / "analysis"
    candidates = [p for p in runs.glob("*/functions") if (p/"summary.txt").is_file()
                  and any(p.glob("*.c"))
                  and (not boot_sha or ((p.parent/"boot.sha256").is_file()
                       and (p.parent/"boot.sha256").read_text().strip()==boot_sha))]
    return max(candidates, key=lambda p: (p/"summary.txt").stat().st_mtime_ns, default=None)

def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".pending-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)

def code_response(response):
    content, reason = response
    if reason not in ("stop", "unknown"):
        raise ValueError("Model output incomplete: " + str(reason))
    code = core.code_only(content).strip()
    if not code or "\x60\x60\x60" in code:
        raise ValueError("Model did not return a complete C source file")
    return code + "\n"

def reconstruct(project, export, client, model, limit, cancel, notify, compiler):
    project, export = Path(project), Path(export)
    if export.parent.parent.resolve() != (project/"analysis").resolve():
        raise ValueError("Analysis output must belong to the open project")
    files = sorted(export.glob("*.c"))
    if not files:
        raise ValueError("No exported functions")
    if not model:
        models = client.models()
        if not models:
            raise ValueError("No local AI model available")
        if len(models) != 1:
            raise ValueError("Select a local AI model in Local AI & tools")
        model = models[0]
    # Isolate generated files by analysis and model configuration. Never overwrite
    # manually edited project source or the original export.
    key = hashlib.sha256(json.dumps([SCHEMA, model, limit], ensure_ascii=False).encode()).hexdigest()[:12]
    out = project/"reconstruction"/export.parent.name/key
    out.mkdir(parents=True, exist_ok=True)
    manifest = out/"results.json"
    records = {}
    if manifest.is_file():
        records = json.loads(manifest.read_text(encoding="utf-8")).get("functions", {})
    def save():
        atomic_text(manifest, json.dumps({"schema":SCHEMA, "model":model, "analysis":export.parent.name,
                    "functions":records}, indent=2)+"\n")
    def counts():
        states = [records.get(f.name,{}).get("state") for f in files]
        return states.count("compiled"), states.count("review"), states.count("failed")
    notify("Model: " + model)
    for index, f in enumerate(files, 1):
        if cancel.is_set():
            break
        src = f.read_text(encoding="utf-8",errors="replace")
        digest = hashlib.sha256(src.encode()).hexdigest()
        old = records.get(f.name,{})
        dst = out/"source"/f.name
        obj = out/"objects"/(f.stem+".o")
        log = out/"logs"/(f.stem+".log")
        if old.get("input") == digest and old.get("state") == "compiled" and dst.is_file() and obj.is_file():
            notify("Reconstruction %d/%d | Reused %s" % (index,len(files),f.name))
            continue
        notify("Reconstruction %d/%d | %s" % (index,len(files),f.name))
        record = {"input":digest,"state":"failed"}
        phase = "model"
        try:
            if len(src)>MAX_INPUT:
                raise ValueError("Function exceeds automatic input limit")
            prompt = ("Reconstruct the following single decompiled function as a standalone portable C17 "
                      "translation unit. Preserve its original logic, integer widths and side effects. "
                      "Include standard headers and declare unresolved external symbols with extern; "
                      "never fabricate implementations or return placeholders to satisfy compilation. "
                      "Document unknown memory layout and unresolved behavior in C comments. "
                      "Return only C source, no Markdown. Do not execute anything.\n\nSOURCE:\n"+src)
            candidate = code_response(client.chat(model,prompt,limit))
            if cancel.is_set():
                break
            phase = "compile"
            atomic_text(dst,candidate)
            obj.parent.mkdir(parents=True,exist_ok=True)
            obj.unlink(missing_ok=True)
            rc = compiler(dst,obj,log,cancel)
            if cancel.is_set():
                break
            if rc or not obj.is_file():
                diagnostics = core.tail(log,12000) if log.is_file() else "Compiler produced no object"
                record["state"]="review"
                record["detail"]=diagnostics[-12000:]
                if not cancel.is_set():
                    notify("Repairing compile errors: "+f.name)
                    original=dst.with_suffix(".first.c")
                    atomic_text(original,candidate)
                    repair_prompt=("Repair this C17 candidate using the compiler diagnostics. Preserve original behavior. "
                        "Never invent missing implementations or delete functionality just to compile. Return only C.\n\n"
                        "ORIGINAL DECOMPILATION:\n"+src+"\n\nCANDIDATE:\n"+candidate+"\n\nDIAGNOSTICS:\n"+diagnostics)
                    try:
                        repaired=code_response(client.chat(model,repair_prompt,limit))
                        if cancel.is_set():break
                        atomic_text(dst,repaired)
                        obj.unlink(missing_ok=True)
                        retry_log=log.with_suffix(".retry.log")
                        rc=compiler(dst,obj,retry_log,cancel)
                        if not rc and obj.is_file():
                            record["state"]="compiled"
                            record.pop("detail",None)
                            record["repaired"]=True
                        else:
                            record["detail"]=core.tail(retry_log,12000) if retry_log.is_file() else "Repair did not compile"
                    except Exception as repair_error:
                        record["detail"]=str(repair_error)[:12000]
            else:
                record["state"]="compiled"
        except Exception as exc:
            record["detail"]=str(exc)[:12000]
            # A dead model server should stop the batch, not fail every function.
            if phase == "model" and isinstance(exc, (OSError, RuntimeError)):
                records[f.name]=record
                save()
                raise
        if cancel.is_set():
            break
        records[f.name]=record
        save()
        compiled, review, failed = counts()
        notify("Compiled: %d | Review: %d | Failed: %d | Total: %d" % (compiled,review,failed,len(files)))
    save()
    compiled, review, failed = counts()
    return {"folder":str(out), "compiled":compiled,"review":review,"failed":failed,
            "total":len(files),"cancelled":cancel.is_set(),"model":model}
