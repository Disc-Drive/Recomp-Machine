"""Recomp Machine desktop application. Start with pythonw app.py on Windows."""
import json
import os
from pathlib import Path
import queue
import threading
import time
import traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
import core
import sys
from release_panel import ReleasePanel
import dependencies
import appearance
import managed_process
import reconstruction
import native_backends
from live_log import LogPump
from analysis_run import analysis_options, analysis_result

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Recomp Machine | " + core.VERSION)
        self.geometry("1180x760")
        self.minsize(850, 600)
        self.style = ttk.Style(self)
        self.style.theme_use("clam")
        self.style.configure(".", font=("Segoe UI", 10))
        self.style.configure("Title.TLabel", font=("Segoe UI", 23, "bold"))
        self.settings = core.load_settings()
        self.vars = {k: tk.StringVar(value=str(v)) for k, v in self.settings.items() if k in core.DEFAULTS}
        self.token = tk.StringVar()
        self.folder = tk.StringVar()
        self.binary = tk.StringVar()
        self.platform = tk.StringVar(value="Automatic")
        self.processor = tk.StringVar(value="")
        self.base = tk.StringVar(value="")
        self.status = tk.StringVar(value="Ready")
        self.prompt = tk.StringVar(value="Reconstruct this function as portable C. Explain assumptions in C comments.")
        self.filename = tk.StringVar(value="reconstructed.c")
        self.command = tk.StringVar(value='["clang", "-c", "source/reconstructed.c", "-o", "reconstructed.obj"]')
        self.events = queue.Queue()
        self.progress_events = queue.Queue()
        self.dependency_status = tk.StringVar(value="Checking tools")
        self.busy = False
        self.buttons = []
        self.project = None
        self.files = []
        self.last_log = None
        self.analysis_reader = None
        self.analysis_cancel = None
        self.analysis_started = None
        self.batch_cancel = None
        self.batch_status = tk.StringVar(value="Ready")
        self.batch_folder = None
        self.batch_events = queue.Queue()
        self.native_profile = tk.StringVar(value="Automatic")
        self.native_tool = tk.StringVar()
        self.native_config = tk.StringVar()
        self.native_header = tk.StringVar()
        self.runtime_folder = tk.StringVar()
        self.runtime_exe = tk.StringVar()
        self.native_status = tk.StringVar(value="Ready")
        self.native_cancel = None
        self.native_reader = None
        self.analysis_stage = "Ready"
        self.analysis_progress = None
        self.analysis_log_error = None
        self.analysis_status = tk.StringVar(value="Ready")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.make_ui()
        self.apply_appearance()
        self.after(100, self.poll)
        self.after(250, self.analysis_clock)
        self.refresh_dependencies()

    def close(self):
        if self.analysis_cancel is not None:
            self.analysis_cancel.set()
        if self.batch_cancel is not None:
            self.batch_cancel.set()
        if self.analysis_reader:
            self.analysis_reader.close()
        if self.native_cancel is not None:
            self.native_cancel.set()
        if self.native_reader:
            self.native_reader.close()
        managed_process.shutdown()
        self.destroy()

    def btn(self, parent, label, func):
        b = ttk.Button(parent, text=label, command=func)
        b.pack(side="left", padx=(0, 7), pady=4)
        self.buttons.append(b)
        return b

    def field(self, parent, label, var, browse=None, secret=False):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text=label, width=22).pack(side="left")
        e = ttk.Entry(row, textvariable=var, show="*" if secret else "")
        e.pack(side="left", fill="x", expand=True)
        if browse:
            self.btn(row, "Browse", browse)
        return e

    def choose(self, var, directory=False):
        p = filedialog.askdirectory() if directory else filedialog.askopenfilename()
        if p:
            var.set(p)

    def text(self, parent):
        t = ScrolledText(parent, wrap="none", font=("Consolas", 10), undo=True)
        t.pack(fill="both", expand=True, padx=5, pady=5)
        return t

    def make_ui(self):
        header = ttk.Frame(self, padding=14)
        header.pack(fill="x")
        ttk.Label(header, text="RECOMP MACHINE", style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text="Game decompilation and recompilation").pack(anchor="w")
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=14)
        project, settings, analysis, build, logs, releases = [ttk.Frame(self.tabs, padding=12) for _ in range(6)]
        for t, label in zip((project, settings, analysis, build, logs, releases), ("Project", "Local AI & tools", "Decompile & reconstruct", "Build / recompile", "Activity", "Updates / Admin")):
            self.tabs.add(t, text=label)
        self.field(project, "Project folder", self.folder, lambda: self.choose(self.folder, True))
        self.field(project, "Original game file", self.binary, lambda: self.choose(self.binary))
        bar = ttk.Frame(project); bar.pack(fill="x")
        self.btn(bar, "Create project", self.create_project)
        self.btn(bar, "Open project", self.load_project)
        self.btn(bar, "Open in Explorer", self.explore)
        ttk.Label(project, text="Original game files are not modified.", wraplength=800).pack(anchor="w", pady=14)
        ttk.Label(project, text="Select a game and create a project to get started.", wraplength=800).pack(anchor="w")
        appearance_row = ttk.Frame(settings)
        appearance_row.pack(fill="x", pady=(0, 8))
        ttk.Label(appearance_row, text="Appearance", width=22).pack(side="left")
        selector = ttk.Combobox(appearance_row, textvariable=self.vars["appearance"],
                                state="readonly", values=("Light","Dark"), width=15)
        selector.pack(side="left")
        selector.bind("<<ComboboxSelected>>", self.change_appearance)
        self.field(settings, "Local API URL", self.vars["endpoint"])
        row = ttk.Frame(settings); row.pack(fill="x")
        self.btn(row, "Bionic / LM Studio :1234", lambda: self.vars["endpoint"].set("http://127.0.0.1:1234/v1"))
        self.btn(row, "Bionic :1235", lambda: self.vars["endpoint"].set("http://127.0.0.1:1235/v1"))
        self.btn(row, "Ollama", lambda: self.vars["endpoint"].set("http://127.0.0.1:11434/v1"))
        self.field(settings, "API token", self.token, secret=True)
        row = ttk.Frame(settings); row.pack(fill="x", pady=5)
        ttk.Label(row, text="Model ID", width=22).pack(side="left")
        self.model_box = ttk.Combobox(row, textvariable=self.vars["model"])
        self.model_box.pack(side="left", fill="x", expand=True)
        self.btn(row, "List models", self.list_models)
        self.btn(row, "Test inference", self.test_model)
        self.field(settings, "Max output tokens", self.vars["max_tokens"])
        self.field(settings, "Timeout in seconds", self.vars["timeout"])
        self.field(settings, "Ghidra folder", self.vars["ghidra"], lambda: self.choose(self.vars["ghidra"], True))
        row = ttk.Frame(settings); row.pack(fill="x")
        self.btn(row, "Check Ghidra", self.check_ghidra)
        self.btn(row, "Save settings", self.save_settings)
        deps_box = ttk.LabelFrame(settings, text="Managed dependencies", padding=8)
        deps_box.pack(fill="x", pady=8)
        ttk.Label(deps_box, textvariable=self.dependency_status, wraplength=790).pack(anchor="w")
        row = ttk.Frame(deps_box); row.pack(fill="x")
        self.btn(row, "Download missing tools", self.install_dependencies)
        self.btn(row, "Verify tools", self.verify_dependencies)
        self.btn(row, "Open tools folder", self.open_tools)
        ttk.Label(settings, text="Enable the local API in Bionic settings and enter its URL.", wraplength=800).pack(anchor="w", pady=15)
        row = ttk.Frame(analysis); row.pack(fill="x")
        ttk.Label(row, text="Import format").pack(side="left", padx=(0, 8))
        ttk.Combobox(row, textvariable=self.platform, state="readonly", values=("GBA raw ARM", "GBA loader", "Automatic", "Custom raw"), width=24).pack(side="left", padx=8)
        self.btn(row, "Run Ghidra analysis", self.analyze)
        self.btn(row, "Refresh functions", self.refresh)
        self.cancel_analysis_button = ttk.Button(row, text="Cancel", command=self.cancel_analysis, state="disabled")
        self.cancel_analysis_button.pack(side="left", padx=4)
        self.field(analysis, "Custom processor ID", self.processor)
        self.field(analysis, "Hex base address", self.base)
        options = ttk.Frame(analysis)
        options.pack(fill="x", pady=4)
        ttk.Label(options, text="Memory GB").pack(side="left")
        ttk.Entry(options, textvariable=self.vars["ghidra_heap"], width=5).pack(side="left", padx=6)
        ttk.Label(options, text="Analysis minutes").pack(side="left")
        ttk.Entry(options, textvariable=self.vars["analysis_minutes"], width=5).pack(side="left", padx=6)
        ttk.Checkbutton(options, text="Non-returning functions", variable=self.vars["full_gba_analysis"], onvalue="true", offvalue="false").pack(side="left", padx=8)
        workbench = ttk.Panedwindow(analysis, orient="vertical")
        workbench.pack(fill="both", expand=True)
        upper = ttk.Frame(workbench)
        lower = ttk.Frame(workbench)
        workbench.add(upper, weight=3)
        workbench.add(lower, weight=1)
        panes = ttk.Panedwindow(upper, orient="horizontal"); panes.pack(fill="both", expand=True)
        left, middle, right = [ttk.Frame(panes) for _ in range(3)]
        for p, weight in ((left, 1), (middle, 3), (right, 3)): panes.add(p, weight=weight)
        ttk.Label(left, text="Exported functions").pack(anchor="w")
        self.function_list = tk.Listbox(left, font=("Consolas", 9), exportselection=False)
        self.function_list.pack(fill="both", expand=True)
        self.function_list.bind("<<ListboxSelect>>", self.select_function)
        ttk.Label(middle, text="Decompiled code").pack(anchor="w")
        self.input = self.text(middle)
        ttk.Label(right, text="Reconstructed code").pack(anchor="w")
        self.output = self.text(right)
        self.field(analysis, "AI instruction", self.prompt)
        self.field(analysis, "Save proposal as", self.filename)
        row = ttk.Frame(analysis); row.pack(fill="x")
        self.btn(row, "Ask local AI", self.ask)
        self.btn(row, "Save new source file", self.save_code)
        self.btn(row, "Run reconstruction", self.run_pipeline)
        self.btn(row, "Open reconstruction", self.open_reconstruction)
        ttk.Label(analysis, textvariable=self.batch_status, wraplength=950).pack(anchor="w")
        log_header = ttk.Frame(lower)
        log_header.pack(fill="x")
        ttk.Label(log_header, text="Analysis log").pack(side="left")
        ttk.Label(log_header, textvariable=self.analysis_status).pack(side="left", padx=12)
        ttk.Button(log_header, text="Open full log", command=self.open_analysis_log).pack(side="right")
        self.analysis_log = ScrolledText(lower, height=6, wrap="none", font=("Consolas", 9), undo=False)
        self.analysis_log.pack(fill="both", expand=True, pady=(2, 4))
        self.analysis_log.configure(state="disabled")
        native = ttk.LabelFrame(build, text="Native recompilation", padding=6)
        native.pack(fill="x")
        row = ttk.Frame(native); row.pack(fill="x")
        ttk.Label(row, text="Backend", width=22).pack(side="left")
        ttk.Combobox(row, textvariable=self.native_profile, values=native_backends.PROFILES,
                     state="readonly").pack(side="left",fill="x",expand=True)
        self.field(native, "Recompiler executable", self.native_tool, lambda: self.choose(self.native_tool))
        self.field(native, "Game configuration", self.native_config, lambda: self.choose(self.native_config))
        self.field(native, "Xbox 360 context header", self.native_header, lambda: self.choose(self.native_header))
        row = ttk.Frame(native); row.pack(fill="x")
        self.btn(row, "Generate code", lambda: self.run_native("generate"))
        self.btn(row, "Verify GBA build", lambda: self.run_native("verify"))
        self.btn(row, "Play GBA build", lambda: self.run_native("play"))
        self.native_stop = ttk.Button(row, text="Cancel", command=self.cancel_native, state="disabled")
        self.native_stop.pack(side="left", padx=4)
        ttk.Label(native, textvariable=self.native_status, wraplength=950).pack(anchor="w")
        runtime = ttk.Frame(build); runtime.pack(fill="x")
        self.field(runtime, "Runtime project folder", self.runtime_folder, lambda: self.choose(self.runtime_folder, True))
        self.field(runtime, "Native game executable", self.runtime_exe, lambda: self.choose(self.runtime_exe))
        row = ttk.Frame(runtime); row.pack(fill="x")
        self.btn(row, "Build runtime", self.build_runtime)
        self.btn(row, "Launch game", self.launch_runtime)
        ttk.Label(build, text="Custom build commands").pack(anchor="w")
        ttk.Label(build, text="Enter build arguments as a JSON array.", wraplength=850).pack(anchor="w", pady=5)
        self.field(build, "Build arguments", self.command)
        row = ttk.Frame(build); row.pack(fill="x")
        self.btn(row, "Compile C object", lambda: self.command.set('["clang", "-c", "source/reconstructed.c", "-o", "reconstructed.obj"]'))
        self.btn(row, "Build C executable", lambda: self.command.set('["clang", "source/reconstructed.c", "-o", "game.exe"]'))
        self.btn(row, "CMake configure", lambda: self.command.set('["cmake", "-S", "source", "-B", "build", "-G", "Ninja", "-DCMAKE_C_COMPILER=clang", "-DCMAKE_CXX_COMPILER=clang++"]'))
        self.btn(row, "CMake build", lambda: self.command.set('["cmake", "--build", "build", "--config", "Release"]'))
        row = ttk.Frame(build); row.pack(fill="x")
        self.btn(row, "Run command", self.build)
        self.btn(row, "Send build log to AI", self.repair)
        self.build_output = self.text(build)
        self.log = self.text(logs)
        self.log.configure(state="disabled")
        self.release_panel = ReleasePanel(self, releases)
        ttk.Label(self, textvariable=self.status, padding=10).pack(fill="x")

    def apply_appearance(self):
        appearance.apply(self,self.style,self.vars["appearance"].get())

    def change_appearance(self, event=None):
        self.apply_appearance()
        settings = core.load_settings()
        settings["appearance"] = self.vars["appearance"].get()
        self.guard(lambda: core.save_settings(settings))

    def guard(self, func):
        try:
            return func()
        except Exception as e:
            self.note("Error: " + str(e))
            messagebox.showerror("Recomp Machine", str(e))

    def note(self, msg):
        self.log.configure(state="normal")
        self.log.insert("end", str(msg) + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")
        self.status.set(str(msg).splitlines()[0][:220] if str(msg) else "Ready")

    def task(self, label, work, done):
        if self.busy: return
        self.busy = True
        for b in self.buttons: b.configure(state="disabled")
        self.note(label)
        def worker():
            try:
                self.events.put((done, work(), None))
            except Exception as e:
                self.events.put((done, None, str(e)))
        threading.Thread(target=worker, daemon=True).start()

    def poll_analysis_log(self):
        reader = self.analysis_reader
        if not reader:
            return
        chunks = []
        for text, stage, progress, error in reader.take():
            if error:
                if self.analysis_log_error != error:
                    self.note("Log reader: " + error)
                self.analysis_log_error = error
                continue
            self.analysis_log_error = None
            if stage:
                self.analysis_stage = stage
            if progress is not None:
                self.analysis_progress = progress
            chunks.append(text)
        if chunks:
            widget = self.analysis_log
            follow = widget.yview()[1] >= 0.99
            widget.configure(state="normal")
            try:
                widget.insert("end", "".join(chunks))
                lines = int(widget.index("end-1c").split(".")[0])
                if lines > 3000:
                    widget.delete("1.0", str(lines - 3000 + 1) + ".0")
                if follow:
                    widget.see("end")
            finally:
                widget.configure(state="disabled")

    def analysis_clock(self):
        try:
            if self.analysis_cancel is not None and self.analysis_started is not None:
                elapsed = int(time.monotonic() - self.analysis_started)
                stage = "Cancelling" if self.analysis_cancel.is_set() else self.analysis_stage
                status = "%s | %02d:%02d" % (stage, elapsed // 60, elapsed % 60)
                if self.analysis_progress is not None:
                    status += " | Exported: %d | Failed: %d" % self.analysis_progress
                if self.analysis_log_error:
                    status += " | Log unavailable"
                self.analysis_status.set(status)
        finally:
            self.after(250, self.analysis_clock)

    def cancel_analysis(self):
        if self.batch_cancel is not None:
            self.batch_cancel.set()
            self.cancel_analysis_button.configure(state="disabled")
            self.batch_status.set("Cancelling")
        if self.analysis_cancel is not None:
            self.analysis_cancel.set()
            self.cancel_analysis_button.configure(state="disabled")
            self.analysis_status.set("Cancelling")

    def open_analysis_log(self):
        def go():
            if not self.analysis_reader or not self.analysis_reader.path.is_file():
                raise ValueError("No analysis log available.")
            os.startfile(str(self.analysis_reader.path))
        self.guard(go)

    def poll(self):
        try:
            try:
                self.poll_analysis_log()
                self.poll_native_log()
            except Exception:
                self.analysis_log_error = "Display error"
                self.note(traceback.format_exc())
            for _ in range(50):
                try:
                    message = self.batch_events.get_nowait()
                except queue.Empty:
                    break
                self.batch_status.set(message)
            last = None
            for _ in range(100):
                try:
                    last = self.progress_events.get_nowait()
                except queue.Empty:
                    break
            if last:
                self.status.set(last)
                self.dependency_status.set(last)
            try:
                done, result, error = self.events.get_nowait()
            except queue.Empty:
                return
            self.busy = False
            for button in self.buttons:
                button.configure(state="normal")
            if error:
                if self.native_cancel is not None:
                    self.native_cancel = None
                    if self.native_reader:
                        self.native_reader.finish()
                    self.native_stop.configure(state="disabled")
                    self.native_status.set("Task failed. See Activity.")
                if self.batch_cancel is not None:
                    self.batch_cancel = None
                    self.batch_status.set("Reconstruction stopped. See Activity.")
                    self.cancel_analysis_button.configure(state="disabled")
                if self.analysis_cancel is not None:
                    self.analysis_reader.finish()
                    self.analysis_cancel = None
                    self.cancel_analysis_button.configure(state="disabled")
                    self.analysis_status.set("Analysis failed")
                self.note("Error: " + error)
                self.refresh_dependencies()
                messagebox.showerror("Task failed", error)
            else:
                self.guard(lambda: done(result))
        finally:
            self.after(100, self.poll)

    def activate(self, p, b):
        self.project = p
        self.folder.set(str(p)); self.binary.set(b)
        self.last_log = None
        if self.analysis_reader:
            self.analysis_reader.close()
        self.analysis_reader = None
        self.analysis_stage = "Ready"
        self.analysis_progress = None
        self.analysis_log_error = None
        self.analysis_status.set("Ready")
        self.batch_status.set("Ready")
        self.batch_folder = None
        self.native_profile.set("Automatic")
        self.native_config.set("")
        self.native_header.set("")
        self.native_tool.set("")
        self.runtime_folder.set("")
        self.runtime_exe.set("")
        self.native_status.set("Ready")
        if self.native_reader:
            self.native_reader.close()
            self.native_reader = None
        self.analysis_log.configure(state="normal")
        self.analysis_log.delete("1.0","end")
        self.analysis_log.configure(state="disabled")
        self.replace(self.input, ""); self.replace(self.output, ""); self.replace(self.build_output, "")
        self.refresh()
        self.note("Project: " + str(p))

    def create_project(self):
        def go():
            p = core.new_project(self.folder.get(), self.binary.get())
            self.activate(p, str(Path(self.binary.get()).resolve()))
        self.guard(go)

    def load_project(self):
        self.guard(lambda: self.activate(*core.open_project(self.folder.get())))

    def require_project(self):
        if self.project is None: raise ValueError("Create or open a project first.")
        return self.project

    def explore(self):
        self.guard(lambda: os.startfile(str(self.require_project())))

    def client(self):
        timeout = int(self.vars["timeout"].get())
        if not 1 <= timeout <= 3600: raise ValueError("Enter a timeout from 1 to 3600 seconds.")
        return core.LocalLLM(self.vars["endpoint"].get(), self.token.get(), timeout)

    def list_models(self):
        def go():
            client = self.client()
            def done(models):
                self.model_box.configure(values=models)
                if models and self.vars["model"].get() not in models: self.vars["model"].set(models[0])
                self.note("Connected. Models found: %d" % len(models))
            self.task("Finding models", client.models, done)
        self.guard(go)

    def test_model(self):
        self.guard(lambda: self.ask_task("Reply with LOCAL_OK only.", lambda r: self.note("Inference response: " + r[0])))

    def ask_task(self, prompt, done):
        client, model = self.client(), self.vars["model"].get()
        limit = int(self.vars["max_tokens"].get())
        if not 1 <= limit <= 32768: raise ValueError("Enter a token limit from 1 to 32768.")
        self.task("Running local AI", lambda: client.chat(model, prompt, limit), done)

    def save_settings(self):
        def go():
            self.client()
            core.save_settings({k: v.get() for k,v in self.vars.items()})
            self.note("Settings saved")
        self.guard(go)

    def refresh_dependencies(self):
        state = dependencies.status()
        missing = [dependencies.SPECS[k][0] for k,v in state.items() if not v and k in dependencies.RUNTIME]
        self.dependency_status.set("Missing: " + ", ".join(missing) if missing else "All tools installed")
        managed = dependencies.ghidra_root()
        existing = self.vars["ghidra"].get().strip()
        if managed and (not existing or not Path(existing).exists()):
            self.vars["ghidra"].set(managed)

    def with_dependencies(self, keys, action):
        if self.busy:
            return
        keys = tuple(dict.fromkeys(keys))
        if not keys:
            return action()
        names = ", ".join(dependencies.SPECS[k][0] for k in keys)
        if not messagebox.askyesno("Missing tools", "Download " + names + "?"):
            return
        self.download_dependencies(keys, action)

    def download_dependencies(self, keys, action=None):
        def done(result):
            self.refresh_dependencies()
            settings = core.load_settings()
            settings["ghidra"] = self.vars["ghidra"].get()
            core.save_settings(settings)
            self.note("Tools installed")
            if action:
                action()
        self.task("Downloading tools", lambda: dependencies.install_all(self.progress_events.put, keys=keys), done)

    def install_dependencies(self):
        if self.busy:
            return
        keys = tuple(k for k,v in dependencies.status().items() if not v and k in dependencies.RUNTIME)
        if not keys:
            self.refresh_dependencies()
            self.note("All tools installed")
            return
        self.with_dependencies(keys, lambda: None)

    def verify_dependencies(self):
        keys = tuple(k for k,v in dependencies.status().items() if not v and k in dependencies.RUNTIME)
        self.with_dependencies(keys, lambda: self.task("Testing tools", dependencies.verify_tools, self.note))

    def open_tools(self):
        def go():
            dependencies.BASE.mkdir(parents=True, exist_ok=True)
            os.startfile(str(dependencies.BASE))
        self.guard(go)

    def check_ghidra(self):
        path = self.vars["ghidra"].get()
        self.guard(lambda: self.with_dependencies(core.missing_ghidra_tools(path),
            lambda: self.task("Checking Ghidra", lambda: core.check_ghidra(path), self.note)))

    def analyze(self):
        def go():
            p = self.require_project()
            _, binary = core.open_project(p)
            if not Path(binary).is_file():
                raise ValueError("Original binary is missing.")
            path = self.vars["ghidra"].get()
            self.with_dependencies(core.missing_ghidra_tools(path), lambda: self.start_analysis(p, binary, path))
        self.guard(go)

    def start_analysis(self, p, binary, path, next_step=None):
        def go():
            heap, minutes = analysis_options(self.vars["ghidra_heap"].get(), self.vars["analysis_minutes"].get())
            full = self.vars["full_gba_analysis"].get() == "true"
            args, export = core.ghidra_command(path, p, binary, self.platform.get(), self.processor.get(),
                                               self.base.get(), minutes=minutes, full=full)
            log = export.parent / "ghidra.log"
            settings = core.load_settings()
            for key in ("ghidra_heap", "analysis_minutes", "full_gba_analysis"):
                settings[key] = self.vars[key].get()
            core.save_settings(settings)
            cancel = threading.Event()
            self.analysis_cancel = cancel
            self.analysis_started = time.monotonic()
            if self.analysis_reader:
                self.analysis_reader.close()
            self.analysis_reader = LogPump(log)
            self.analysis_stage = "Starting Ghidra"
            self.analysis_progress = None
            self.analysis_log_error = None
            self.analysis_status.set("Starting Ghidra")
            self.analysis_log.configure(state="normal")
            self.analysis_log.delete("1.0","end")
            self.analysis_log.insert("end","Starting Ghidra\n")
            self.analysis_log.configure(state="disabled")
            self.cancel_analysis_button.configure(state="normal")
            def done(rc):
                self.analysis_reader.finish()
                self.analysis_cancel = None
                self.cancel_analysis_button.configure(state="disabled")
                self.refresh()
                state, exported, failed = analysis_result(export, log, rc)
                elapsed = int(time.monotonic() - self.analysis_started)
                self.analysis_status.set("%s | %02d:%02d | Exported: %d | Failed: %d" % (state, elapsed//60, elapsed%60, exported, failed))
                self.note(self.analysis_status.get())
                if log.is_file():
                    self.note("Log: " + str(log))
                    self.note(core.tail(log))
                if state in ("Complete", "Complete with failed exports", "Partial analysis") and exported and next_step:
                    next_step(export)
                if state == "Analysis failed":
                    error = core.ghidra_error(log, rc) if rc and log.is_file() else "Ghidra did not export functions. See Activity."
                    messagebox.showerror("Analysis failed", error)
            # Give the export stage its own time after the auto-analysis limit.
            self.task("Analyzing game", lambda: core.run_ghidra(args, p, log, timeout=minutes*60+3600,
                                                               cancel=cancel, heap=heap), done)
        self.guard(go)

    def run_pipeline(self):
        def go():
            project = self.require_project()
            client = self.client()
            model = self.vars["model"].get().strip()
            limit = int(self.vars["max_tokens"].get())
            if not 1 <= limit <= 32768:
                raise ValueError("Enter a token limit from 1 to 32768.")
            export = reconstruction.latest_export(project)
            path = self.vars["ghidra"].get()
            keys = list(dependencies.missing_commands(["clang"]))
            if export is None:
                keys.extend(core.missing_ghidra_tools(path))
            def start():
                if export is not None:
                    self.start_reconstruction(project, export, client, model, limit)
                else:
                    _, binary = core.open_project(project)
                    self.start_analysis(project, binary, path,
                        lambda result: self.start_reconstruction(project, result, client, model, limit))
            self.with_dependencies(keys, start)
        self.guard(go)

    def start_reconstruction(self, project, export, client, model, limit):
        cancel = threading.Event()
        self.batch_cancel = cancel
        self.batch_status.set("Starting reconstruction")
        self.cancel_analysis_button.configure(state="normal")
        def compile_one(src, obj, log, event):
            return core.run_command(["clang", "-x", "c", "-std=c17", "-c", str(src),
                                     "-o", str(obj)], project, log, timeout=90, cancel=event)
        def done(result):
            self.batch_cancel = None
            self.cancel_analysis_button.configure(state="disabled")
            self.batch_folder = Path(result["folder"])
            self.vars["model"].set(result["model"])
            label = "Cancelled" if result["cancelled"] else "Reconstruction finished"
            summary = "%s | Compiled: %d | Review: %d | Failed: %d | Total: %d" % (
                label, result["compiled"], result["review"], result["failed"], result["total"])
            self.batch_status.set(summary)
            self.note(summary + "\nOutput: " + result["folder"])
        self.task("Reconstructing " + export.parent.name,
            lambda: reconstruction.reconstruct(project, export, client, model, limit, cancel,
                                               self.batch_events.put, compile_one), done)

    def open_reconstruction(self):
        def go():
            p = self.batch_folder or self.require_project()/"reconstruction"
            if not p.is_dir():
                raise ValueError("No reconstruction output available.")
            os.startfile(str(p))
        self.guard(go)

    def refresh(self):
        self.function_list.delete(0, "end")
        self.files = []
        if self.project:
            self.files = sorted((self.project / "analysis").glob("*/functions/*.c"))
            for f in self.files:
                self.function_list.insert("end", f.parent.parent.name + " / " + f.name)

    def select_function(self, event=None):
        if self.busy: return
        sel = self.function_list.curselection()
        if sel:
            f = self.files[sel[0]]
            self.guard(lambda: self.replace(self.input, f.read_text(encoding="utf-8", errors="replace")))
            self.filename.set(f.name)

    @staticmethod
    def replace(widget, content):
        widget.delete("1.0", "end")
        widget.insert("1.0", content)

    def show_proposal(self, result):
        self.replace(self.output, core.code_only(result[0]))
        self.note("AI response ready. Status: " + str(result[1]) + "")
        self.tabs.select(2)

    def ask(self):
        def go():
            code = self.input.get("1.0", "end-1c")
            if not code.strip(): raise ValueError("Select a function or paste source first.")
            if len(code) > 60000: raise ValueError("Select no more than 60,000 characters.")
            self.ask_task(self.prompt.get() + "\n\nSOURCE DATA:\n" + code, self.show_proposal)
        self.guard(go)

    def save_code(self):
        def go():
            text = self.output.get("1.0", "end-1c")
            if not text.strip(): raise ValueError("No proposal to save.")
            p = core.save_source(self.require_project(), self.filename.get().strip(), text)
            self.note("Saved " + str(p))
        self.guard(go)

    def poll_native_log(self):
        if not self.native_reader:
            return
        for chunk, stage, progress, error in self.native_reader.take(2):
            if error:
                self.native_status.set("Log unavailable")
            elif chunk:
                self.build_output.insert("end", chunk)
                lines = int(self.build_output.index("end-1c").split(".")[0])
                if lines > 3000:
                    self.build_output.delete("1.0", str(lines - 3000 + 1) + ".0")
                self.build_output.see("end")

    def cancel_native(self):
        if self.native_cancel is not None:
            self.native_cancel.set()
            self.native_stop.configure(state="disabled")
            self.native_status.set("Cancelling")

    def native_task(self, label, work):
        import uuid
        project = self.require_project()
        cancel = threading.Event()
        self.native_cancel = cancel
        log = project/"logs"/("native-"+uuid.uuid4().hex[:12]+".log")
        self.last_log = log
        if self.native_reader:
            self.native_reader.close()
        self.native_reader = LogPump(log)
        self.replace(self.build_output, "")
        self.native_status.set(label)
        self.native_stop.configure(state="normal")
        def done(result):
            rc, folder = result
            self.native_cancel = None
            self.native_stop.configure(state="disabled")
            self.native_reader.finish()
            label = "Cancelled" if cancel.is_set() else "Finished" if rc == 0 else "Failed"
            self.native_status.set(label)
            self.note(label + " | Exit code: " + str(rc) + "\nOutput: " + folder)
        self.task(label, lambda: work(cancel, log), done)

    def run_native(self, action):
        def go():
            project = self.require_project()
            _, binary = core.open_project(project)
            profile = self.native_profile.get()
            if profile == "Automatic":
                profile = native_backends.detect(binary)
            if profile == "Custom":
                raise ValueError("Choose a backend or use a custom build command.")
            if action != "generate" and profile != native_backends.PROFILES[1]:
                raise ValueError("Use Build runtime and Launch game for this backend.")
            chosen = self.native_tool.get().strip()
            config = self.native_config.get().strip()
            header = self.native_header.get().strip()
            if profile != native_backends.PROFILES[1]:
                native_backends.existing_file(config, "game configuration TOML")
                if profile == native_backends.PROFILES[4]:
                    native_backends.existing_file(header, "ppc_context.h")
            keys = list(native_backends.missing(profile, chosen))
            if profile == native_backends.PROFILES[1]:
                keys.extend(dependencies.missing_commands(["clang"]))
            self.with_dependencies(keys, lambda: self.native_task("Running " + profile,
                lambda cancel, log: native_backends.run(profile, action, project, binary, chosen,
                                                        config, header, cancel, log)))
        self.guard(go)

    def build_runtime(self):
        def go():
            if not self.runtime_folder.get().strip():
                raise ValueError("Select a runtime project folder.")
            root = Path(self.runtime_folder.get()).resolve()
            if not (root/"CMakeLists.txt").is_file():
                raise ValueError("Select a CMake runtime project.")
            build = root/"build-recomp-machine"
            def work(cancel, log):
                rc = core.run_command(["cmake","-S",str(root),"-B",str(build),"-G","Ninja",
                    "-DCMAKE_BUILD_TYPE=Release","-DCMAKE_C_COMPILER=clang",
                    "-DCMAKE_CXX_COMPILER=clang++"],root,log,timeout=7200,cancel=cancel)
                if not rc and not cancel.is_set():
                    rc = core.run_command(["cmake","--build",str(build),"--parallel"],root,
                        log,timeout=7200,cancel=cancel,append=True)
                return rc,str(build)
            self.with_dependencies(dependencies.missing_commands(["cmake","ninja","clang"]),
                lambda: self.native_task("Building runtime",work))
        self.guard(go)

    def launch_runtime(self):
        def go():
            executable = native_backends.existing_file(self.runtime_exe.get(), "native game executable")
            self.native_task("Running game",lambda cancel,log: (
                core.run_command([str(executable)],executable.parent,log,timeout=86400,cancel=cancel),
                str(executable.parent)))
        self.guard(go)

    def build(self):
        def go():
            p = self.require_project()
            args = json.loads(self.command.get())
            if not isinstance(args, list) or not args or any(not isinstance(a,str) or not a for a in args):
                raise ValueError("Build arguments must be a JSON array of strings.")
            self.with_dependencies(dependencies.missing_commands(dependencies.build_commands(args)),
                                   lambda: self.start_build(p, args))
        self.guard(go)

    def start_build(self, p, args):
        def go():
            if not messagebox.askokcancel("Run local tool", "Run this command?\n\n" + repr(args)):
                return
            import uuid
            log = p / "logs" / ("build-" + uuid.uuid4().hex[:12] + ".log")
            self.last_log = log
            if self.native_reader:
                self.native_reader.close()
                self.native_reader = None
            def done(rc):
                self.replace(self.build_output, core.tail(log, 50000))
                self.note("Build exit code: %d. Log: %s" % (rc, log))
            self.task("Building", lambda: core.run_command(args, p, log), done)
        self.guard(go)

    def repair(self):
        def go():
            if not self.last_log or not self.last_log.exists(): raise ValueError("Run a build first.")
            code = self.output.get("1.0", "end-1c") or self.input.get("1.0", "end-1c")
            if not code.strip(): raise ValueError("Provide the relevant source in the reconstruction tab.")
            if len(code) > 60000: raise ValueError("Source excerpt is too long.")
            self.ask_task("Fix the following C/C++ source based on these compiler diagnostics. Return revised code, with assumptions as comments. Do not remove functionality merely to silence errors.\n\nSOURCE:\n" + code + "\n\nBUILD LOG:\n" + core.tail(self.last_log), self.show_proposal)
        self.guard(go)

if __name__ == "__main__":
    if "--self-test" in sys.argv:
        if not all((core.ROOT / "ghidra_scripts" / name).is_file() for name in ("ExportFunctions.java", "SeedGba.java")):
            raise SystemExit(2)
        test_app = App()
        test_app.withdraw()
        test_app.update_idletasks()
        for mode in ("Dark","Light"):
            test_app.vars["appearance"].set(mode)
            test_app.apply_appearance()
            test_app.update_idletasks()
        if len(test_app.tabs.tabs()) != 6:
            raise SystemExit(3)
        test_app.destroy()
        raise SystemExit(0)
    App().mainloop()
