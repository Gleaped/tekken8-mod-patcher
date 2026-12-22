"""Colours, type, the app mark and the widget styles."""
import tkinter as tk
from tkinter import font, ttk

# Graphite surfaces with one crimson accent.
BG = "#0b0b0d"         # window
SURFACE = "#131316"    # cards, lists, text
ELEVATED = "#1c1c21"   # buttons, hover
LINE = "#26262c"       # hairlines
TEXT = "#f4f4f6"
MUTED = "#8d8d97"
FAINT = "#56565f"
ACCENT = "#d81e44"     # crimson
ACCENT_HOVER = "#ec2c53"
ACCENT_DOWN = "#b5163a"
SELECT = "#3b1422"
PICTURE = "#0e0e11"
RAISED = ELEVATED      # older name

GOOD, NEUTRAL, CAUTION, DANGER = "#3dd68c", "#8d8d97", "#f2b54a", "#ff5a5f"

UI, DISPLAY = "Segoe UI", "Segoe UI Semibold"   # replaced by the Windows 11 faces when present
TITLE_FONT = (DISPLAY, 17)
HEADING_FONT = (DISPLAY, 13)
LABEL_FONT = (DISPLAY, 8)
BUTTON_FONT = (DISPLAY, 10)
BODY_FONT = (UI, 10)
SMALL_FONT = (UI, 9)


def spaced(text):
    """Upper-case text with a little air between letters, for small labels."""
    return "\u200a".join(text.upper()).replace("\u200a \u200a", "  ")


def _fonts(root):
    global UI, DISPLAY, TITLE_FONT, HEADING_FONT, LABEL_FONT, BUTTON_FONT, BODY_FONT, SMALL_FONT
    have = set(font.families(root))
    if "Segoe UI Variable Text" in have:
        UI = "Segoe UI Variable Text"
        DISPLAY = next((f for f in ("Segoe UI Variable Display Semib", "Segoe UI Variable Display Semibold")
                        if f in have), "Segoe UI Semibold")
    TITLE_FONT, HEADING_FONT, LABEL_FONT = (DISPLAY, 17), (DISPLAY, 13), (DISPLAY, 8)
    BUTTON_FONT, BODY_FONT, SMALL_FONT = (DISPLAY, 10), (UI, 10), (UI, 9)


def _rounded(fill, size=(24, 32), radius=8, outline=None):
    """A smooth rounded rectangle, used as a stretchable button face."""
    from PIL import Image, ImageDraw, ImageTk
    k = 4
    w, h = size
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=radius * k, fill=fill,
                                         outline=outline, width=k if outline else 0)
    return ImageTk.PhotoImage(im.resize(size, Image.LANCZOS))


