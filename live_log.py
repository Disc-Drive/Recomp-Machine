"""Incremental log reader. The full tool output remains on disk."""
import codecs
import re
import queue
import threading
import time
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


class LogPump:
    """Read a growing log off the Tk thread. Only immutable snapshots cross threads."""
    def __init__(self, path, reader_factory=LiveLog):
        self.path = Path(path)
        self.reader = reader_factory(path)
        self.messages = queue.Queue(maxsize=32)
        self.finished = threading.Event()
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def finish(self):
        self.finished.set()

    def close(self):
        self.stop_event.set()

    def _send(self, item):
        while not self.stop_event.is_set():
            try:
                self.messages.put(item, timeout=0.1)
                return
            except queue.Full:
                continue

    def _run(self):
        last_error = None
        while not self.stop_event.is_set():
            self.reader.finished = self.finished.is_set()
            try:
                chunk = self.reader.read()
            except OSError as error:
                if str(error) != last_error:
                    last_error = str(error)
                    self._send(("", None, None, last_error))
                self.stop_event.wait(0.25)
                continue
            except Exception as error:
                self._send(("", None, None, str(error)))
                return
            last_error = None
            if chunk:
                self._send((chunk, self.reader.stage, self.reader.progress, None))
            if self.reader.drained:
                return
            if not chunk:
                self.stop_event.wait(0.1)

    def take(self, limit=4):
        """Return a bounded batch without waiting on the filesystem or the worker."""
        items = []
        for _ in range(limit):
            try:
                items.append(self.messages.get_nowait())
            except queue.Empty:
                break
        return items
