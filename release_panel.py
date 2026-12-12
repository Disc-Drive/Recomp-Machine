"""Release management tab; all long-running commands use the app worker."""
from tkinter import ttk, messagebox
import tkinter as tk
from tkinter.scrolledtext import ScrolledText
import webbrowser
import release_manager as rm
import core
import dependencies

class ReleasePanel:
    def __init__(self, app, parent):
        self.app = app
        self.parent = parent
        self.auth = tk.StringVar(value="Not checked")
        self.source = tk.StringVar(value="Source not synchronized")
        self.built = tk.StringVar(value="No build made this session")
        self.available = tk.StringVar(value="Not checked")
        self.info = None
        self.admin_buttons = []
        ttk.Label(parent, text="Installed version: " + core.VERSION + "  |  " + rm.REPO,
                  font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(0, 7))
        ttk.Label(parent, text="Local builds and releases").pack(anchor="w")
        login = ttk.LabelFrame(parent, text="GitHub authentication", padding=8)
        login.pack(fill="x", pady=6)
        ttk.Label(login, textvariable=self.auth).pack(anchor="w")
        row = ttk.Frame(login); row.pack(fill="x")
        app.btn(row, "Sign in with GitHub", lambda: self.with_tools(("gh",), rm.start_login))
        app.btn(row, "Check access", self.check_access)
        app.btn(row, "Set up missing tools", lambda: self.with_tools(("gh", "git"), lambda: app.note("Tools installed")))
        up = ttk.LabelFrame(parent, text="Application updates", padding=8)
        up.pack(fill="x", pady=6)
        ttk.Label(up, textvariable=self.available).pack(anchor="w")
        row = ttk.Frame(up); row.pack(fill="x")
        app.btn(row, "Check for updates", self.check_update)
        app.btn(row, "Download & install", self.install)
        app.btn(row, "Roll back previous EXE", self.rollback)
        admin = ttk.LabelFrame(parent, text="Release management", padding=8)
        admin.pack(fill="both", expand=True, pady=6)
        ttk.Label(admin, textvariable=self.source, wraplength=850).pack(anchor="w")
        ttk.Label(admin, textvariable=self.built, wraplength=850).pack(anchor="w")
        ttk.Label(admin, text="Publishing requires GitHub admin or maintainer access.", wraplength=850).pack(anchor="w", pady=4)
        row = ttk.Frame(admin); row.pack(fill="x")
        app.btn(row, "Pull latest source", self.pull)
        app.btn(row, "Build EXE + run tests", self.build)
        app.btn(row, "Open local build folder", self.open_dist)
        app.btn(row, "Install build Python", self.install_python)
        ttk.Label(admin, text="Release notes").pack(anchor="w")
        self.notes = ScrolledText(admin, height=4, wrap="word")
        self.notes.pack(fill="both", expand=True, pady=3)
        row = ttk.Frame(admin); row.pack(fill="x")
        app.btn(row, "Publish update", self.publish)
        app.btn(row, "View releases", lambda: webbrowser.open("https://github.com/" + rm.REPO + "/releases"))

    def with_tools(self, commands, action):
        return self.app.guard(lambda: self.app.with_dependencies(dependencies.missing_commands(commands), action))

    def install_python(self):
        if not messagebox.askyesno("Install build Python", "Install Python for local release building using Windows Package Manager if it is missing?"):
            return
        self.app.task("Installing Python", dependencies.install_admin_python, self.app.note)

    def check_access(self):
        def done(p):
            self.auth.set("Authenticated: " + str(p) + (". Publishing enabled" if p in rm.ADMIN else ". Download only"))
            self.app.note(self.auth.get())
        self.with_tools(("gh",), lambda: self.app.task("Checking access", rm.permission, done))

    def pull(self):
        if not messagebox.askokcancel("Pull source", "Download the latest source and configure GitHub authentication? Source folder:\n" + str(rm.CHECKOUT)):
            return
        def done(commit):
            self.source.set("Source: main @ " + commit[:12])
            self.built.set("Build required")
            self.app.note(self.source.get())
        self.with_tools(("gh","git"), lambda: self.app.task("Downloading source", rm.sync_source, done))

    def build(self):
        if not messagebox.askokcancel("Build local EXE", "Build and test the executable?"):
            return
        def done(result):
            data, log = result
            self.built.set("Built v" + data["version"] + " @ " + data["commit"][:12] + ". Tests passed")
            self.app.note(self.built.get() + "\nLog: " + str(log))
        self.with_tools(("gh","git"), lambda: self.app.task("Building executable", rm.build_source, done))

    def open_dist(self):
        def go():
            import os
            p = rm.CHECKOUT / "dist"
            if not p.is_dir():
                raise ValueError("Build an executable first.")
            os.startfile(str(p))
        self.app.guard(go)

    def publish(self):
        notes = self.notes.get("1.0", "end-1c").strip()
        if not messagebox.askyesno("Publish GitHub release", "Publish a new release to " + rm.REPO + "?"):
            return
        self.with_tools(("gh","git"), lambda: self.app.task("Publishing release", lambda: rm.publish(notes),
                      lambda url: self.app.note("Published: " + url)))

    def check_update(self):
        def done(info):
            self.info = info
            tag = info["tagName"]
            self.available.set(("Update available: " if rm.newer(tag) else "No newer release: ") + tag)
            self.app.note(self.available.get())
        self.with_tools(("gh",), lambda: self.app.task("Checking for updates", rm.latest, done))

    def install(self):
        def go():
            rm.installed_exe()
            if not self.info or not rm.newer(self.info["tagName"]):
                raise ValueError("Check for updates and select a newer release first.")
            tag = self.info["tagName"]
            if not messagebox.askyesno("Download update", "Download " + tag + "?"):
                return
            def done(result):
                import shutil
                stage, data = result
                if not messagebox.askyesno("Install verified update", "Ready to install " + tag + ". Restart and install the update?"):
                    shutil.rmtree(stage, ignore_errors=True)
                    return
                rm.install(stage, tag)
                self.app.destroy()
            self.with_tools(("gh",), lambda: self.app.task("Downloading " + tag, lambda: rm.download(tag), done))
        self.app.guard(go)

    def rollback(self):
        def go():
            p = rm.backup_path()
            if not p.is_file():
                raise ValueError("No previous executable available.")
            if messagebox.askyesno("Roll back", "Replace this EXE with the previous local copy and restart?"):
                rm.rollback()
                self.app.destroy()
        self.app.guard(go)