def _button_style(s, root, name, faces, fg, disabled_fg=FAINT, under=BG):
    images = {state: _rounded(*face) for state, face in faces.items()}
    root._theme_images += images.values()
    element = name.replace(".", "_") + ".face"
    s.element_create(element, "image", images["normal"],
                     ("disabled", images["disabled"]), ("pressed", images["pressed"]),
                     ("active", images["active"]), border=8, sticky="nsew")
    s.layout(name, [(element, {"sticky": "nsew", "children": [
        ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
    s.configure(name, foreground=fg, background=under, padding=(14, 4), font=BUTTON_FONT,
                anchor="center", width=-4)
    s.map(name, foreground=[("disabled", disabled_fg)],
          background=[(state, under) for state in ("disabled", "pressed", "active")])


def apply(root):
    """Style `root` and every window opened from it."""
    _fonts(root)
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        font.nametofont(name).configure(family=UI, size=10)
    root.configure(bg=BG)
    root.option_add("*Toplevel.background", BG)
    root.option_add("*TCombobox*Listbox.background", ELEVATED)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", SELECT)
    root.option_add("*TCombobox*Listbox.borderWidth", 0)
    root.option_add("*TCombobox*Listbox.font", BODY_FONT)
    root._theme_images = []

    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=TEXT, fieldbackground=SURFACE, bordercolor=LINE,
                lightcolor=LINE, darkcolor=LINE, troughcolor=BG, focuscolor=BG,
                selectbackground=SELECT, selectforeground=TEXT, insertcolor=TEXT, font=BODY_FONT)
    for frame, colour in (("TFrame", BG), ("Panel.TFrame", SURFACE), ("Card.TFrame", SURFACE),
                          ("Line.TFrame", LINE)):
        s.configure(frame, background=colour)
    s.configure("TLabel", background=BG, foreground=TEXT)
    s.configure("Muted.TLabel", foreground=MUTED)
    s.configure("Small.TLabel", foreground=MUTED, font=SMALL_FONT)
    s.configure("Panel.TLabel", background=SURFACE)
    s.configure("PanelMuted.TLabel", background=SURFACE, foreground=MUTED)
    s.configure("Card.TLabel", background=SURFACE)
    s.configure("CardMuted.TLabel", background=SURFACE, foreground=MUTED, font=SMALL_FONT)
    s.configure("CardTitle.TLabel", background=SURFACE, font=BUTTON_FONT)
    s.configure("Title.TLabel", font=TITLE_FONT)
    s.configure("Heading.TLabel", font=HEADING_FONT)
    s.configure("Section.TLabel", foreground=MUTED, font=LABEL_FONT)
    s.configure("CardSection.TLabel", background=SURFACE, foreground=MUTED, font=LABEL_FONT)
    s.configure("Warning.TLabel", foreground=CAUTION)
    s.configure("Empty.TLabel", background=SURFACE, foreground=FAINT, font=BODY_FONT)
    s.configure("Hint.TLabel", background=SURFACE, foreground=FAINT, font=SMALL_FONT)

    _button_style(s, root, "TButton", {
        "normal": (ELEVATED, (24, 32), 8, LINE), "active": ("#25252b", (24, 32), 8, "#33333a"),
        "pressed": ("#18181c", (24, 32), 8, LINE), "disabled": (BG, (24, 32), 8, "#1b1b20")}, TEXT)
    _button_style(s, root, "Accent.TButton", {
        "normal": (ACCENT,), "active": (ACCENT_HOVER,), "pressed": (ACCENT_DOWN,),
        "disabled": ("#2a1218",)}, "#ffffff", "#7a5560")
    _button_style(s, root, "Ghost.TButton", {
        "normal": ((0, 0, 0, 0),), "active": (ELEVATED,), "pressed": ("#18181c",),
        "disabled": ((0, 0, 0, 0),)}, MUTED)
    s.map("Ghost.TButton", foreground=[("disabled", FAINT), ("active", TEXT)])
    _button_style(s, root, "Card.TButton", {
        "normal": ("#1d1d22", (24, 32), 8, LINE), "active": ("#27272d", (24, 32), 8, "#36363d"),
        "pressed": ("#18181c", (24, 32), 8, LINE), "disabled": (SURFACE, (24, 32), 8, "#1e1e23")}, TEXT, under=SURFACE)

    s.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=TEXT,
                rowheight=34, borderwidth=0, relief="flat", font=BODY_FONT)
    s.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", TEXT)])
    root.hover_bg = "#18181c"
    s.configure("Treeview.Heading", background=SURFACE, foreground=FAINT, relief="flat",
                padding=(10, 10, 10, 8), borderwidth=0, font=LABEL_FONT)
    s.map("Treeview.Heading", background=[("active", SURFACE)], foreground=[("active", MUTED)])
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    s.layout("Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
        ("Treeitem.image", {"side": "left", "sticky": ""}),
        ("Treeitem.text", {"side": "left", "sticky": ""})]})])
    s.configure("Treeview.Item", padding=(10, 0, 0, 0))

    s.layout("Slim.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    s.configure("Slim.Vertical.TScrollbar", troughcolor=SURFACE, background="#2c2c33",
                bordercolor=SURFACE, lightcolor="#2c2c33", darkcolor="#2c2c33",
                arrowsize=7, gripcount=0, relief="flat")
    s.map("Slim.Vertical.TScrollbar", background=[("active", "#3c3c45")],
          lightcolor=[("active", "#3c3c45")], darkcolor=[("active", "#3c3c45")])
    s.configure("TScrollbar", background=ELEVATED, troughcolor=SURFACE, bordercolor=SURFACE,
                lightcolor=ELEVATED, darkcolor=ELEVATED, arrowcolor=MUTED, gripcount=0)

    s.configure("TEntry", fieldbackground=SURFACE, foreground=TEXT, padding=8)
    s.configure("Search.TEntry", fieldbackground=SURFACE, background=SURFACE, foreground=TEXT,
                bordercolor=SURFACE, lightcolor=SURFACE, darkcolor=SURFACE, padding=(32, 7, 10, 7))
    s.map("Search.TEntry", bordercolor=[("focus", "#3a3a42")], lightcolor=[("focus", "#3a3a42")],
          darkcolor=[("focus", "#3a3a42")])
    s.configure("TCombobox", fieldbackground=ELEVATED, background=ELEVATED, foreground=TEXT,
                arrowcolor=MUTED, padding=(10, 7), bordercolor=LINE, lightcolor=ELEVATED,
                darkcolor=ELEVATED, arrowsize=12)
    s.map("TCombobox", fieldbackground=[("readonly", ELEVATED)], foreground=[("readonly", TEXT)],
          selectbackground=[("readonly", ELEVATED)], selectforeground=[("readonly", TEXT)],
          bordercolor=[("focus", "#3a3a42"), ("active", "#3a3a42")])
    s.configure("TSeparator", background=LINE)


