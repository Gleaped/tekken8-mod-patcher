"""Colours, fonts and widget styles for the app window."""
import tkinter as tk
from tkinter import font, ttk

BG = "#0c0c0f"        # window
PANEL = "#15151a"     # lists, text boxes
RAISED = "#212128"    # buttons, headings
LINE = "#2d2d36"
TEXT = "#f2f2f4"
MUTED = "#9d9daa"
ACCENT = "#c8102e"    # fight red
ACCENT_HOVER = "#e3203f"
GOLD = "#e8b828"
SELECT = "#4b1220"
PICTURE = "#08080a"

GOOD, NEUTRAL, CAUTION, DANGER = "#46c46a", "#9d9daa", "#e8b828", "#ff4d5e"
TITLE_FONT = ("Bahnschrift SemiBold Condensed", 26)
LABEL_FONT = ("Bahnschrift SemiBold", 9)
HEADING_FONT = ("Bahnschrift SemiBold", 13)
BUTTON_FONT = ("Bahnschrift SemiBold", 10)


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
    s.configure("Title.TLabel", background=PANEL, font=TITLE_FONT)
    s.configure("Section.TLabel", foreground=GOLD, font=LABEL_FONT)
    s.configure("Warning.TLabel", foreground=CAUTION)

    s.configure("TButton", background=RAISED, foreground=TEXT, bordercolor=LINE, lightcolor=RAISED,
                darkcolor=RAISED, padding=(14, 7), relief="flat", focuscolor=RAISED,
                font=BUTTON_FONT)
    s.map("TButton", background=[("disabled", BG), ("pressed", LINE), ("active", "#2c2c35")],
          foreground=[("disabled", "#55555f")], bordercolor=[("active", ACCENT)])
    s.configure("Accent.TButton", background=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
                bordercolor=ACCENT, foreground="#ffffff", focuscolor=ACCENT)
    s.map("Accent.TButton", background=[("disabled", BG), ("pressed", ACCENT), ("active", ACCENT_HOVER)],
          bordercolor=[("disabled", LINE), ("active", ACCENT_HOVER)])

    s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=28,
                bordercolor=LINE, lightcolor=PANEL, darkcolor=PANEL)
    s.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", TEXT)])
    s.configure("Treeview.Heading", background=RAISED, foreground=MUTED, relief="flat", padding=(8, 6),
                bordercolor=LINE, lightcolor=RAISED, darkcolor=RAISED,
                font=LABEL_FONT)
    s.map("Treeview.Heading", background=[("active", RAISED)])
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    s.configure("TScrollbar", background=RAISED, troughcolor=PANEL, bordercolor=PANEL,
                lightcolor=RAISED, darkcolor=RAISED, arrowcolor=MUTED, gripcount=0)
    s.map("TScrollbar", background=[("active", "#3a3a45")])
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


def banner(parent, title, subtitle, height=92):
    """The window's header: a dark strip with angled red and gold slashes."""
    c = tk.Canvas(parent, height=height, bg=BG, highlightthickness=0, bd=0)

    def draw(_=None):
        c.delete("all")
        w, h = max(c.winfo_width(), 400), height
        c.create_rectangle(0, 0, w, h, fill=PANEL, width=0)
        c.create_polygon(0, 0, 112, 0, 82, h, 0, h, fill=ACCENT, width=0)
        c.create_polygon(122, 0, 134, 0, 104, h, 92, h, fill=GOLD, width=0)
        c.create_polygon(144, 0, 150, 0, 120, h, 114, h, fill=ACCENT, width=0)
        for x in range(w - 300, w + 40, 26):  # faint stripes on the right
            c.create_polygon(x, 0, x + 12, 0, x - 18, h, x - 30, h, fill="#1b1b21", width=0)
        c.create_line(0, h - 1, w, h - 1, fill=ACCENT, width=2)
        mark(c, 41, h // 2, 30)
        c.create_text(170, h // 2 - 12, text=title.upper(), anchor="w", fill=TEXT, font=TITLE_FONT)
        c.create_text(172, h // 2 + 22, text=subtitle.upper(), anchor="w", fill=GOLD, font=LABEL_FONT)

    c.bind("<Configure>", draw)
    return c


BOLT = [(0.58, 0.0), (0.22, 0.56), (0.46, 0.56), (0.34, 1.0), (0.80, 0.38), (0.55, 0.38), (0.72, 0.0)]


def mark(canvas, x, y, size):
    """The app's lightning mark, centred on (x, y)."""
    points = [(x + (px - 0.5) * size * 1.3, y + (py - 0.5) * size * 1.6) for px, py in BOLT]
    shadow = [(px + 3, py + 3) for px, py in points]
    canvas.create_polygon(*[v for p in shadow for v in p], fill="#5a0412", width=0)
    canvas.create_polygon(*[v for p in points for v in p], fill=GOLD, outline="#fff2c4", width=1)


def icon_image(size=256):
    """The app icon: a gold lightning bolt over a red slash on black."""
    from PIL import Image, ImageDraw
    big = size * 4
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = big // 7
    d.rounded_rectangle((0, 0, big - 1, big - 1), radius=r, fill=(14, 14, 18, 255))
    s = big
    d.polygon([(0.30 * s, 0), (0.62 * s, 0), (0.38 * s, s), (0.06 * s, s)], fill=(200, 16, 46, 255))
    d.polygon([(0.70 * s, 0), (0.78 * s, 0), (0.54 * s, s), (0.46 * s, s)], fill=(200, 16, 46, 255))
    bolt = [(0.12 * s + px * 0.76 * s, 0.08 * s + py * 0.84 * s) for px, py in BOLT]
    d.polygon([(px + 0.025 * s, py + 0.025 * s) for px, py in bolt], fill=(60, 0, 10, 255))
    d.polygon(bolt, fill=(232, 184, 40, 255), outline=(255, 240, 190, 255), width=max(2, s // 90))
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, big - 1, big - 1), radius=r, fill=255)
    im.putalpha(Image.composite(im.getchannel("A"), mask, mask))
    return im.resize((size, size), Image.LANCZOS)


def set_icon(root):
    from PIL import ImageTk
    root._icons = [ImageTk.PhotoImage(icon_image(n)) for n in (256, 64, 32, 16)]
    root.iconphoto(True, *root._icons)
