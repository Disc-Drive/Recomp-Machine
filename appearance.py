"""Light and dark palettes for the complete desktop workbench."""
import tkinter as tk
from tkinter import ttk
import os

PALETTES = {
    "Light": dict(bg="#f4f5f7", panel="#ffffff", field="#ffffff", fg="#20242b",
                  muted="#68717e", border="#c4cbd4", hover="#e4e9f0", selected="#d9e7fb",
                  selectfg="#152b49", accent="#2b65b3"),
    "Dark": dict(bg="#17191d", panel="#22252b", field="#111317", fg="#e6e9ef",
                 muted="#979da8", border="#41464f", hover="#353a44", selected="#35577d",
                 selectfg="#ffffff", accent="#78a9e5"),
}

def apply(root, style, name):
    p = PALETTES.get(name, PALETTES["Light"])
    bg, fg, field = p["bg"], p["fg"], p["field"]
    root.configure(background=bg)
    root.option_add("*TCombobox*Listbox.background", field)
    root.option_add("*TCombobox*Listbox.foreground", fg)
    root.option_add("*TCombobox*Listbox.selectBackground", p["selected"])
    root.option_add("*TCombobox*Listbox.selectForeground", p["selectfg"])
    style.configure(".", background=bg, foreground=fg, bordercolor=p["border"],
                    lightcolor=p["border"], darkcolor=p["border"], troughcolor=p["panel"],
                    selectbackground=p["selected"], selectforeground=p["selectfg"],
                    focuscolor=p["accent"], font=("Segoe UI", 10))
    for cls in ("TFrame", "TLabel", "TLabelframe", "TLabelframe.Label", "TPanedwindow", "TNotebook"):
        style.configure(cls, background=bg, foreground=fg)
    style.configure("Title.TLabel", font=("Segoe UI", 23, "bold"), background=bg, foreground=fg)
    style.configure("TButton", background=p["panel"], foreground=fg, padding=(8, 5))
    style.map("TButton", background=[("disabled", bg), ("pressed", p["selected"]), ("active", p["hover"])],
              foreground=[("disabled", p["muted"])])
    for cls in ("TEntry", "TCombobox"):
        style.configure(cls, fieldbackground=field, background=p["panel"], foreground=fg,
                        insertcolor=fg, arrowcolor=fg)
        style.map(cls, fieldbackground=[("readonly", field), ("disabled", bg)],
                  foreground=[("readonly", fg), ("disabled", p["muted"])],
                  selectbackground=[("!disabled", p["selected"])],
                  selectforeground=[("!disabled", p["selectfg"])])
    style.configure("Heading.TLabel",font=("Segoe UI",13,"bold"),background=bg,foreground=fg)
    style.configure("Muted.TLabel",background=bg,foreground=p["muted"])
    style.configure("Primary.TButton",background=p["accent"],foreground="#111827" if name=="Dark" else "#ffffff",padding=(14,8))
    style.map("Primary.TButton",background=[("disabled",bg),("active",p["selected"])],
              foreground=[("disabled",p["muted"]),("active",p["selectfg"])])
    style.configure("Nav.TButton",anchor="w",padding=(12,11),background=bg,foreground=fg)
    style.configure("SelectedNav.TButton",anchor="w",padding=(12,11),background=p["selected"],foreground=p["selectfg"])
    style.map("SelectedNav.TButton",background=[("active",p["hover"])])
    style.layout("Workspace.TNotebook.Tab",[])
    style.configure("Workspace.TNotebook",background=bg,borderwidth=0,tabmargins=0)
    style.configure("TNotebook.Tab", background=p["panel"], foreground=fg, padding=(11, 8))
    style.map("TNotebook.Tab", background=[("selected", p["selected"]), ("active", p["hover"])],
              foreground=[("selected", p["selectfg"])])
    for cls in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        style.configure(cls, background=p["panel"], troughcolor=bg, arrowcolor=fg)
        style.map(cls, background=[("active", p["hover"])])
    def walk(w):
        if isinstance(w, (tk.Text, tk.Listbox)):
            w.configure(background=field, foreground=fg, selectbackground=p["selected"],
                        selectforeground=p["selectfg"], highlightbackground=p["border"],
                        highlightcolor=p["accent"], highlightthickness=1, relief="flat")
            if isinstance(w, tk.Text):
                w.configure(insertbackground=fg)
            else:
                w.configure(disabledforeground=p["muted"])
        elif isinstance(w, tk.Scrollbar):
            w.configure(background=p["panel"], activebackground=p["hover"],
                        troughcolor=bg, highlightbackground=bg, relief="flat", borderwidth=0)
        elif isinstance(w, ttk.Combobox):
            # The popdown is a separate Tk window, not a normal ttk child.
            try:
                pop = w.tk.call("ttk::combobox::PopdownWindow", str(w))
                w.tk.call(str(pop)+".f.l", "configure", "-background", field, "-foreground", fg,
                          "-selectbackground", p["selected"], "-selectforeground", p["selectfg"])
            except tk.TclError:
                pass
        for child in w.winfo_children():
            walk(child)
    walk(root)
    if os.name == "nt":
        try:
            import ctypes
            root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
            value = ctypes.c_int(name == "Dark")
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20,
                ctypes.byref(value), ctypes.sizeof(value))
        except (OSError, AttributeError):
            pass