def text_box(parent, bg=SURFACE, **kw):
    """A read-only text area in the app's colours."""
    t = tk.Text(parent, wrap="word", state="disabled", padx=16, pady=12, relief="flat", bd=0,
                bg=bg, fg=TEXT, insertbackground=TEXT, selectbackground=SELECT,
                highlightthickness=0, font=BODY_FONT, spacing1=2, spacing3=2, **kw)
    t.tag_configure("title", font=BUTTON_FONT, spacing3=4)
    t.tag_configure("muted", foreground=MUTED)
    for name, colour in (("good", GOOD), ("note", NEUTRAL), ("caution", CAUTION), ("danger", DANGER)):
        t.tag_configure(name, foreground=colour)
    return t


def list_box(parent, **kw):
    return tk.Listbox(parent, bg=SURFACE, fg=TEXT, selectbackground=SELECT, selectforeground=TEXT,
                      relief="flat", bd=0, highlightthickness=0, font=BODY_FONT, **kw)


def card(parent, padding=16, **kw):
    """A flat surface for grouping, slightly lighter than the window."""
    return ttk.Frame(parent, style="Card.TFrame", padding=padding, **kw)


class AutoScrollbar(ttk.Scrollbar):
    """A slim scrollbar that hides itself while everything fits."""

    def set(self, first, last):
        if float(first) <= 0 and float(last) >= 1:
            if self.winfo_ismapped():
                self._packed = self.pack_info()
                self.pack_forget()
        elif not self.winfo_ismapped() and getattr(self, "_packed", None):
            self.pack(**self._packed)
        super().set(first, last)


def scrollbar(parent, **kw):
    return AutoScrollbar(parent, style="Slim.Vertical.TScrollbar", **kw)


