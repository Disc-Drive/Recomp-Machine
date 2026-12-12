"""Analysis settings and final results."""
from pathlib import Path

CANCELLED = -10001
PROCESS_TIMEOUT = -10002

def analysis_options(heap, minutes):
    try:
        heap, minutes = int(heap), int(minutes)
    except (TypeError, ValueError):
        raise ValueError("Enter whole numbers for memory and analysis time.") from None
    if not 1 <= heap <= 64:
        raise ValueError("Enter memory from 1 to 64 GB.")
    if not 1 <= minutes <= 180:
        raise ValueError("Enter analysis time from 1 to 180 minutes.")
    return heap, minutes

def analysis_result(export, log, rc):
    export = Path(export)
    summary = export / "summary.txt"
    values = {}
    if summary.is_file():
        values = dict(line.split(": ", 1) for line in summary.read_text(encoding="utf-8").splitlines() if ": " in line)
    timed_out = values.get("Analysis timed out") == "true"
    if not timed_out and Path(log).is_file():
        with Path(log).open(encoding="utf-8", errors="replace") as stream:
            timed_out = any("REPORT: Analysis timed out" in line for line in stream)
    exported = int(values.get("Exported", sum(1 for _ in export.glob("*.c"))))
    failed = int(values.get("Failed", 0))
    if rc == CANCELLED or values.get("Cancelled") == "true":
        state = "Cancelled"
    elif rc == PROCESS_TIMEOUT:
        state = "Process timed out"
    elif rc or not summary.is_file():
        state = "Analysis failed"
    elif timed_out:
        state = "Partial analysis"
    elif failed:
        state = "Complete with failed exports"
    elif not exported:
        state = "No functions exported"
    else:
        state = "Complete"
    return state, exported, failed
