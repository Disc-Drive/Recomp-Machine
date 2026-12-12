"""Nonmodal diagnostic report preview and export."""
import queue
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
import diagnostics

class OutputDialog:
    def __init__(self, app):
        self.app=app
        self.window=tk.Toplevel(app)
        self.window.title("Output report")
        self.window.geometry("900x690")
        self.window.minsize(620,480)
        self.window.protocol("WM_DELETE_WINDOW",self.close)
        self.results=queue.Queue()
        self.generation=0
        self.report=""
        self.outcome=tk.StringVar(value="Not tested")
        self.status=tk.StringVar(value="Collecting report")
        frame=ttk.Frame(self.window,padding=14)
        frame.pack(fill="both",expand=True)
        ttk.Label(frame,text="Output report",style="Heading.TLabel").pack(anchor="w")
        ttk.Label(frame,text="Game, build steps, tool versions and failure details",style="Muted.TLabel").pack(anchor="w",pady=(2,8))
        row=ttk.Frame(frame);row.pack(fill="x")
        ttk.Label(row,text="What happened?").pack(side="left")
        ttk.Combobox(row,textvariable=self.outcome,state="readonly",width=26,
            values=("Not tested","No usable output","Build failed","Game does not launch","Game crashes","Game runs incorrectly","Game works")).pack(side="left",padx=8)
        ttk.Label(frame,text="Additional observations").pack(anchor="w",pady=(8,2))
        self.notes=ScrolledText(frame,height=3,wrap="word")
        self.notes.pack(fill="x")
        ttk.Label(frame,text="Review the report before sharing. Paths and common credentials are redacted where possible.",wraplength=820).pack(anchor="w",pady=8)
        self.preview=ScrolledText(frame,wrap="word",font=("Consolas",10),undo=False)
        self.preview.pack(fill="both",expand=True)
        self.preview.configure(state="disabled")
        row=ttk.Frame(frame);row.pack(fill="x",pady=(8,0))
        self.copy_button=ttk.Button(row,text="Copy report",command=self.copy,state="disabled")
        self.copy_button.pack(side="left",padx=(0,6))
        self.save_button=ttk.Button(row,text="Save report",command=self.save,state="disabled")
        self.save_button.pack(side="left",padx=(0,6))
        ttk.Button(row,text="Refresh",command=self.refresh).pack(side="left")
        ttk.Button(row,text="Close",command=self.close).pack(side="right")
        ttk.Label(frame,textvariable=self.status).pack(anchor="w",pady=(6,0))
        self.app.apply_report_appearance(self.window)
        self.refresh()
        self.window.after(100,self.poll)

    def close(self):
        self.app.output_dialog=None
        self.window.destroy()

    def show(self):
        self.window.deiconify()
        self.window.lift()
        self.refresh()

    def refresh(self):
        snapshot,secrets=self.app.diagnostic_snapshot()
        self.generation+=1
        generation=self.generation
        self.status.set("Collecting report")
        self.copy_button.configure(state="disabled")
        self.save_button.configure(state="disabled")
        def work():
            try:
                try:
                    snapshot["tools"]=self.app.collect_diagnostic_tools(snapshot["settings"])
                except Exception as error:
                    snapshot["tools"]={"unavailable":str(error)}
                result=diagnostics.collect(snapshot,secrets)
            except Exception as e:
                result="Diagnostic collection failed\n"+diagnostics.redact(str(e),secrets)
            self.results.put((generation,result))
        threading.Thread(target=work,daemon=True,name="Output report").start()

    def poll(self):
        try:
            while True:
                generation,result=self.results.get_nowait()
                if generation!=self.generation:continue
                self.report=result
                self.preview.configure(state="normal")
                self.preview.delete("1.0","end")
                self.preview.insert("1.0",result)
                self.preview.configure(state="disabled")
                self.copy_button.configure(state="normal")
                self.save_button.configure(state="normal")
                self.status.set("Report ready")
        except queue.Empty:
            pass
        self.window.after(100,self.poll)

    def content(self):
        # The user's own observations are included exactly as entered.
        return "Observed result: "+self.outcome.get()+"\nAdditional observations: "+self.notes.get("1.0","end-1c")+"\n\n"+self.report

    def copy(self):
        self.app.clipboard_clear()
        self.app.clipboard_append(self.content())
        self.status.set("Report copied")

    def save(self):
        path=filedialog.asksaveasfilename(parent=self.window,defaultextension=".txt",
            initialfile="recomp-output-report.txt",filetypes=[("Text report","*.txt")])
        if not path:return
        try:
            Path(path).write_text(self.content(),encoding="utf-8")
            self.status.set("Report saved")
        except OSError as e:
            messagebox.showerror("Save report",str(e),parent=self.window)