def header(parent, title, kicker, height=72):
    """The window's top bar: the mark, a small kicker and the title."""
    from PIL import ImageTk
    c = tk.Canvas(parent, height=height, bg=BG, highlightthickness=0, bd=0)
    c._mark = ImageTk.PhotoImage(icon_image(40))

    def draw(_=None):
        c.delete("all")
        h = height
        c.create_image(24, h // 2, image=c._mark, anchor="w")
        c.create_text(78, h // 2 - 10, text=spaced(kicker), anchor="w", fill=ACCENT, font=LABEL_FONT)
        c.create_text(77, h // 2 + 9, text=title, anchor="w", fill=TEXT, font=TITLE_FONT)

    c.bind("<Configure>", draw)
    return c


banner = header  # older name


class Switch(tk.Canvas):
    """An on/off switch. `command(on)` runs when the user flips it."""

    W, H = 40, 22

    def __init__(self, parent, command=None, bg=SURFACE):
        super().__init__(parent, width=self.W, height=self.H, bg=bg, highlightthickness=0, bd=0,
                         cursor="hand2")
        from PIL import ImageTk
        self.command, self.on, self.enabled, self._pos = command, False, True, 0.0
        self._faces = {key: ImageTk.PhotoImage(_switch_face(*key)) for key in
                       ((False, True), (True, True), (False, False), (True, False))}
        self._knob = ImageTk.PhotoImage(_knob())
        self.bind("<Button-1>", self._click)
        self._draw()

    def set(self, on, animate=True):
        on = bool(on)
        if on == self.on:
            return
        self.on = on
        if animate and self.winfo_ismapped():
            self._slide()
        else:
            self._pos = float(on)
            self._draw()

    def enable(self, enabled):
        self.enabled = enabled
        self["cursor"] = "hand2" if enabled else ""
        self._draw()

    def _click(self, _):
        if self.enabled and self.command:
            self.command(not self.on)

    def _slide(self):
        target = float(self.on)
        self._pos = min(1.0, max(0.0, self._pos + (0.25 if target > self._pos else -0.25)))
        self._draw()
        if self._pos != target:
            self.after(12, self._slide)

    def _draw(self):
        self.delete("all")
        self.create_image(0, 0, image=self._faces[(self._pos >= 0.5, self.enabled)], anchor="nw")
        self.create_image(2 + self._pos * (self.W - self.H), 2, image=self._knob, anchor="nw")


def _switch_face(on, enabled):
    from PIL import Image, ImageDraw
    k, w, h = 4, Switch.W, Switch.H
    colour = (ACCENT if on else "#34343c") if enabled else ("#4a1a26" if on else "#222228")
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=h * k // 2, fill=colour)
    return im.resize((w, h), Image.LANCZOS)


def _knob():
    from PIL import Image, ImageDraw
    k, d = 4, Switch.H - 4
    im = Image.new("RGBA", (d * k, d * k), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((0, 0, d * k - 1, d * k - 1), fill=(250, 250, 252, 255))
    return im.resize((d, d), Image.LANCZOS)


# The mark: a lightning bolt split by a diagonal cut, silver above and crimson below.
BOLT = [(0.60, 0.14), (0.30, 0.54), (0.47, 0.54), (0.38, 0.86), (0.72, 0.44), (0.55, 0.44), (0.66, 0.14)]


def _gradient(size, top, bottom):
    from PIL import Image
    g = Image.new("RGBA", (1, 256))
    for y in range(256):
        t = y / 255
        g.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return g.resize(size, Image.BICUBIC)


def icon_image(size=256, tile=True):
    """The app mark. With `tile`, it sits on a graphite rounded square, as in the app icon."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    s = max(size, 64) * 4
    if tile:
        im = _gradient((s, s), (30, 31, 36, 255), (8, 8, 10, 255))
        glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse((0.1 * s, 0.55 * s, 0.9 * s, 1.3 * s), fill=(200, 16, 46, 70))
        im = Image.alpha_composite(im, glow.filter(ImageFilter.GaussianBlur(s * 0.14)))
    else:
        im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    bolt = Image.new("L", (s, s), 0)
    ImageDraw.Draw(bolt).polygon([(x * s, y * s) for x, y in BOLT], fill=255)
    a, b = (0, 0.66 * s), (s, 0.40 * s)
    upper = Image.new("L", (s, s), 0)
    ImageDraw.Draw(upper).polygon([(0, 0), (s, 0), b, a], fill=255)
    cut = Image.new("L", (s, s), 0)
    ImageDraw.Draw(cut).line((a, b), fill=255, width=int(s * 0.03))
    top = ImageChops.subtract(ImageChops.multiply(bolt, upper), cut)
    bottom = ImageChops.subtract(ImageChops.subtract(bolt, upper), cut)
    shadow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    shadow.putalpha(bolt.filter(ImageFilter.GaussianBlur(s * 0.025)).point(lambda v: int(v * 0.7)))
    im = Image.alpha_composite(im, ImageChops.offset(shadow, 0, int(s * 0.02)))
    silver = _gradient((s, s), (255, 255, 255, 255), (160, 162, 170, 255))
    silver.putalpha(top)
    red = _gradient((s, s), (240, 40, 70, 255), (150, 10, 32, 255))
    red.putalpha(bottom)
    im = Image.alpha_composite(Image.alpha_composite(im, silver), red)
    if tile:
        r = int(s * 0.225)
        edge = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ImageDraw.Draw(edge).rounded_rectangle((2, 2, s - 3, s - 3), radius=r,
                                               outline=(255, 255, 255, 34), width=int(s * 0.006))
        im = Image.alpha_composite(im, edge)
        mask = Image.new("L", (s, s), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, s - 1, s - 1), radius=r, fill=255)
        im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
    return im.resize((size, size), Image.LANCZOS)


class Activity(tk.Canvas):
    """A hairline that shows a sliding crimson glint while work is running."""

    def __init__(self, parent):
        super().__init__(parent, height=1, bg=LINE, highlightthickness=0, bd=0)
        self.glint = self.create_rectangle(0, 0, 0, 1, fill=ACCENT, width=0, state="hidden")
        self.job, self.t = None, 0.0

    def start(self):
        if not self.job:
            self.t = 0.0
            self.itemconfigure(self.glint, state="normal")
            self._step()

    def stop(self):
        if self.job:
            self.after_cancel(self.job)
            self.job = None
        self.itemconfigure(self.glint, state="hidden")

    def _step(self):
        w = max(self.winfo_width(), 1)
        size = w * 0.22
        x = (self.t % 1.0) * (w + size) - size
        self.coords(self.glint, x, 0, x + size, 1)
        self.t += 0.012
        self.job = self.after(16, self._step)


def search_icon(size=14, colour=FAINT):
    """A small magnifying glass, drawn smooth."""
    from PIL import Image, ImageDraw, ImageTk
    k = 4
    s = size * k
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((1.0 * k, 1.0 * k, 10 * k, 10 * k), outline=colour, width=int(1.6 * k))
    d.line((8.6 * k, 8.6 * k, 12.8 * k, 12.8 * k), fill=colour, width=int(1.8 * k))
    return ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))


def dark_title(window):
    """Give a window a dark Windows title bar in the app's own colour."""
    import ctypes
    import sys
    if sys.platform != "win32":
        return
    window.update_idletasks()
    try:
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
        set_attr = ctypes.windll.dwmapi.DwmSetWindowAttribute
        bgr = lambda c: int(c[5:7] + c[3:5] + c[1:3], 16)
        for attr, value in ((20, 1), (35, bgr(BG)), (36, bgr(TEXT)), (34, bgr(BG))):
            v = ctypes.c_int(value)
            set_attr(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
    except (AttributeError, OSError):
        pass  # older Windows keeps its own title bar


def set_icon(root):
    from PIL import ImageTk
    root._icons = [ImageTk.PhotoImage(icon_image(n)) for n in (256, 64, 32, 16)]
    root.iconphoto(True, *root._icons)
