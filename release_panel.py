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
        ttk.Label(parent, text="Local builds • GitHub Releases • No GitHub Actions").pack(anchor="w")
        login = ttk.LabelFrame(parent, text="GitHub authentication", padding=8)
        login.pack(fill="x", pady=6)
        ttk.Label(login, textvariable=self.auth).pack(anchor="w")
        row = ttk.Frame(login); row.pack(fill="x")
        app.btn(row, "Sign in with GitHub", lambda: app.guard(rm.start_login))
        app.btn(row, "Check access", self.check_access)
        app.btn(row, "Set up missing tools", app.install_dependencies)
        up = ttk.LabelFrame(parent, text="Application updates", padding=8)
        up.pack(fill="x", pady=6)
        ttk.Label(up, textvariable=self.available).pack(anchor="w")
        row = ttk.Frame(up); row.pack(fill="x")
        app.btn(row, "Check for updates", self.check_update)
        app.btn(row, "Download & install", self.install)
        app.btn(row, "Roll back previous EXE", self.rollback)
        admin = ttk.LabelFrame(parent, text="Administrator — release management", padding=8)
        admin.pack(fill="both", expand=True, pady=6)
        ttk.Label(admin, textvariable=self.source, wraplength=850).pack(anchor="w")
        ttk.Label(admin, textvariable=self.built, wraplength=850).pack(anchor="w")
        ttk.Label(admin, text="Requires Git, GitHub CLI, Python 3.11+ and repository ADMIN/MAINTAIN access. Pull uses a separate managed checkout and configures GitHub CLI as Git credential helper.", wraplength=850).pack(anchor="w", pady=4)
        row = ttk.Frame(admin); row.pack(fill="x")
        app.btn(row, "Pull latest source", self.pull)
        app.btn(row, "Build EXE + run tests", self.build)
        app.btn(row, "Open local build folder", self.open_dist)
        app.btn(row, "Install build Python", self.install_python)
        ttk.Label(admin, text="Release notes (version comes from source code; existing tags are never overwritten)").pack(anchor="w")
        self.notes = ScrolledText(admin, height=4, wrap="word")
        self.notes.pack(fill="both", expand=True, pady=3)
        row = ttk.Frame(admin); row.pack(fill="x")
        app.btn(row, "Publish update", self.publish)
        app.btn(row, "View releases", lambda: webbrowser.open("https://github.com/" + rm.REPO + "/releases"))

    def install_python(self):
        if not messagebox.askyesno("Install build Python", "Install Python for local release building using Windows Package Manager if it is missing?"):
            return
        self.app.task("Installing build Python if needed…", dependencies.install_admin_python, self.app.note)

    def check_access(self):
        def done(p):
            self.auth.set("Authenticated: " + str(p) + (" — release management enabled" if p in rm.ADMIN else " — download only"))
            self.app.note(self.auth.get())
        self.app.task("Checking GitHub access…", rm.permission, done)

    def pull(self):
        if not messagebox.askokcancel("Pull source", "Configure GitHub CLI as Git credential helper and pull the trusted main branch into:\n" + str(rm.CHECKOUT)):
            return
        def done(commit):
            self.source.set("Source: main @ " + commit[:12])
            self.built.set("Build or validate a matching executable before publishing.")
            self.app.note(self.source.get())
        self.app.task("Pulling source locally…", rm.sync_source, done)

    def build(self):
        if not messagebox.askokcancel("Build local EXE", "Build the synchronized source on this PC? The build installs free PyInstaller dependencies if needed, runs tests and smoke-tests the executable."):
            return
        def done(result):
            data, log = result
            self.built.set("Built v" + data["version"] + " @ " + data["commit"][:12] + " — tests and EXE smoke test passed")
            self.app.note(self.built.get() + "\nLog: " + str(log))
        self.app.task("Building locally (see Activity for result)…", rm.build_source, done)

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
        if not messagebox.askyesno("Publish GitHub release", "Publish the verified local EXE and checksum manifest as a new release on " + rm.REPO + "? This does not run GitHub Actions or overwrite existing releases."):
            return
        self.app.task("Publishing release directly to GitHub…", lambda: rm.publish(notes),
                      lambda url: self.app.note("Published: " + url))

    def check_update(self):
        def done(info):
            self.info = info
            tag = info["tagName"]
            self.available.set(("Update available: " if rm.newer(tag) else "No newer release: ") + tag)
            self.app.note(self.available.get())
        self.app.task("Checking stable GitHub releases…", rm.latest, done)

    def install(self):
        def go():
            rm.installed_exe()
            if not self.info or not rm.newer(self.info["tagName"]):
                raise ValueError("Check for updates and select a newer release first.")
            tag = self.info["tagName"]
            if not messagebox.askyesno("Download update", "Download " + tag + " from the authenticated private repository?"):
                return
            def done(result):
                import shutil
                stage, data = result
                if not messagebox.askyesno("Install verified update", "Checksum verified for " + tag + ". Close the app and replace the executable? A previous copy will be retained."):
                    shutil.rmtree(stage, ignore_errors=True)
                    return
                rm.install(stage, tag)
                self.app.destroy()
            self.app.task("Downloading and verifying " + tag + "…", lambda: rm.download(tag), done)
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
