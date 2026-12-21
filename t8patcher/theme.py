"""Colours, fonts and widget styles for the app window."""
import tkinter as tk
from tkinter import font, ttk

BG = "#15171c"        # window
PANEL = "#1d2027"     # lists, text boxes, header
RAISED = "#262a33"    # buttons, headings
LINE = "#30353f"
TEXT = "#e6e8ec"
MUTED = "#9aa2ae"
ACCENT = "#e5484d"
ACCENT_HOVER = "#f2555a"
SELECT = "#33415c"
PICTURE = "#101216"

GOOD, NEUTRAL, CAUTION, DANGER = "#46c46a", "#9aa2ae", "#e0b341", "#ff6369"


def apply(root):
    """Style `root` and every window opened from it."""
    base = font.nametofont("TkDefaultFont")
    base.configure(family="Segoe UI", size=10)
    for name in ("TkTextFont", "TkMenuFont", "TkHeadingFont"):
        font.nametofont(name).configure(family="Segoe UI", size=10)
    root.configure(bg=BG)
    root.option_add("*Toplevel.background", BG)
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", SELECT)

    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=TEXT, fieldbackground=PANEL, bordercolor=LINE,
                lightcolor=LINE, darkcolor=LINE, troughcolor=BG, focuscolor=SELECT,
                selectbackground=SELECT, selectforeground=TEXT, insertcolor=TEXT)
    s.configure("TFrame", background=BG)
    s.configure("Panel.TFrame", background=PANEL)
    s.configure("Line.TFrame", background=LINE)
    s.configure("TLabel", background=BG, foreground=TEXT)
    s.configure("Muted.TLabel", foreground=MUTED)
    s.configure("Panel.TLabel", background=PANEL)
    s.configure("PanelMuted.TLabel", background=PANEL, foreground=MUTED)
    s.configure("Title.TLabel", background=PANEL, font=("Segoe UI Semibold", 16))
    s.configure("Section.TLabel", foreground=MUTED, font=("Segoe UI Semibold", 9))
    s.configure("Warning.TLabel", foreground=CAUTION)

    s.configure("TButton", background=RAISED, foreground=TEXT, bordercolor=LINE, lightcolor=RAISED,
                darkcolor=RAISED, padding=(12, 6), relief="flat", focuscolor=RAISED)
    s.map("TButton", background=[("disabled", BG), ("pressed", LINE), ("active", "#30353f")],
          foreground=[("disabled", "#5c6370")], bordercolor=[("active", "#454b57")])
    s.configure("Accent.TButton", background=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
                bordercolor=ACCENT, foreground="#ffffff", focuscolor=ACCENT)
    s.map("Accent.TButton", background=[("disabled", BG), ("pressed", ACCENT), ("active", ACCENT_HOVER)],
          bordercolor=[("disabled", LINE), ("active", ACCENT_HOVER)])

    s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=28,
                bordercolor=LINE, lightcolor=PANEL, darkcolor=PANEL)
    s.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", TEXT)])
    s.configure("Treeview.Heading", background=RAISED, foreground=MUTED, relief="flat", padding=(8, 6),
                bordercolor=LINE, lightcolor=RAISED, darkcolor=RAISED,
                font=("Segoe UI Semibold", 9))
    s.map("Treeview.Heading", background=[("active", RAISED)])
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    s.configure("TScrollbar", background=RAISED, troughcolor=PANEL, bordercolor=PANEL,
                lightcolor=RAISED, darkcolor=RAISED, arrowcolor=MUTED, gripcount=0)
    s.map("TScrollbar", background=[("active", "#3a404c")])
    s.configure("TEntry", fieldbackground=PANEL, foreground=TEXT, padding=6)
    s.configure("TCombobox", fieldbackground=PANEL, background=RAISED, foreground=TEXT,
                arrowcolor=MUTED, padding=5)
    s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)],
          selectbackground=[("readonly", PANEL)])
    s.configure("TSeparator", background=LINE)


def text_box(parent, **kw):
    """A read-only text area in the app's colours."""
    return tk.Text(parent, wrap="word", state="disabled", padx=12, pady=10, relief="flat",
                   bg=PANEL, fg=TEXT, insertbackground=TEXT, selectbackground=SELECT,
                   highlightthickness=1, highlightbackground=LINE, highlightcolor=LINE,
                   font=("Segoe UI", 10), spacing1=1, spacing3=1, **kw)


def list_box(parent, **kw):
    return tk.Listbox(parent, bg=PANEL, fg=TEXT, selectbackground=SELECT, selectforeground=TEXT,
                      relief="flat", highlightthickness=1, highlightbackground=LINE,
                      highlightcolor=LINE, font=("Segoe UI", 10), **kw)
