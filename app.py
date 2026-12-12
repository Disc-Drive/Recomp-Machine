"""Recomp Machine desktop application. Start with pythonw app.py on Windows."""
import startup
if __name__ == "__main__":
    import sys
    startup.begin()
    sys.excepthook = startup.failure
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
import workflow
import diagnostics
from output_dialog import OutputDialog
import android_build
import ps2_android
import compatibility
import live_repair
import webbrowser
from live_log import LogPump
from analysis_run import analysis_options, analysis_result

if __name__ == "__main__":
    startup.stage("Application modules loaded")

class App(tk.Tk):
    def __init__(self):
        startup.stage("Opening window")
        super().__init__()
        self.title("Recomp Machine | " + core.VERSION)
        self.geometry("1200x800")
        self.minsize(960, 680)
        self.style = ttk.Style(self)
        self.style.theme_use("clam")
        self.style.configure(".", font=("Segoe UI", 10))
        self.style.configure("Title.TLabel", font=("Segoe UI", 23, "bold"))
        startup.stage("Loading settings")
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
        self.target = tk.StringVar(value="Windows")
        self.android_runtime = tk.StringVar()
        self.generate_first = tk.StringVar(value="false")
        self.project_title = tk.StringVar(value="No project open")
        self.plan_hint = tk.StringVar(value="Create or open a project to begin")
        self.artifact_status = tk.StringVar(value="No build yet")
        self.workflow_events = queue.Queue()
        self.build_report = None
        self.current_task = tk.StringVar(value="Ready")
        self.task_started = None
        self.task_label = "Ready"
        self.diagnostic_events = []
        self.output_dialog = None
        self.diagnostic_task = False
        self.native_cancel = None
        self.native_reader = None
        self.analysis_stage = "Ready"
        self.analysis_progress = None
        self.analysis_log_error = None
        self.analysis_status = tk.StringVar(value="Ready")
        self.protocol("WM_DELETE_WINDOW", self.close)
        startup.stage("Creating workspace")
        self.make_ui()
        for variable in self.workflow_vars().values():
            variable.trace_add("write", self.update_plan)
        self.binary.trace_add("write", self.update_plan)
        startup.stage("Applying appearance")
        self.apply_appearance()
        self.after(100, self.poll)
        self.after(250, self.analysis_clock)
        self.dependency_events = queue.Queue()
        self.after(100, self.poll_startup_dependencies)
        self.after(150, self.startup_dependencies)
        self.after_idle(startup.ready)

    def report_callback_exception(self, exc_type, exc, tb):
        startup.failure(exc_type, exc, tb)
        try:
            self.note("Error: " + str(exc))
        except Exception:
            pass

    def startup_dependencies(self):
        def work():
            try:
                self.dependency_events.put((dependencies.status(), dependencies.ghidra_root(), None))
            except Exception as error:
                self.dependency_events.put((None, None, str(error)))
        threading.Thread(target=work, daemon=True, name="Tool detection").start()

    def poll_startup_dependencies(self):
        try:
            state, managed, error = self.dependency_events.get_nowait()
        except queue.Empty:
            self.after(100, self.poll_startup_dependencies)
            return
        if self.busy:
            return
        if error:
            self.dependency_status.set("Tool check unavailable")
            startup.stage("Tool detection: " + error)
        else:
            self.show_dependency_status(state, managed)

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
        if self.project:
            try:
                self.save_project_setup()
            except OSError:
                pass
        managed_process.shutdown()
        self.destroy()

    def btn(self, parent, label, func, primary=False):
        b = ttk.Button(parent, text=label, command=func, style="Primary.TButton" if primary else "TButton")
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

    def text(self, parent, undo=True):
        t = ScrolledText(parent, wrap="none", font=("Consolas", 10), undo=undo)
        t.pack(fill="both", expand=True, padx=5, pady=5)
        return t

    def make_ui(self):
        header = ttk.Frame(self, padding=(18,12,18,8))
        header.pack(fill="x")
        ttk.Label(header, text="Recomp Machine", style="Title.TLabel").pack(side="left")
        ttk.Label(header, textvariable=self.project_title, style="Muted.TLabel").pack(side="right")
        body = ttk.Frame(self, padding=(12,0,12,0)); body.pack(fill="both", expand=True)
        nav = ttk.Frame(body, padding=(0,8,12,8)); nav.pack(side="left",fill="y")
        self.tabs = ttk.Notebook(body, style="Workspace.TNotebook")
        self.tabs.pack(side="left",fill="both",expand=True)
        project, build, analysis, settings_page, logs, releases = [ttk.Frame(self.tabs,padding=14) for _ in range(6)]
        self.project_page, self.build_page, self.analysis_page = project, build, analysis
        self.settings_page, self.activity_page = settings_page, logs
        self.nav_buttons=[]
        for page, label in zip((project,build,analysis,settings_page,logs,releases),
                               ("Project","Build","Analysis","Settings","Activity","Updates")):
            self.tabs.add(page,text=label)
            b=ttk.Button(nav,text=label,width=14,style="Nav.TButton",
                         command=lambda p=page:self.tabs.select(p))
            b.pack(fill="x",pady=3)
            self.nav_buttons.append(b)
        self.tabs.bind("<<NotebookTabChanged>>", self.sync_nav)
        ttk.Label(project,text="Project",style="Heading.TLabel").pack(anchor="w")
        game = ttk.LabelFrame(project,text="1  Game",padding=10); game.pack(fill="x",pady=(10,8))
        self.field(game,"Original game file",self.binary,lambda:self.choose(self.binary))
        self.field(game,"Project folder",self.folder,lambda:self.choose(self.folder,True))
        row=ttk.Frame(game); row.pack(fill="x")
        self.btn(row,"Create project",self.create_project)
        self.btn(row,"Open project",self.load_project)
        self.btn(row,"Open folder",self.explore)
        self.btn(row,"Find existing projects",self.find_projects)
        target = ttk.LabelFrame(project,text="2  Build target",padding=10); target.pack(fill="x",pady=8)
        row=ttk.Frame(target); row.pack(fill="x",pady=4)
        ttk.Label(row,text="Destination",width=22).pack(side="left")
        ttk.Combobox(row,textvariable=self.target,values=workflow.TARGETS,state="readonly",width=24).pack(side="left")
        self.field(target,"Runtime project",self.runtime_folder,lambda:self.choose(self.runtime_folder,True))
        ttk.Label(target,textvariable=self.plan_hint,wraplength=780,style="Muted.TLabel").pack(anchor="w",pady=(5,0))
        row=ttk.Frame(target); row.pack(fill="x")
        ttk.Button(row,text="Build setup",command=lambda:self.tabs.select(build)).pack(side="left",pady=4)
        result=ttk.LabelFrame(project,text="3  Build and test",padding=10); result.pack(fill="x",pady=8)
        row=ttk.Frame(result); row.pack(fill="x")
        self.btn(row,"Start build",self.start_workflow,primary=True)
        self.btn(row,"Play Windows",lambda:self.play_output("Windows"))
        self.btn(row,"Install Android",lambda:self.play_output("Android"))
        self.btn(row,"Open output",self.open_artifacts)
        ttk.Button(row,text="View build log",command=self.view_build_log).pack(side="left",padx=6)
        row=ttk.Frame(result)
        row.pack(fill="x",pady=(2,0))
        self.btn(row,"Output report",self.show_output_report)
        self.btn(row,"PS2 instruction report",self.instruction_report)
        self.btn(row,"Export PS2 game folder",self.export_ps2)
        row=ttk.Frame(result)
        row.pack(fill="x")
        self.btn(row,"Live Android",self.live_android)
        self.btn(row,"Compatibility history",self.compatibility_history)
        ttk.Label(result,textvariable=self.native_status,style="Heading.TLabel",wraplength=780).pack(anchor="w",pady=(8,2))
        ttk.Label(result,textvariable=self.artifact_status,wraplength=780).pack(anchor="w")
        self.workflow_bar=ttk.Progressbar(result,mode="indeterminate")
        self.workflow_bar.pack(fill="x",pady=(10,4))

        settings_tabs=ttk.Notebook(settings_page); settings_tabs.pack(fill="both",expand=True)
        ai_settings,tool_settings,android_settings=[ttk.Frame(settings_tabs,padding=10) for _ in range(3)]
        for page,label in zip((ai_settings,tool_settings,android_settings),("Local AI","Tools","Android")):
            settings_tabs.add(page,text=label)
        appearance_row = ttk.Frame(ai_settings)
        appearance_row.pack(fill="x", pady=(0, 8))
        ttk.Label(appearance_row, text="Appearance", width=22).pack(side="left")
        selector = ttk.Combobox(appearance_row, textvariable=self.vars["appearance"],
                                state="readonly", values=("Light","Dark"), width=15)
        selector.pack(side="left")
        selector.bind("<<ComboboxSelected>>", self.change_appearance)
        self.field(ai_settings, "Local API URL", self.vars["endpoint"])
        row = ttk.Frame(ai_settings); row.pack(fill="x")
        self.btn(row, "Bionic / LM Studio :1234", lambda: self.vars["endpoint"].set("http://127.0.0.1:1234/v1"))
        self.btn(row, "Bionic :1235", lambda: self.vars["endpoint"].set("http://127.0.0.1:1235/v1"))
        self.btn(row, "Ollama", lambda: self.vars["endpoint"].set("http://127.0.0.1:11434/v1"))
        self.field(ai_settings, "API token", self.token, secret=True)
        row = ttk.Frame(ai_settings); row.pack(fill="x", pady=5)
        ttk.Label(row, text="Model ID", width=22).pack(side="left")
        self.model_box = ttk.Combobox(row, textvariable=self.vars["model"])
        self.model_box.pack(side="left", fill="x", expand=True)
        self.btn(row, "List models", self.list_models)
        self.btn(row, "Test inference", self.test_model)
        self.field(ai_settings, "Max output tokens", self.vars["max_tokens"])
        self.field(ai_settings, "Timeout in seconds", self.vars["timeout"])
        ttk.Checkbutton(ai_settings, text="Review PS2 instructions with AI before building",
            variable=self.vars["ps2_review"], onvalue="true", offvalue="false").pack(anchor="w")
        self.field(tool_settings, "Ghidra folder", self.vars["ghidra"], lambda: self.choose(self.vars["ghidra"], True))
        row = ttk.Frame(tool_settings); row.pack(fill="x")
        self.btn(row, "Check Ghidra", self.check_ghidra)
        deps_box = ttk.LabelFrame(tool_settings, text="Managed dependencies", padding=8)
        deps_box.pack(fill="x", pady=8)
        ttk.Label(deps_box, textvariable=self.dependency_status, wraplength=790).pack(anchor="w")
        row = ttk.Frame(deps_box); row.pack(fill="x")
        self.btn(row, "Download missing tools", self.install_dependencies)
        self.btn(row, "Verify tools", self.verify_dependencies)
        self.btn(row, "Open tools folder", self.open_tools)
        ttk.Label(ai_settings, text="Enable the local API in Bionic and select your model.", wraplength=800).pack(anchor="w", pady=8)
        self.field(android_settings,"Android SDK",self.vars["android_sdk"],lambda:self.choose(self.vars["android_sdk"],True))
        self.field(android_settings,"Gradle JDK",self.vars["android_java"],lambda:self.choose(self.vars["android_java"],True))
        ttk.Label(android_settings,text="Leave these blank to detect installed tools. Use the JDK required by your runtime project.",wraplength=750).pack(anchor="w",pady=8)
        row=ttk.Frame(android_settings); row.pack(fill="x")
        self.btn(row,"Check Android setup",self.check_android)
        self.btn(row,"Set up Android tools",self.setup_android)
        self.btn(row,"Review licenses",self.review_android_licenses)
        ttk.Button(row,text="SDK setup guide",command=lambda:webbrowser.open("https://developer.android.com/studio/projects/install-ndk")).pack(side="left",padx=6)
        row=ttk.Frame(settings_page); row.pack(fill="x",pady=6)
        self.btn(row,"Save settings",self.save_settings,primary=True)
        row = ttk.Frame(analysis); row.pack(fill="x")
        ttk.Label(row, text="Import format").pack(side="left", padx=(0, 8))
        ttk.Combobox(row, textvariable=self.platform, state="readonly", values=("GBA raw ARM", "GBA loader", "Automatic", "Custom raw"), width=24).pack(side="left", padx=8)
        self.btn(row, "Run Ghidra analysis", self.analyze)
        self.btn(row, "Refresh functions", self.refresh)
        self.cancel_analysis_button = ttk.Button(row, text="Cancel", command=self.cancel_analysis, state="disabled")
        self.cancel_analysis_button.pack(side="left", padx=4)
        advanced = ttk.Frame(analysis)
        self.field(advanced, "Custom processor ID", self.processor)
        self.field(advanced, "Hex base address", self.base)
        options = ttk.Frame(advanced)
        options.pack(fill="x", pady=4)
        ttk.Label(options, text="Memory GB").pack(side="left")
        ttk.Entry(options, textvariable=self.vars["ghidra_heap"], width=5).pack(side="left", padx=6)
        ttk.Label(options, text="Analysis minutes").pack(side="left")
        ttk.Entry(options, textvariable=self.vars["analysis_minutes"], width=5).pack(side="left", padx=6)
        ttk.Checkbutton(options, text="Non-returning functions", variable=self.vars["full_gba_analysis"], onvalue="true", offvalue="false").pack(side="left", padx=8)
        def toggle_analysis_options():
            if advanced.winfo_manager():
                advanced.pack_forget()
            else:
                advanced.pack(fill="x", before=workbench)
        ttk.Button(row, text="Analysis options", command=toggle_analysis_options).pack(side="left", padx=4)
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
        self.field(advanced, "AI instruction", self.prompt)
        self.field(advanced, "Save proposal as", self.filename)
        row = ttk.Frame(analysis); row.pack(fill="x")
        self.btn(row, "Reconstruct selected", self.ask)
        self.btn(row, "Save source", self.save_code)
        self.btn(row, "Reconstruct all", self.run_pipeline)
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
        self.build_tabs=ttk.Notebook(build); self.build_tabs.pack(fill="both",expand=True)
        setup, advanced_build, build_log=[ttk.Frame(self.build_tabs,padding=10) for _ in range(3)]
        self.build_log_page=build_log
        for page,label in zip((setup,advanced_build,build_log),("Build setup","Advanced tools","Build log")):
            self.build_tabs.add(page,text=label)
        ttk.Label(setup,text="Build setup",style="Heading.TLabel").pack(anchor="w",pady=(0,8))
        row=ttk.Frame(setup); row.pack(fill="x",pady=4)
        ttk.Label(row,text="Original platform backend",width=22).pack(side="left")
        ttk.Combobox(row,textvariable=self.native_profile,values=native_backends.PROFILES,state="readonly").pack(side="left",fill="x",expand=True)
        self.field(setup,"Recompiler executable",self.native_tool,lambda:self.choose(self.native_tool))
        self.field(setup,"Game configuration",self.native_config,lambda:self.choose(self.native_config))
        self.field(setup,"Xbox 360 context header",self.native_header,lambda:self.choose(self.native_header))
        ttk.Checkbutton(setup,text="Generate code before building the runtime",variable=self.generate_first,onvalue="true",offvalue="false").pack(anchor="w",pady=6)
        self.field(setup,"Windows runtime",self.runtime_folder,lambda:self.choose(self.runtime_folder,True))
        self.field(setup,"Android runtime",self.android_runtime,lambda:self.choose(self.android_runtime,True))
        self.field(setup,"Windows game executable",self.runtime_exe,lambda:self.choose(self.runtime_exe))
        ttk.Label(setup,text="Android uses the runtime's Gradle project. Windows uses its CMake project. Leave Android runtime blank to use the same source folder.",wraplength=780,style="Muted.TLabel").pack(anchor="w",pady=6)
        row=ttk.Frame(setup); row.pack(fill="x")
        self.btn(row,"Start build",self.start_workflow,primary=True)
        self.btn(row,"Save project setup",lambda:self.guard(self.save_project_setup))
        ttk.Label(advanced_build,text="Individual tools",style="Heading.TLabel").pack(anchor="w")
        row=ttk.Frame(advanced_build); row.pack(fill="x")
        self.btn(row,"Generate code",lambda:self.run_native("generate"))
        self.btn(row,"Verify GBA build",lambda:self.run_native("verify"))
        self.btn(row,"Play GBA build",lambda:self.run_native("play"))
        row=ttk.Frame(advanced_build); row.pack(fill="x")
        self.btn(row,"Build Windows runtime",self.build_runtime)
        self.btn(row,"Launch executable",self.launch_runtime)
        ttk.Label(advanced_build,text="Custom build command").pack(anchor="w",pady=(12,2))
        self.field(advanced_build,"Arguments",self.command)
        row=ttk.Frame(advanced_build); row.pack(fill="x")
        self.btn(row,"Compile C object",lambda:self.command.set('["clang","-c","source/reconstructed.c","-o","reconstructed.obj"]'))
        self.btn(row,"Run command",self.build)
        self.btn(row,"Send log to AI",self.repair)
        row=ttk.Frame(build_log); row.pack(fill="x")
        ttk.Label(row,textvariable=self.native_status).pack(side="left",fill="x",expand=True)
        self.native_stop=ttk.Button(row,text="Cancel",command=self.cancel_native,state="disabled"); self.native_stop.pack(side="right")
        ttk.Button(row,text="Open full log",command=self.open_build_log).pack(side="right",padx=6)
        self.btn(row,"Diagnose with AI",self.diagnose_build)
        self.build_output=self.text(build_log,undo=False)
        self.log=self.text(logs,undo=False)
        self.log.configure(state="disabled")
        self.release_panel=ReleasePanel(self,releases)
        footer=ttk.Frame(self,padding=(14,8)); footer.pack(fill="x")
        ttk.Label(footer,textvariable=self.current_task).pack(side="left",padx=(0,10))
        ttk.Label(footer,textvariable=self.status,style="Muted.TLabel").pack(side="left",fill="x",expand=True)
        self.global_stop=ttk.Button(footer,text="Stop",command=self.stop_active,state="disabled"); self.global_stop.pack(side="right")
        ttk.Button(footer,text="Output report",command=self.show_output_report).pack(side="right",padx=8)
        self.sync_nav()

    def record_diagnostic(self,event,**details):
        self.diagnostic_events.append({"event":event,"time":time.strftime("%Y-%m-%d %H:%M:%S"),**details})
        del self.diagnostic_events[:-40]

    def diagnostic_snapshot(self):
        # Read Tk variables only on the interface thread. Never include the API token.
        binary=self.binary.get()
        project=str(self.project) if self.project else ""
        if self.project:
            try:
                _,binary=core.open_project(self.project)
            except (OSError,ValueError,KeyError):
                pass
        options=self.project_options()
        logs=[str(self.last_log) if self.last_log else "",
            str(self.analysis_reader.path) if self.analysis_reader else ""]
        settings={k:self.vars[k].get() for k in ("model","max_tokens","timeout","ghidra","ghidra_heap",
            "analysis_minutes","full_gba_analysis","android_sdk","android_java")}
        snapshot={"version":core.VERSION,"project":project,"binary":binary,"options":options,
            "detected_backend":workflow.profile(options,binary),"settings":settings,
            "import_format":self.platform.get(),"processor":self.processor.get(),"base_address":self.base.get(),
            "busy":self.busy,"task":self.task_label,"status":self.status.get(),
            "elapsed_seconds":round(time.monotonic()-self.task_started,2) if self.busy and self.task_started else None,
            "analysis_status":self.analysis_status.get(),"reconstruction_status":self.batch_status.get(),
            "build_status":self.native_status.get(),"output_status":self.artifact_status.get(),
            "logs":logs,"events":list(self.diagnostic_events),"activity":self.log.get("end-13000c","end-1c")}
        return snapshot,(self.token.get(),)

    @staticmethod
    def collect_diagnostic_tools(settings):
        # Inventory only. Do not execute third-party commands during report collection.
        result={}
        for key,path in dependencies.status().items():
            version=None
            if path and dependencies.location(key):
                version=diagnostics.read_json(dependencies.marker(key)).get("version")
            result[key]={"installed":bool(path),"path":str(path) if path else None,"managed_version":version}
        for command in ("clang","cmake","ninja","git","gh","adb","java"):
            result["PATH "+command]=dependencies.tool(command)
        java=dependencies.find_java(25)
        if java:
            result["Ghidra JDK major"]=dependencies.java_major(java)
        ghidra=settings.get("ghidra") or dependencies.ghidra_root()
        if ghidra:
            props=Path(ghidra)/"Ghidra"/"application.properties"
            try:
                with props.open(encoding="utf-8",errors="replace") as stream:
                    result["Ghidra version properties"]=[line.strip() for line in stream if line.startswith(("application.version=","application.java.min="))]
            except OSError:
                pass
        if settings.get("android_java"):
            result["Selected Android JDK major"]=dependencies.java_major(settings["android_java"])
        return result

    def apply_report_appearance(self,window):
        appearance.apply(window,self.style,self.vars["appearance"].get())

    def show_output_report(self):
        if self.output_dialog:
            self.output_dialog.show()
        else:
            self.output_dialog=OutputDialog(self)

    def sync_nav(self,event=None):
        selected=self.tabs.select()
        for page,button in zip(self.tabs.tabs(),self.nav_buttons):
            button.configure(style="SelectedNav.TButton" if page==selected else "Nav.TButton")

    def workflow_vars(self):
        return {"target":self.target,"backend":self.native_profile,"tool":self.native_tool,
                "config":self.native_config,"header":self.native_header,"runtime":self.runtime_folder,
                "android_runtime":self.android_runtime,"executable":self.runtime_exe,
                "generate_first":self.generate_first}

    def project_options(self):
        return {key:variable.get() for key,variable in self.workflow_vars().items()}

    def update_plan(self,*args):
        if not self.project:
            self.plan_hint.set("Create or open a project to begin")
            return
        options=self.project_options()
        backend=workflow.profile(options,self.binary.get())
        platform=backend if backend!="Custom" else "Custom platform"
        if options["target"]=="Windows" and backend==native_backends.PROFILES[1] and not options["runtime"]:
            hint="Translate and compare game behavior with the upstream runtime"
        elif backend==ps2_android.PROFILE and not options["runtime"] and "Windows" in options["target"]:
            hint="Build the PS2 game for "+options["target"]
        elif "Android" in options["target"] and not (options["android_runtime"] or options["runtime"]):
            hint="Automatic PS2 Android build from ISO or ELF" if backend==ps2_android.PROFILE else "Select an Android runtime project"
        elif options["target"]!="Android" and not options["runtime"]:
            hint="Select a Windows runtime project"
        else:
            hint="Build the selected runtime project"
        self.plan_hint.set(platform+" | "+hint)

    def save_project_setup(self):
        workflow.save(self.require_project(),self.project_options())

    def view_build_log(self):
        self.tabs.select(self.build_page)
        self.build_tabs.select(self.build_log_page)
        if not self.native_reader and self.last_log and self.last_log.is_file():
            self.replace(self.build_output,"")
            self.native_reader=LogPump(self.last_log)
            self.native_reader.finish()

    def open_build_log(self):
        def go():
            if not self.last_log or not self.last_log.is_file():
                raise ValueError("No build log available")
            os.startfile(str(self.last_log))
        self.guard(go)

    def stop_active(self):
        self.cancel_analysis()
        self.cancel_native()
        self.global_stop.configure(state="disabled")

    def start_workflow(self):
        def go():
            if self.busy:
                return
            project=self.require_project()
            _,binary=core.open_project(project)
            options=self.project_options()
            backend,steps,_=workflow.plan(options,binary)
            sdk=self.vars["android_sdk"].get()
            java=self.vars["android_java"].get()
            keys=list(workflow.required(options,binary))
            if "Android" in options["target"]:
                keys.extend(android_build.missing(sdk,java))
            self.save_project_setup()
            def begin():
                if "Android" in options["target"]:
                    self.prepare_android(sdk,java,lambda:self.run_workflow_task(project,binary,options,sdk,java))
                else:
                    self.run_workflow_task(project,binary,options,sdk,java)
            self.record_diagnostic("Build plan",backend=backend,steps=steps,target=options["target"])
            self.with_dependencies(keys,begin)
        self.guard(go, report=True)

    def run_workflow_task(self,project,binary,options,sdk,java):
        import uuid
        cancel=threading.Event()
        self.native_cancel=cancel
        log=project/"logs"/("workflow-"+uuid.uuid4().hex[:12]+".log")
        self.last_log=log
        if self.native_reader:
            self.native_reader.close()
        self.native_reader=LogPump(log)
        self.replace(self.build_output,"")
        self.native_status.set("Starting build")
        self.build_report=None
        self.artifact_status.set("Build in progress")
        self.native_stop.configure(state="normal")
        def done(result):
            rc,report=result
            self.native_reader.finish()
            self.native_cancel=None
            self.native_stop.configure(state="disabled")
            self.build_report=report
            self.native_status.set("Cancelled" if cancel.is_set() else "Build finished" if rc==0 else "Build failed")
            self.update_artifacts()
            self.record_diagnostic("Build result",exit_code=rc,status=self.native_status.get(),report=report)
            self.note(self.native_status.get()+"\nLog: "+str(log))
        model=self.vars["model"].get().strip()
        if model and workflow.profile(options,binary)==ps2_android.PROFILE:
            try:
                options=dict(options,review=(self.client(),model,int(self.vars["max_tokens"].get())),
                             ps2_review=self.vars["ps2_review"].get()=="true")
            except ValueError:
                self.note("Check local AI settings. Continuing without AI review.")
        self.task("Building game",lambda:workflow.run(project,binary,options,sdk,java,cancel,log,self.workflow_events.put),done,diagnose=True)

    def update_artifacts(self):
        report=self.build_report or {}
        files=[Path(p) for p in report.get("artifacts",[]) if Path(p).is_file()]
        if files:
            text="Output: "+", ".join(p.name for p in files)
            info=report.get("ps2_android") or report.get("ps2_windows") or {}
            count=info.get("coverage",{}).get("distinct_addresses",0)
            if count:
                text+=f" | Unsupported instructions at {count} addresses"
            self.artifact_status.set(text)
        elif report.get("runtime_build"):
            self.artifact_status.set("Output: "+report["runtime_build"])
        elif report.get("steps"):
            self.artifact_status.set("No verified output")
        else:
            self.artifact_status.set("No build yet")

    def export_ps2(self):
        def go():
            project=self.require_project()
            _,binary=core.open_project(project)
            self.native_task("Exporting PS2 game files",lambda cancel,log:ps2_android.export_disc(project,binary,cancel,log))
        self.guard(go,report=True)

    def instruction_report(self):
        def go():
            project=self.require_project()
            report=self.build_report or {}
            info=report.get("ps2_android") or report.get("ps2_windows") or {}
            path=Path(info.get("coverage",{}).get("report","")).resolve()
            if not path.is_relative_to((project/"artifacts"/"ps2").resolve()) or path.name!="instructions.json" or not path.is_file():
                raise ValueError("Build a PS2 game first")
            data=json.loads(path.read_text(encoding="utf-8"))
            self.note("PS2 instruction report\n"+str(path)+"\n"+
                      data.get("review",{}).get("text","")+"\n"+
                      json.dumps(data["groups"],indent=2)+"\n"+
                      json.dumps(data["sites"][:50],indent=2))
            self.tabs.select(self.activity_page)
        self.guard(go)

    def open_artifacts(self):
        def go():
            project=self.require_project()
            report=self.build_report or {}
            files=[Path(p) for p in report.get("artifacts",[]) if Path(p).is_file()]
            if len({p.parent for p in files})>1:
                folder=project/"artifacts"
            elif files:
                folder=files[0].parent
            else:
                folder=Path(report.get("runtime_build") or report.get("native_folder") or project/"artifacts")
            if not folder.is_dir():
                raise ValueError("Build the game first")
            os.startfile(str(folder))
        self.guard(go)

    def play_output(self,target):
        def go():
            project=self.require_project()
            _,binary=core.open_project(project)
            if target=="Android":
                paths=[p for p in (self.build_report or {}).get("artifacts",[]) if p.lower().endswith(".apk") and Path(p).is_file()]
                if len(paths)==1:
                    apk=paths[0]
                else:
                    apk=filedialog.askopenfilename(initialdir=str(project/"artifacts"/"android"),filetypes=[("Android APK","*.apk")])
                    if not apk:return
                sdk=self.vars["android_sdk"].get()
                ps2_info=(self.build_report or {}).get("ps2_android")
                if ps2_info and apk in (self.build_report or {}).get("artifacts",[]):
                    self.native_task("Installing PS2 game",lambda cancel,log:(ps2_android.install(apk,binary,ps2_info,sdk,cancel,log,self.workflow_events.put),str(Path(apk).parent)))
                else:
                    self.native_task("Installing APK",lambda cancel,log:(android_build.install(apk,sdk,cancel,log),str(Path(apk).parent)))
            elif self.runtime_exe.get() and not (self.build_report or {}).get("ps2_windows"):
                self.launch_runtime()
            elif len([p for p in (self.build_report or {}).get("artifacts",[]) if p.lower().endswith(".exe") and Path(p).is_file()])==1:
                path=next(p for p in self.build_report["artifacts"] if p.lower().endswith(".exe") and Path(p).is_file())
                self.runtime_exe.set(path)
                self.save_project_setup()
                self.launch_runtime()
            elif workflow.profile(self.project_options(),binary)==native_backends.PROFILES[1] and not self.runtime_folder.get():
                self.run_native("play")
            else:
                folder=(self.build_report or {}).get("runtime_build",self.runtime_folder.get())
                path=filedialog.askopenfilename(initialdir=folder,filetypes=[("Windows executable","*.exe")])
                if path:
                    self.runtime_exe.set(path)
                    self.save_project_setup()
                    self.launch_runtime()
        self.guard(go, report=True)

    def prepare_android(self,sdk_choice,java_choice,action):
        sdk=android_build.sdk_root(sdk_choice)
        java=android_build.java_root(java_choice)
        if not (sdk/"licenses"/"android-sdk-license").is_file():
            if not messagebox.askyesno("Android SDK licenses","Open the SDK license review? The build continues after you accept the required licenses."):
                self.artifact_status.set("Android setup required")
                return
            self.task("Reviewing Android SDK licenses",lambda:android_build.licenses(sdk,java),
                lambda result:action() if (sdk/"licenses"/"android-sdk-license").is_file() else self.note("Android SDK licenses required"))
        else:
            action()

    def setup_android(self):
        def go():
            sdk_choice=self.vars["android_sdk"].get()
            java_choice=self.vars["android_java"].get()
            def setup():
                def install():
                    sdk=android_build.sdk_root(sdk_choice)
                    java=android_build.java_root(java_choice)
                    manager=android_build.sdk_manager(sdk)
                    self.task("Installing Android platform tools",
                        lambda:managed_process.run(["cmd.exe","/d","/v:off","/c","sdkmanager.bat","--install","platform-tools"],
                            cwd=str(manager.parent),env=android_build.environment(sdk,java),
                            capture_output=True,text=True,timeout=1800,creationflags=__import__("subprocess").CREATE_NO_WINDOW,check=True),
                        lambda result:self.note("Android platform tools ready"))
                self.prepare_android(sdk_choice,java_choice,install)
            self.with_dependencies(android_build.missing(sdk_choice,java_choice),setup)
        self.guard(go)

    def review_android_licenses(self):
        def go():
            sdk_choice=self.vars["android_sdk"].get()
            java_choice=self.vars["android_java"].get()
            def review():
                sdk=android_build.sdk_root(sdk_choice)
                java=android_build.java_root(java_choice)
                self.task("Reviewing Android SDK licenses",lambda:android_build.licenses(sdk,java),
                    lambda result:self.note("SDK license review finished"))
            self.with_dependencies(android_build.missing(sdk_choice,java_choice),review)
        self.guard(go)

    def check_android(self):
        def go():
            sdk=android_build.sdk_root(self.vars["android_sdk"].get())
            java=android_build.java_root(self.vars["android_java"].get())
            status="SDK and JDK detected"
            if not list(sdk.glob("build-tools/*/lib/apksigner.jar")):
                status+=" | Build Tools required by Gradle"
            if not (sdk/"platform-tools"/"adb.exe").is_file():
                status+=" | ADB missing"
            self.note(status+"\nSDK: "+str(sdk)+"\nJDK: "+str(java))
        self.guard(go)

    def find_projects(self):
        def go():
            project=self.require_project()
            _,binary=core.open_project(project)
            backend=workflow.profile(self.project_options(),binary)
            def done(result):
                matched,refs=result
                items=([matched] if matched else [])+refs
                window=tk.Toplevel(self); window.title("Existing projects"); window.geometry("720x330")
                frame=ttk.Frame(window,padding=16); frame.pack(fill="both",expand=True)
                ttk.Label(frame,text="Exact ROM revision match" if matched else "Platform references",style="Heading.TLabel").pack(anchor="w")
                ttk.Label(frame,text="Select a project to review its build requirements.",wraplength=660).pack(anchor="w",pady=6)
                box=tk.Listbox(frame,exportselection=False,height=7); box.pack(fill="both",expand=True)
                for name,url in items:box.insert("end",name+" | "+url)
                if items:box.selection_set(0)
                def open_selected():
                    selected=box.curselection()
                    if selected:webbrowser.open(items[selected[0]][1])
                ttk.Button(frame,text="Open project",command=open_selected).pack(side="left",pady=8)
                def search_more():
                    from urllib.parse import urlencode
                    name=Path(binary).stem
                    webbrowser.open("https://github.com/search?"+urlencode({"q":name+" recomp","type":"repositories"}))
                ttk.Button(frame,text="Search GitHub",command=search_more).pack(side="left",padx=8,pady=8)
                ttk.Button(frame,text="Close",command=window.destroy).pack(side="right",pady=8)
                appearance.apply(window,self.style,self.vars["appearance"].get())
            self.task("Identifying game",lambda:workflow.identify(binary,backend),done)
        self.guard(go)

    def diagnose_build(self):
        def go():
            project=self.require_project()
            if not self.last_log or not self.last_log.is_file():
                raise ValueError("Run a build first")
            client=self.client()
            model=self.vars["model"].get()
            limit=int(self.vars["max_tokens"].get())
            options=self.project_options()
            log=core.tail(self.last_log,24000)
            prompt=("Review the following native game build diagnostics. Explain the first root cause, "
                    "give the smallest corrective steps, and distinguish missing runtime support from "
                    "compiler or tool setup issues. Do not claim game behavior is verified. "
                    "Do not issue commands automatically.\nProject settings:\n"+
                    json.dumps(options)+"\nBUILD LOG:\n"+log)
            def work():
                selected=model
                if not selected:
                    models=client.models()
                    if len(models)!=1:raise ValueError("Select a local AI model")
                    selected=models[0]
                return client.chat(selected,prompt,limit)
            def done(result):
                self.note("AI build diagnosis\n"+result[0])
                self.tabs.select(self.activity_page)
            self.task("Diagnosing build",work,done)
        self.guard(go)

    def apply_appearance(self):
        appearance.apply(self,self.style,self.vars["appearance"].get())

    def change_appearance(self, event=None):
        self.apply_appearance()
        settings = core.load_settings()
        settings["appearance"] = self.vars["appearance"].get()
        self.guard(lambda: core.save_settings(settings))

    def guard(self, func, report=False):
        try:
            return func()
        except Exception as e:
            self.record_diagnostic("Operation blocked",error=str(e),traceback=traceback.format_exc())
            self.note("Error: " + str(e))
            messagebox.showerror("Recomp Machine", str(e))
            if report and self.project:
                self.show_output_report()

    def note(self, msg):
        self.log.configure(state="normal")
        self.log.insert("end", str(msg) + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")
        self.status.set(str(msg).splitlines()[0][:220] if str(msg) else "Ready")

    def task(self, label, work, done, diagnose=False):
        if self.busy: return
        self.busy = True
        self.task_started = time.monotonic()
        self.task_label = label
        self.diagnostic_task = diagnose
        self.record_diagnostic("Task started",task=label)
        self.current_task.set(label)
        self.workflow_bar.start(12)
        if self.analysis_cancel is not None or self.batch_cancel is not None or self.native_cancel is not None:
            self.global_stop.configure(state="normal")
        for b in self.buttons: b.configure(state="disabled")
        self.note(label)
        def worker():
            try:
                self.events.put((done, work(), None))
            except Exception as e:
                self.events.put((done, None, (str(e), traceback.format_exc())))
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
            if self.busy and self.task_started is not None:
                elapsed = int(time.monotonic()-self.task_started)
                self.current_task.set("%s | %02d:%02d" % (self.task_label,elapsed//60,elapsed%60))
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
                    stage = self.workflow_events.get_nowait()
                except queue.Empty:
                    break
                if stage.startswith("Local model review: "):
                    self.note(stage)
                    self.native_status.set("Local model review saved in Activity")
                else:self.native_status.set(stage)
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
            diagnose = self.diagnostic_task
            self.record_diagnostic("Task returned" if not error else "Task failed",task=self.task_label,
                elapsed_seconds=round(time.monotonic()-self.task_started,2),error=error)
            self.diagnostic_task = False
            self.busy = False
            self.workflow_bar.stop()
            self.current_task.set("Ready")
            self.global_stop.configure(state="disabled")
            for button in self.buttons:
                button.configure(state="normal")
            self.release_panel.refresh_install()
            if error:
                error = error[0]
                if self.native_cancel is not None:
                    self.native_cancel = None
                    if self.native_reader:
                        self.native_reader.finish()
                    self.native_stop.configure(state="disabled")
                    self.native_status.set("Task failed. See Activity.")
                    self.artifact_status.set("Build stopped. See build log.")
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
                messagebox.showerror("Task failed", error)
            else:
                self.guard(lambda: done(result))
            if diagnose and not self.busy and (diagnose != "failure" or error):
                self.show_output_report()
        finally:
            self.after(100, self.poll)

    def activate(self, p, b):
        if self.project:
            self.save_project_setup()
        self.project = p
        self.diagnostic_events = []
        if self.output_dialog:
            self.output_dialog.close()
        self.folder.set(str(p)); self.binary.set(b)
        self.project_title.set(p.name)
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
        options = workflow.load(p)
        for key,variable in self.workflow_vars().items():
            variable.set(options[key])
        self.native_status.set("Ready")
        self.build_report = None
        self.artifact_status.set("No build yet")
        try:
            self.build_report = json.loads((p/"artifacts"/"last-build.json").read_text(encoding="utf-8"))
        except (OSError,ValueError):
            pass
        if self.build_report:
            saved_log=Path(self.build_report.get("log",""))
            if saved_log.is_file() and saved_log.resolve().is_relative_to((p/"logs").resolve()):
                self.last_log=saved_log
            self.native_status.set(self.build_report.get("status","Ready"))
        self.update_artifacts()
        self.update_plan()
        if self.native_reader:
            self.native_reader.close()
            self.native_reader = None
        self.analysis_log.configure(state="normal")
        self.analysis_log.delete("1.0","end")
        self.analysis_log.configure(state="disabled")
        self.replace(self.input, ""); self.replace(self.output, ""); self.replace(self.build_output, "")
        self.refresh()
        self.note("Project: " + str(p))
        self.tabs.select(self.project_page)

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
        self.show_dependency_status(dependencies.status(), dependencies.ghidra_root())

    def show_dependency_status(self, state, managed):
        missing = [dependencies.SPECS[k][0] for k,v in state.items() if not v and k in dependencies.RUNTIME]
        self.dependency_status.set("Missing: " + ", ".join(missing) if missing else "All tools installed")
        existing = self.vars["ghidra"].get().strip()
        if managed and not existing:
            self.vars["ghidra"].set(managed)

    def with_dependencies(self, keys, action):
        if self.busy:
            return
        keys = tuple(dict.fromkeys(keys))
        if not keys:
            return action()
        names = ", ".join(dependencies.SPECS[k][0] for k in keys)
        if not messagebox.askyesno("Missing tools", "Download " + names + "?"):
            self.record_diagnostic("Tool setup declined",tools=names)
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
        self.record_diagnostic("Requested tools",tools=list(keys))
        self.task("Downloading tools", lambda: dependencies.install_all(self.progress_events.put, keys=keys), done, diagnose="failure")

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
        self.guard(go, report=True)

    def start_analysis(self, p, binary, path, next_step=None):
        def go():
            heap, minutes = analysis_options(self.vars["ghidra_heap"].get(), self.vars["analysis_minutes"].get())
            full = self.vars["full_gba_analysis"].get() == "true"
            if (Path(binary).suffix.lower()==".iso" and Path(binary).parent!=p/"analysis"/"ps2-boot"
                    and self.platform.get()=="Automatic" and workflow.profile(self.project_options(),binary)==ps2_android.PROFILE):
                self.task("Reading PS2 boot executable",lambda:ps2_android.analysis_elf(p,binary),
                          lambda elf:self.start_analysis(p,elf,path,next_step),diagnose=True)
                return
            args, export = core.ghidra_command(path, p, binary, self.platform.get(), self.processor.get(),
                                               self.base.get(), minutes=minutes, full=full)
            if Path(binary).parent == p/"analysis"/"ps2-boot":
                (export.parent/"boot.sha256").write_text(ps2_android.identity(binary))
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
                self.record_diagnostic("Analysis result",status=state,exported=exported,failed=failed,exit_code=rc,elapsed_seconds=elapsed)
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
                                                               cancel=cancel, heap=heap), done, diagnose=True)
        self.guard(go, report=True)

    def run_pipeline(self):
        def go():
            project = self.require_project()
            client = self.client()
            model = self.vars["model"].get().strip()
            limit = int(self.vars["max_tokens"].get())
            if not 1 <= limit <= 32768:
                raise ValueError("Enter a token limit from 1 to 32768.")
            _, original = core.open_project(project)
            if Path(original).suffix.lower()==".iso" and self.platform.get()=="Automatic" and workflow.profile(self.project_options(),original)==ps2_android.PROFILE:
                def prepared(elf):
                    export=reconstruction.latest_export(project,ps2_android.identity(elf))
                    def begin():
                        if export:
                            self.start_reconstruction(project,export,client,model,limit)
                        else:
                            self.start_analysis(project,elf,path,lambda result:self.start_reconstruction(project,result,client,model,limit))
                    keys=list(dependencies.missing_commands(["clang"]))
                    if not export:keys.extend(core.missing_ghidra_tools(path))
                    self.with_dependencies(keys,begin)
                self.task("Reading PS2 boot executable",lambda:ps2_android.analysis_elf(project,original),prepared,diagnose=True)
                return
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
        self.guard(go, report=True)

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
            self.record_diagnostic("Reconstruction result",**result)
            self.note(summary + "\nOutput: " + result["folder"])
        self.task("Reconstructing " + export.parent.name,
            lambda: reconstruction.reconstruct(project, export, client, model, limit, cancel,
                                               self.batch_events.put, compile_one), done, diagnose=True)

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
        self.tabs.select(self.analysis_page)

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
            self.record_diagnostic("Native result",status=label,exit_code=rc,output=folder)
            self.note(label + " | Exit code: " + str(rc) + "\nOutput: " + folder)
        self.task(label, lambda: work(cancel, log), done, diagnose=True)

    def run_native(self, action):
        def go():
            project = self.require_project()
            _, binary = core.open_project(project)
            profile = self.native_profile.get()
            if profile == "Automatic":
                profile = native_backends.detect(binary)
            if profile == "Custom":
                raise ValueError("Choose a backend or use a custom build command.")
            if profile == ps2_android.PROFILE:
                raise ValueError("Choose Start build on the Project page for PS2.")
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
        self.guard(go, report=True)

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
        self.guard(go, report=True)

    def live_model(self):
        model=self.vars["model"].get().strip()
        if not model:return None
        return self.client(),model,int(self.vars["max_tokens"].get())

    def live_android(self):
        def go():
            info=(self.build_report or {}).get("ps2_android")
            if not info:raise ValueError("Build a PS2 Android game first")
            ai=self.live_model()
            if not ai:raise ValueError("Select a local AI model")
            sdk=android_build.sdk_root(self.vars["android_sdk"].get())
            history=compatibility.History("PS2",ps2_android.REVISION,"Android",info["elf_sha256"])
            def work(cancel,log):
                device=live_repair.Device(sdk,info["package"])
                live_repair.monitor(device,ai,history,cancel,self.workflow_events.put)
                return 0,str(log)
            self.native_task("Connecting to Android",work)
        self.guard(go)

    def compatibility_history(self):
        def go():
            report=self.build_report or {}
            info=report.get("ps2_android") or report.get("ps2_windows")
            if not info:raise ValueError("Build a PS2 game first")
            history=compatibility.History("PS2",ps2_android.REVISION,"",info["elf_sha256"])
            items=history.recent()
            self.note("Compatibility history\n"+"\n".join(" | ".join(row[:5])+
                      (" | "+str(json.loads(row[5])) if row[5] else "") for row in items)
                      if items else "No compatibility history yet")
            self.tabs.select(self.activity_page)
        self.guard(go)

    def launch_runtime(self):
        def go():
            executable = native_backends.existing_file(self.runtime_exe.get(), "native game executable")
            info=(self.build_report or {}).get("ps2_windows")
            managed=info and str(executable) in self.build_report["artifacts"]
            if managed:(executable.parent/".recomp-trap.txt").unlink(missing_ok=True)
            ai=self.live_model() if managed else None
            def work(cancel,log):
                env=dependencies.environment()
                stop=threading.Event()
                if ai:
                    history=compatibility.History("PS2",ps2_android.REVISION,"Windows",info["elf_sha256"])
                    folder=executable.parent
                    env["RECOMP_LIVE_DIR"]=str(folder)
                    for name in (".rm-sample",".rm-control",".rm-fault"):
                        (folder/name).unlink(missing_ok=True)
                    thread=threading.Thread(target=live_repair.monitor,args=(
                        live_repair.Desktop(folder),ai,history,stop,self.workflow_events.put),daemon=True)
                    thread.start()
                try:
                    rc=core.run_command([str(executable)],executable.parent,log,timeout=86400,
                                        cancel=cancel,env_override=env)
                    if ai and not cancel.is_set() and (folder/".rm-fault").is_file():
                        cancel.wait(1)
                    return rc,str(executable.parent)
                finally:
                    stop.set()
            self.native_task("Running game",work)
        self.guard(go, report=True)

    def build(self):
        def go():
            p = self.require_project()
            args = json.loads(self.command.get())
            if not isinstance(args, list) or not args or any(not isinstance(a,str) or not a for a in args):
                raise ValueError("Build arguments must be a JSON array of strings.")
            self.with_dependencies(dependencies.missing_commands(dependencies.build_commands(args)),
                                   lambda: self.start_build(p, args))
        self.guard(go, report=True)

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
                self.record_diagnostic("Command result",exit_code=rc)
                self.note("Build exit code: %d. Log: %s" % (rc, log))
            self.task("Building", lambda: core.run_command(args, p, log), done, diagnose=True)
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
    try:
        App().mainloop()
    except Exception:
        startup.failure(*sys.exc_info())
        raise SystemExit(1)
