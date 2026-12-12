"""Own external processes launched by the application."""
import os
import signal
import subprocess
import threading

_lock = threading.RLock()
_active = set()
_closing = threading.Event()

def spawn(args, **kwargs):
    with _lock:
        if _closing.is_set():
            raise RuntimeError("Application closing")
        if os.name != "nt":
            kwargs.setdefault("start_new_session", True)
        proc = subprocess.Popen(args, **kwargs)
        _active.add(proc)
        return proc

def release(proc):
    with _lock:
        _active.discard(proc)

def stop(proc):
    if proc.poll() is not None:
        return
    if os.name == "nt":
        killer = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "taskkill.exe")
        try:
            subprocess.run([killer, "/PID", str(proc.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=10)

def run(args, *, input=None, capture_output=False, timeout=None, check=False, **kwargs):
    if capture_output:
        if "stdout" in kwargs or "stderr" in kwargs:
            raise ValueError("capture_output conflicts with stdout or stderr")
        kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if input is not None:
        kwargs["stdin"] = subprocess.PIPE
    proc = spawn(args, **kwargs)
    try:
        with proc:
            try:
                stdout, stderr = proc.communicate(input, timeout=timeout)
            except subprocess.TimeoutExpired:
                stop(proc)
                raise
            except BaseException:
                stop(proc)
                raise
        result = subprocess.CompletedProcess(args, proc.returncode, stdout, stderr)
        if check:
            result.check_returncode()
        return result
    finally:
        release(proc)

def shutdown():
    """Close the window without waiting for active commands."""
    _closing.set()
    def cleanup():
        with _lock:
            active = tuple(_active)
        for proc in active:
            try:
                stop(proc)
            except (OSError, subprocess.SubprocessError):
                pass
            finally:
                release(proc)
    threading.Thread(target=cleanup, name="Process cleanup", daemon=False).start()
