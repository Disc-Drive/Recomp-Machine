"""Recomp Machine desktop application. Start with pythonw app.py on Windows."""
import json
import os
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
import core
import sys
from release_panel import ReleasePanel
import dependencies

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
        self.platform = tk.StringVar(value="GBA (raw ARM)")
        self.processor = tk.StringVar(value="ARM:LE:32:v4t")
        self.base = tk.StringVar(value="08000000")
        self.status = tk.StringVar(value="Ready — create or open a project")
        self.prompt = tk.StringVar(value="Reconstruct this function as portable C. Explain assumptions in C comments.")
        self.filename = tk.StringVar(value="reconstructed.c")
        self.command = tk.StringVar(value='["clang", "-c", "source/reconstructed.c", "-o", "reconstructed.obj"]')
        self.events = queue.Queue()
        self.progress_events = queue.Queue()
        self.dependency_status = tk.StringVar(value="Checking required tools…")
        self.busy = False
        self.buttons = []
        self.project = None
        self.files = []
        self.last_log = None
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.make_ui()
        self.after(100, self.poll)
        self.refresh_dependencies()
        if "--self-test" not in sys.argv and os.name == "nt":
            self.after(350, self.first_run_dependencies)

    def close(self):
        if self.busy:
            messagebox.showinfo("Task running", "Wait for the local task to complete or time out before closing.")
            return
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
            self.btn(row, "Browse…", browse)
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
        ttk.Label(header, text="Local AI  /  Reverse engineering  /  Native porting workbench").pack(anchor="w")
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
        ttk.Label(project, text="Original game files are read-only inputs. Each analysis run gets its own folder.", wraplength=800).pack(anchor="w", pady=14)
        ttk.Label(project, text="Workflow: connect local AI → import/decompile → inspect and reconstruct functions → build and test.", wraplength=800).pack(anchor="w")
        self.field(settings, "Local API URL", self.vars["endpoint"])
        row = ttk.Frame(settings); row.pack(fill="x")
        self.btn(row, "Bionic / LM Studio :1234", lambda: self.vars["endpoint"].set("http://127.0.0.1:1234/v1"))
        self.btn(row, "Bionic :1235", lambda: self.vars["endpoint"].set("http://127.0.0.1:1235/v1"))
        self.btn(row, "Ollama", lambda: self.vars["endpoint"].set("http://127.0.0.1:11434/v1"))
        self.field(settings, "API token (optional)", self.token, secret=True)
        row = ttk.Frame(settings); row.pack(fill="x", pady=5)
        ttk.Label(row, text="Model ID", width=22).pack(side="left")
        self.model_box = ttk.Combobox(row, textvariable=self.vars["model"])
        self.model_box.pack(side="left", fill="x", expand=True)
        self.btn(row, "List models", self.list_models)
        self.btn(row, "Test inference", self.test_model)
        self.field(settings, "Max output tokens", self.vars["max_tokens"])
        self.field(settings, "API timeout (seconds)", self.vars["timeout"])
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
        ttk.Label(deps_box, text="Ghidra, Java, Clang/MinGW, CMake, Ninja, GitHub CLI and MinGit are managed locally. No administrator elevation needed.", wraplength=790).pack(anchor="w")
        ttk.Label(settings, text="Bionic: Settings → Local Model API → enable the local server. Copy its displayed URL. API token is never saved.", wraplength=800).pack(anchor="w", pady=15)
        row = ttk.Frame(analysis); row.pack(fill="x")
        ttk.Label(row, text="Import format").pack(side="left", padx=(0, 8))
        ttk.Combobox(row, textvariable=self.platform, state="readonly", values=("GBA (raw ARM)", "Auto (PE/ELF etc.)", "Custom raw"), width=24).pack(side="left", padx=8)
        self.btn(row, "Run Ghidra analysis", self.analyze)
        self.btn(row, "Refresh functions", self.refresh)
        self.field(analysis, "Custom processor ID", self.processor)
        self.field(analysis, "Custom base (hex)", self.base)
        panes = ttk.Panedwindow(analysis, orient="horizontal"); panes.pack(fill="both", expand=True)
        left, middle, right = [ttk.Frame(panes) for _ in range(3)]
        for p, weight in ((left, 1), (middle, 3), (right, 3)): panes.add(p, weight=weight)
        ttk.Label(left, text="Exported functions").pack(anchor="w")
        self.function_list = tk.Listbox(left, font=("Consolas", 9), exportselection=False)
        self.function_list.pack(fill="both", expand=True)
        self.function_list.bind("<<ListboxSelect>>", self.select_function)
        ttk.Label(middle, text="Ghidra C-like output / input context").pack(anchor="w")
        self.input = self.text(middle)
        ttk.Label(right, text="AI proposal — editable, not automatically applied").pack(anchor="w")
        self.output = self.text(right)
        self.field(analysis, "AI instruction", self.prompt)
        self.field(analysis, "Save proposal as", self.filename)
        row = ttk.Frame(analysis); row.pack(fill="x")
        self.btn(row, "Ask local AI", self.ask)
        self.btn(row, "Save new source file", self.save_code)
        ttk.Label(build, text="Run an installed compiler, CMake, or an existing static recompiler.").pack(anchor="w")
        ttk.Label(build, text="Enter a JSON argument array. Commands run in the project folder, not through an AI-controlled shell.", wraplength=850).pack(anchor="w", pady=5)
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

    def poll(self):
        last = None
        try:
            while True:
                last = self.progress_events.get_nowait()
        except queue.Empty:
            pass
        if last:
            self.status.set(last)
            self.dependency_status.set(last)
        try:
            done, result, error = self.events.get_nowait()
            self.busy = False
            for b in self.buttons: b.configure(state="normal")
            if error:
                self.note("Error: " + error)
                self.refresh_dependencies()
                messagebox.showerror("Task failed", error)
            else:
                self.guard(lambda: done(result))
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def activate(self, p, b):
        self.project = p
        self.folder.set(str(p)); self.binary.set(b)
        self.last_log = None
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
        if not 1 <= timeout <= 3600: raise ValueError("Timeout must be 1–3600 seconds.")
        return core.LocalLLM(self.vars["endpoint"].get(), self.token.get(), timeout)

    def list_models(self):
        def go():
            client = self.client()
            def done(models):
                self.model_box.configure(values=models)
                if models and self.vars["model"].get() not in models: self.vars["model"].set(models[0])
                self.note("Local API connected; %d models found." % len(models))
            self.task("Discovering models…", client.models, done)
        self.guard(go)

    def test_model(self):
        self.guard(lambda: self.ask_task("Reply with LOCAL_OK only.", lambda r: self.note("Inference response: " + r[0])))

    def ask_task(self, prompt, done):
        client, model = self.client(), self.vars["model"].get()
        limit = int(self.vars["max_tokens"].get())
        if not 1 <= limit <= 32768: raise ValueError("Output token limit must be 1–32768.")
        self.task("Running local inference…", lambda: client.chat(model, prompt, limit), done)

    def save_settings(self):
        def go():
            self.client()
            core.save_settings({k: v.get() for k,v in self.vars.items()})
            self.note("Settings saved locally (token excluded).")
        self.guard(go)

    def refresh_dependencies(self):
        state = dependencies.status()
        missing = [dependencies.SPECS[k][0] for k,v in state.items() if not v]
        self.dependency_status.set("Missing: " + ", ".join(missing) if missing else "All managed tools installed. Verify tools to check execution.")
        managed = dependencies.ghidra_root()
        existing = self.vars["ghidra"].get().strip()
        if managed and (not existing or not Path(existing).exists()):
            self.vars["ghidra"].set(managed)

    def first_run_dependencies(self):
        if self.busy or all(dependencies.status().values()):
            return
        self.tabs.select(1)
        self.install_dependencies()

    def install_dependencies(self):
        if all(dependencies.status().values()):
            self.refresh_dependencies()
            self.note("All managed tools already installed.")
            return
        if not messagebox.askyesno("Set up Recomp Machine", "Download and configure the free tools required for decompilation, native builds and updates? This is a large one-time download (allow several GB of disk space). Existing managed tools are reused."):
            return
        def done(result):
            self.refresh_dependencies()
            core.save_settings({k:v.get() for k,v in self.vars.items()})
            self.note("Dependencies installed and saved. Use Verify tools for a native compiler smoke test.")
        self.task("Downloading missing dependencies…", lambda: dependencies.install_all(self.progress_events.put), done)

    def verify_dependencies(self):
        self.task("Testing managed tools…", dependencies.verify_tools, self.note)

    def open_tools(self):
        def go():
            dependencies.BASE.mkdir(parents=True, exist_ok=True)
            os.startfile(str(dependencies.BASE))
        self.guard(go)

    def check_ghidra(self):
        self.guard(lambda: self.note("Ghidra launcher: " + core.find_ghidra(self.vars["ghidra"].get())))

    def analyze(self):
        def go():
            p = self.require_project()
            _, binary = core.open_project(p)
            args, export = core.ghidra_command(self.vars["ghidra"].get(), p, binary, self.platform.get(), self.processor.get(), self.base.get())
            log = export.parent / "ghidra.log"
            def done(rc):
                self.refresh()
                self.note("Ghidra exit %d. Log: %s" % (rc, log))
                self.note(core.tail(log))
                if not (export / "summary.txt").is_file():
                    messagebox.showwarning("No completed export", "Check Activity and Ghidra log.")
                else:
                    self.note((export / "summary.txt").read_text(encoding="utf-8"))
            self.task("Ghidra is analyzing; output: " + str(log), lambda: core.run_command(args, p, log), done)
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
        self.note("AI proposal ready. Finish reason: " + str(result[1]) + ". Review before saving.")
        self.tabs.select(2)

    def ask(self):
        def go():
            code = self.input.get("1.0", "end-1c")
            if not code.strip(): raise ValueError("Select a function or paste source first.")
            if len(code) > 60000: raise ValueError("Select a smaller code excerpt (60,000 character limit).")
            self.ask_task(self.prompt.get() + "\n\nSOURCE DATA:\n" + code, self.show_proposal)
        self.guard(go)

    def save_code(self):
        def go():
            text = self.output.get("1.0", "end-1c")
            if not text.strip(): raise ValueError("No proposal to save.")
            p = core.save_source(self.require_project(), self.filename.get().strip(), text)
            self.note("Saved " + str(p))
        self.guard(go)

    def build(self):
        def go():
            p = self.require_project()
            args = json.loads(self.command.get())
            if not isinstance(args, list) or not args or any(not isinstance(a,str) or not a for a in args):
                raise ValueError("Build arguments must be a JSON array of strings.")
            if not messagebox.askokcancel("Run local tool", "Execute this command in the project folder?\n\n" + repr(args)):
                return
            import uuid
            log = p / "logs" / ("build-" + uuid.uuid4().hex[:12] + ".log")
            self.last_log = log
            def done(rc):
                self.replace(self.build_output, core.tail(log, 50000))
                self.note("Build exit %d — %s" % (rc, log))
            self.task("Running local build tool…", lambda: core.run_command(args, p, log), done)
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
        if len(test_app.tabs.tabs()) != 6:
            raise SystemExit(3)
        test_app.destroy()
        raise SystemExit(0)
    App().mainloop()
