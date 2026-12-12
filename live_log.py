"""Incremental log reader. The full tool output remains on disk."""
import codecs
import re
from pathlib import Path

PROGRESS = re.compile(r"Export progress: (\d+) exported, (\d+) failed")

class LiveLog:
    def __init__(self, path):
        self.path = Path(path)
        self.offset = 0
        self.decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.pending = ""
        self.progress = None
        self.stage = "Starting Ghidra"
        self.finished = False
        self.drained = False

    def read(self, limit=65536):
        if self.drained:
            return ""
        try:
            with self.path.open("rb") as f:
                f.seek(self.offset)
                data = f.read(limit)
        except FileNotFoundError:
            data = b""
        self.offset += len(data)
        final = self.finished and len(data) < limit
        text = self.decoder.decode(data, final=final)
        combined = self.pending + text
        for match in PROGRESS.finditer(combined):
            self.progress = tuple(map(int, match.groups()))
        if "ANALYZING all memory and code" in combined:
            self.stage = "Analyzing code"
        if "REPORT: Execute script: ExportFunctions.java" in combined or PROGRESS.search(combined):
            self.stage = "Exporting functions"
        if "REPORT: Save succeeded" in combined:
            self.stage = "Saving analysis"
        self.pending = combined.rsplit("\n", 1)[-1][-512:]
        self.drained = final
        return text
