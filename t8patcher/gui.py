"""The app window."""
import queue
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from PIL import Image, ImageDraw, ImageTk

from . import menu, slots, startscreen, theme
from .check import CRASH, LABELS, NOTE, OK, WARN, character, check, open_mods, saved_label
from .game import Game, find_game
from .iostore import ContainerError, has_oodle
from .manage import Manager, ManageError, unpack
from .pictures import KINDS, nearby, slot_picture

COLOURS = {OK: theme.GOOD, NOTE: theme.NEUTRAL, WARN: theme.CAUTION, CRASH: theme.DANGER}
TAGS = {OK: "good", NOTE: "note", WARN: "caution", CRASH: "danger"}
NO_OODLE = ("Costume slots, the continue screen and the game's pictures need the Oodle library. "
            "Put oo2core_8_win64.dll next to the app and restart it.")
LARGE, SMALL = (236, 280), (112, 152)


def details(report):
    """What was found in a mod, as (text, style) pieces for a text box."""
    out = [(report.path.name + "\n", "title"),
           (LABELS[report.level], TAGS[report.level]), (f"  ·  {report.packages} assets\n", "muted")]
    if report.places:
        out.append(("Costume  ", "muted"))
        out.append(("; ".join(report.places) + "\n", None))
    elif report.characters:
        count = f"{len(report.characters)} characters: " if len(report.codes) > 1 else ""
        out.append(("Changes  ", "muted"))
        out.append((count + ", ".join(report.characters) + "\n", None))
    for line in getattr(report, "order", ()):
        out.append(("\n" + line + "\n", None))
    for f in report.findings:
        out.append(("\n" + f.text, TAGS.get(f.level) if f.level >= WARN else None))
        if f.fixable:
            out.append(("  Repair can fix this.", "muted"))
        out.append(("\n", None))
    return out


def photo(image, size):
    """A PhotoImage of exactly `size`, with the picture centred."""
    canvas = Image.new("RGBA", size, theme.PICTURE)
    if image:
        image = image.copy()
        image.thumbnail(size)
        canvas.alpha_composite(image, ((size[0] - image.width) // 2, (size[1] - image.height) // 2))
    else:
        d = ImageDraw.Draw(canvas)
        cx, cy = size[0] // 2, size[1] // 2
        r = min(size) // 9
        d.rounded_rectangle((cx - r, cy - r, cx + r, cy + r), radius=r // 3, outline="#2a2a31", width=2)
        d.line((cx - r // 2, cy + r // 3, cx - r // 6, cy - r // 6, cx + r // 6, cy + r // 6,
                cx + r // 2, cy - r // 3), fill="#2a2a31", width=2)
    return ImageTk.PhotoImage(canvas)


def dot(colour, size=8):
    """A small round status light."""
    k = 4
    im = Image.new("RGBA", (size * k + 8 * k, size * k), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((0, 0, size * k - 1, size * k - 1), fill=colour)
    return ImageTk.PhotoImage(im.resize((size + 8, size), Image.LANCZOS))


def can_move(report):
    return len(report.slots) == 1


HEADINGS = {"#0": "MOD", "status": "STATUS", "who": "COSTUME"}
SORT_KEYS = {"#0": lambda r: r.path.stem.lower(),
             "status": lambda r: (-r.level, r.path.stem.lower()),
             "who": lambda r: (who(r).lower(), r.path.stem.lower())}


def make_tree(parent, on_sort=None, **kw):
    frame = theme.card(parent, padding=(2, 2, 6, 2))
    tree = ttk.Treeview(frame, columns=("status", "who"), **kw)
    for (col, title), width, stretch in zip(HEADINGS.items(), (340, 140, 210), (True, False, True)):
        tree.heading(col, text=theme.spaced(title), anchor="w",
                     command=(lambda c=col: on_sort(c)) if on_sort else "")
        tree.column(col, width=width, anchor="w", stretch=stretch)
    tree.dots = {level: dot(colour) for level, colour in COLOURS.items()}
    for level, colour in COLOURS.items():
        tree.tag_configure(str(level), image=tree.dots[level])
    tree.tag_configure("hover", background="#18181c")
    tree.hovered = ""

    def hover(event):
        row = tree.identify_row(event.y) if event else ""
        row = "" if row in tree.selection() else row
        if row != tree.hovered:
            if tree.hovered and tree.exists(tree.hovered):
                tree.item(tree.hovered, tags=[t for t in tree.item(tree.hovered, "tags") if t != "hover"])
            if row:
                tree.item(row, tags=[*tree.item(row, "tags"), "hover"])
            tree.hovered = row

    tree.bind("<Motion>", hover)
    tree.bind("<Leave>", lambda _: hover(None))
    tree.bind("<<TreeviewSelect>>", lambda _: hover(None), add=True)
    bar = theme.scrollbar(frame, command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y", pady=(36, 6))
    tree.pack(side="left", fill="both", expand=True)
    return frame, tree


def fill(tree, reports):
    tree.delete(*tree.get_children())
    tree.hovered = ""
    for r in reports:
        tree.insert("", "end", iid=str(r.path), text=r.path.stem, tags=(str(r.level),),
                    values=(LABELS[r.level], who(r)))


def who(report):
    if report.places:
        return "; ".join(report.places)
    if len(report.codes) > 3:
        return f"{len(report.codes)} characters"
    return ", ".join(report.characters)


def write(box, content):
    """Show `content` (text, or (text, style) pieces) in a read-only text box."""
    box["state"] = "normal"
    box.delete("1.0", "end")
    for text, style in ([(content, "muted")] if isinstance(content, str) else content):
        box.insert("end", text, style or ())
    box["state"] = "disabled"


class Preview(ttk.Frame):
    """The picture beside a list."""

    def __init__(self, parent):
        super().__init__(parent, style="Card.TFrame", padding=16)
        ttk.Label(self, text=theme.spaced("Preview"), style="CardSection.TLabel").pack(anchor="w", pady=(0, 10))
        self.picture = tk.Label(self, bg=theme.PICTURE, bd=0)
        self.picture.pack()
        self.caption = ttk.Label(self, wraplength=LARGE[0], justify="left", style="CardMuted.TLabel")
        self.caption.pack(anchor="w", pady=(10, 0))
        self.clear()

    def set(self, image, caption):
        self.image = photo(image, LARGE)
        self.picture["image"] = self.image
        self.caption["text"] = caption

    def clear(self):
        self.set(None, "Select a mod to see its costume.")

    def show(self, game, report, own):
        if own:
            self.set(own, "Picture of this mod.")
        elif report.slots:
            self.set(slot_picture(game, *report.slots[0]),
                     f"The game's own {report.places[0]}, which this mod replaces. "
                     "Add a picture of the mod with Picture.")
        else:
            self.set(None, "No picture of this mod." if has_oodle() else NO_OODLE)


class SlotRow(ttk.Frame):
    """The character's four costume slots as pictures to choose from."""

    def __init__(self, parent, game, chosen):
        super().__init__(parent, padding=(0, 8))
        self.game, self.chosen = game, chosen
        self.value, self.images = tk.StringVar(), []
        self.title = ttk.Label(self, wraplength=620, style="Muted.TLabel")
        self.title.pack(anchor="w", pady=(0, 8))
        self.row = ttk.Frame(self)
        self.row.pack(anchor="w")

    def show(self, report, current=None):
        for w in self.row.winfo_children():
            w.destroy()
        self.images = []
        if report is None:
            self.title["text"] = ""
            return
        if not can_move(report):
            self.title["text"] = NO_OODLE if not has_oodle() else (
                "This file covers several costumes, so it stays as made." if report.slots
                else "This file is not tied to one costume slot.")
            return
        code, source = report.slots[0]
        self.title["text"] = f"{character(code)}  ·  made for {slots.label(self.game, code, source)}"
        self.value.set(current or source)
        for slot in slots.slots(self.game, code):
            image = photo(slot_picture(self.game, code, slot), SMALL)
            self.images.append(image)
            tk.Radiobutton(self.row, image=image, text=slots.label(self.game, code, slot),
                           compound="top", indicatoron=False, selectcolor=theme.ACCENT, bd=0,
                           bg=theme.ELEVATED, fg=theme.TEXT, activebackground="#26262c",
                           activeforeground=theme.TEXT, font=theme.SMALL_FONT, padx=3, pady=3,
                           relief="flat", offrelief="flat", overrelief="flat", cursor="hand2",
                           highlightthickness=0, variable=self.value, value=slot,
                           command=lambda: self.chosen(self.value.get())).pack(side="left", padx=(0, 8))


def dialog_buttons(parent, ok_text, ok, cancel):
    row = ttk.Frame(parent, padding=(24, 16, 24, 20))
    row.ok = ttk.Button(row, text=ok_text, command=ok, style="Accent.TButton")
    row.ok.pack(side="right")
    ttk.Button(row, text="Cancel", command=cancel, style="Ghost.TButton").pack(side="right", padx=8)
    return row


def ask(app, heading, text, ok_text=None, kicker=None):
    """A small dialog in the app's style. With ok_text it asks, and returns True on yes."""
    w = tk.Toplevel(app)
    w.title(app.title())
    w.resizable(False, False)
    answer = []
    body = ttk.Frame(w, padding=(24, 22, 24, 0))
    body.pack(fill="x")
    ttk.Frame(body, width=400, height=0).pack()
    if kicker:
        ttk.Label(body, text=theme.spaced(kicker), style="Section.TLabel").pack(anchor="w")
    ttk.Label(body, text=heading, font=theme.HEADING_FONT, wraplength=420).pack(anchor="w", pady=(2, 8))
    ttk.Label(body, text=text, style="Muted.TLabel", wraplength=420, justify="left").pack(anchor="w")
    if ok_text:
        row = dialog_buttons(w, ok_text, lambda: (answer.append(True), w.destroy()), w.destroy)
    else:
        row = ttk.Frame(w, padding=(24, 16, 24, 20))
        ttk.Button(row, text="OK", command=w.destroy, style="Accent.TButton").pack(side="right")
    row.pack(fill="x")
    w.bind("<Escape>", lambda _: w.destroy())
    w.bind("<Return>", lambda _: (answer.append(bool(ok_text)), w.destroy()))
    w.transient(app)
    place_over(w, app)
    w.grab_set()
    w.focus_set()
    app.wait_window(w)
    return bool(answer)


def tell(app, heading, text):
    ask(app, heading, text, kicker="Something went wrong")


def place_over(window, app):
    """Centre a dialog over the main window."""
    theme.dark_title(window)
    window.update_idletasks()
    x = app.winfo_rootx() + (app.winfo_width() - window.winfo_reqwidth()) // 2
    y = app.winfo_rooty() + (app.winfo_height() - window.winfo_reqheight()) // 3
    window.geometry(f"+{max(x, 0)}+{max(y, 0)}")


class App(tk.Tk):
    def __init__(self, folder=None):
        super().__init__()
        self.title("Tekken 8 Mod Patcher")
        theme.apply(self)
        theme.set_icon(self)
        theme.dark_title(self)
        self.geometry("1240x800")
        self.minsize(1060, 780)
        self.reports, self.manager, self.screen_name = {}, None, None
        self.results = queue.Queue()
        self.buttons = []

        top = ttk.Frame(self)
        top.pack(fill="x")
        theme.header(top, "Mod Patcher", "Tekken 8").pack(side="left", fill="x", expand=True)
        self.folder = tk.StringVar(value=str(folder or find_game() or ""))
        place = ttk.Frame(top, padding=(0, 0, 24, 0))
        place.pack(side="right")
        browse = ttk.Button(place, text="Change", command=self.browse, style="Ghost.TButton")
        browse.pack(side="right", padx=(8, 0))
        self.buttons.append(browse)
        ttk.Label(place, textvariable=self.folder, style="Small.TLabel").pack(side="right")
        self.activity = theme.Activity(self)
        self.activity.pack(fill="x")

        foot = ttk.Frame(self, padding=(24, 10, 24, 12))
        foot.pack(side="bottom", fill="x")
        self.summary = ttk.Frame(foot)
        self.summary.pack(side="left")
        self.status = ttk.Label(foot, style="Small.TLabel")
        self.status.pack(side="right")

        bar = ttk.Frame(self, padding=(24, 18, 24, 16))
        bar.pack(fill="x")
        groups = (
            (("Install mod…", self.install_file, "Accent.TButton"),
             ("From folder…", self.install_folder, "TButton")),
            (("Repair", self.fix, "TButton"), ("Change slot…", self.change_slot, "TButton"),
             ("Picture…", self.choose_picture, "TButton")),
            (("Remove", self.remove, "TButton"), ("Remove all…", self.clear, "TButton"),
             ("Undo", self.undo, "TButton")),
        )
        self.named = {}
        for group in groups:
            for label, command, style in group:
                b = ttk.Button(bar, text=label, command=command, style=style)
                b.pack(side="left", padx=(0, 8))
                self.buttons.append(b)
                self.named[label.rstrip("…")] = b
            ttk.Frame(bar, width=16).pack(side="left")
        b = ttk.Button(bar, text="Check again", command=self.refresh, style="Ghost.TButton")
        b.pack(side="right")
        self.buttons.append(b)

        body = ttk.Frame(self, padding=(24, 0, 24, 0))
        body.pack(fill="both", expand=True)
        side = ttk.Frame(body, padding=(16, 0, 0, 0))
        side.pack(side="right", fill="y")
        self.game_card(side).pack(side="bottom", fill="x", pady=(16, 0))
        self.preview = Preview(side)
        self.preview.pack(fill="x")

        main = ttk.Frame(body)
        main.pack(side="left", fill="both", expand=True)
        self.text = theme.text_box(main, height=6)
        self.text.pack(side="bottom", fill="x", pady=(16, 0))
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self.show_list())
        find = ttk.Entry(main, textvariable=self.search, style="Search.TEntry", font=theme.BODY_FONT)
        find.pack(fill="x", pady=(0, 10))
        glass = theme.search_icon()
        icon = ttk.Label(main, image=glass, style="Hint.TLabel")
        icon.image = glass
        icon.place(in_=find, x=12, rely=0.5, anchor="w")
        hint = ttk.Label(main, text="Filter by mod or character", style="Hint.TLabel")
        hint.place(in_=find, x=34, rely=0.5, anchor="w")
        for w in (icon, hint):
            w.bind("<Button-1>", lambda _: find.focus_set())
        self.search.trace_add("write", lambda *_: hint.place_forget() if self.search.get()
                              else hint.place(in_=find, x=34, rely=0.5, anchor="w"))
        self.bind("<Control-f>", lambda _: (find.focus_set(), find.select_range(0, "end")))
        find.bind("<Escape>", lambda _: (self.search.set(""), self.tree.focus_set()))
        self.sort = ("#0", False)
        frame, self.tree = make_tree(main, on_sort=self.sort_by)
        frame.pack(fill="both", expand=True)
        self.empty = ttk.Label(frame, style="Empty.TLabel", justify="center")
        self.tree.bind("<<TreeviewSelect>>", self.on_select, add=True)
        self.tree.bind("<Delete>", lambda _: self.remove())
        self.bind("<F5>", lambda _: self.refresh())
        self.bind("<Control-z>", lambda _: self.undo())
        self.bind("<Control-o>", lambda _: self.install_file())
        self.after(100, self.refresh if self.folder.get() else self.browse)

    def game_card(self, parent):
        box = theme.card(parent)
        ttk.Label(box, text=theme.spaced("Game"), style="CardSection.TLabel").pack(anchor="w", pady=(0, 10))
        row = ttk.Frame(box, style="Card.TFrame")
        row.pack(fill="x")
        words = ttk.Frame(row, style="Card.TFrame")
        words.pack(side="left", fill="x", expand=True)
        ttk.Label(words, text="Continue screen", style="CardTitle.TLabel").pack(anchor="w")
        self.screen_note = ttk.Label(words, style="CardMuted.TLabel")
        self.screen_note.pack(anchor="w")
        b = ttk.Button(row, text="Change…", command=self.change_screen, style="Card.TButton")
        b.pack(side="right")
        self.buttons.append(b)
        ttk.Frame(box, height=1, style="Line.TFrame").pack(fill="x", pady=12)
        row = ttk.Frame(box, style="Card.TFrame")
        row.pack(fill="x")
        words = ttk.Frame(row, style="Card.TFrame")
        words.pack(side="left", fill="x", expand=True)
        ttk.Label(words, text="Skip opening videos", style="CardTitle.TLabel").pack(anchor="w")
        self.videos_note = ttk.Label(words, style="CardMuted.TLabel", wraplength=210)
        self.videos_note.pack(anchor="w")
        self.videos = theme.Switch(row, command=self.toggle_videos)
        self.videos.pack(side="right")
        return box

    # background work ---------------------------------------------------

    def busy(self, on):
        self.working = on
        for b in self.buttons:
            b["state"] = "disabled" if on else "normal"
        self.videos.enable(not on)
        self["cursor"] = "watch" if on else ""
        (self.activity.start if on else self.activity.stop)()
        if not on:
            self.update_buttons()

    def update_buttons(self):
        """Grey out what cannot be used right now."""
        if getattr(self, "working", False):
            return
        picked = self.tree.selection()
        one = len(picked) == 1
        wanted = {
            "Repair": any(r.fixable for r in self.reports.values()),
            "Change slot": one and can_move(self.reports[picked[0]]),
            "Picture": one, "Remove": bool(picked), "Remove all": bool(self.manager),
            "Undo": bool(self.manager) and bool(self.manager.history()),
        }
        for name, ok in wanted.items():
            self.named[name]["state"] = "normal" if ok else "disabled"

    def run_job(self, message, job, then):
        """Run job() on a thread, then then(result) on the window's thread."""
        if getattr(self, "_say", None):
            self.after_cancel(self._say)
            self._say = None
        self.status["text"] = message
        self.busy(True)

        def work():
            try:
                self.results.put((job(), None))
            except Exception as e:  # shown to the user below
                self.results.put((None, e))

        def poll():
            try:
                result, error = self.results.get_nowait()
            except queue.Empty:
                self.after(50, poll)
                return
            self.busy(False)
            self.status["text"] = ""
            if error:
                tell(self, "That did not work", str(error) or type(error).__name__)
            else:
                then(result)

        threading.Thread(target=work, daemon=True).start()
        poll()

    def scan(self, folder=None):
        if self.manager is None:
            self.manager = Manager(Game(folder))
        game = self.manager.game
        paths = game.installed()
        others = open_mods(paths)
        reports = [check(game, p, others) for p in paths]
        self.screen_name = self.read_screen()
        return reports

    def read_screen(self):
        """Who is on the continue screen, for people."""
        try:
            old = self.manager.screens()
            now = menu.read(old[0]) if old else None
        except (ContainerError, OSError):
            return None
        if not now or now.code == menu.STOCK:
            return "The game's own choice"
        return character(now.code) + (f", {saved_label(now.saved)}" if now.saved else "")

    def show(self, reports):
        self.reports = {str(r.path): r for r in reports}
        self.show_list()
        self.show_summary(reports)
        self.preview.clear()
        self.show_videos()
        self.screen_note["text"] = self.screen_name or ("Needs the Oodle library" if not has_oodle() else "")
        self.write("Select a mod to see what was found." if reports else
                   "No mods installed yet. Choose Install mod to add one.")

    def sort_by(self, col):
        """Sort by a column; choosing it again reverses the order."""
        last, back = self.sort
        self.sort = (col, not back if col == last else False)
        for c, title in HEADINGS.items():
            mark = ("  \u2193" if self.sort[1] else "  \u2191") if c == col else ""
            self.tree.heading(c, text=theme.spaced(title) + mark)
        self.show_list()

    def show_list(self):
        words = self.search.get().lower().split()
        col, back = self.sort
        shown = sorted((r for r in self.reports.values()
                        if all(w in (r.path.stem + " " + who(r)).lower() for w in words)),
                       key=SORT_KEYS[col], reverse=back)
        kept = self.tree.selection()
        fill(self.tree, shown)
        if shown or not self.manager:
            self.empty.place_forget()
        else:
            self.empty["text"] = ("No mods match the filter." if self.reports else
                                  "No mods installed yet.\nChoose Install mod to add one.")
            self.empty.place(relx=0.5, rely=0.45, anchor="center")
        kept = [k for k in kept if self.tree.exists(k)]
        if kept:
            self.tree.selection_set(kept)
            self.tree.see(kept[0])
        self.update_buttons()

    def show_summary(self, reports):
        for w in self.summary.winfo_children():
            w.destroy()
        bad = sum(r.level == CRASH for r in reports)
        fixable = sum(r.fixable for r in reports)
        parts = [(theme.MUTED, f"{len(reports)} installed")]
        parts.append((theme.DANGER if bad else theme.GOOD,
                      f"{bad} crash risk" if bad else "No crash risk"))
        if fixable:
            parts.append((theme.CAUTION, f"{fixable} can be repaired"))
        self.summary.dots = []
        for colour, text in parts:
            image = dot(colour, 7)
            self.summary.dots.append(image)
            ttk.Label(self.summary, image=image, text=text, compound="left",
                      style="Small.TLabel").pack(side="left", padx=(0, 18))

    def change(self, message, job, done=None):
        """Run a change, then check everything again and say what happened."""
        def then(result):
            self.show(result[1])
            if done:
                self.say(done + ("" if done == "Undone." else "   Ctrl+Z undoes it."))

        self.run_job(message, lambda: (job(), self.scan()), then)

    def say(self, text, seconds=6):
        """A short note in the footer that clears itself."""
        self.status["text"] = text
        if getattr(self, "_say", None):
            self.after_cancel(self._say)
        self._say = self.after(seconds * 1000, lambda: self.status.configure(text=""))

    # buttons -----------------------------------------------------------

    def write(self, content):
        write(self.text, content)

    def on_select(self, _=None):
        picked = self.tree.selection()
        self.update_buttons()
        if picked:
            pieces = []
            for n, p in enumerate(picked):
                pieces += ([("\n\n", None)] if n else []) + details(self.reports[p])
            self.write(pieces)
            show_preview(self.preview, self.manager, self.reports[picked[0]],
                         self.manager.pictures.get(picked[0]))

    def one(self):
        picked = self.tree.selection()
        if len(picked) != 1:
            self.say("Select one mod first.")
            return None
        return self.reports[picked[0]]

    def browse(self):
        folder = filedialog.askdirectory(title="Choose the TEKKEN 8 folder")
        if folder:
            self.folder.set(folder)
            self.manager = None
            self.refresh()

    def refresh(self):
        if self.folder.get():
            folder = self.folder.get()  # window values are only read on the window's thread
            self.run_job("Checking mods…", lambda: self.scan(folder), self.show)

    def fix(self):
        """Repair the selected mods, or every mod if none is selected."""
        paths = [p for p in self.tree.selection() or self.reports if self.reports[p].fixable]
        if not paths:
            self.say("Nothing here needs a repair.")
            return
        self.change("Repairing…", lambda: self.manager.repair(paths), "Repaired.")

    def change_slot(self):
        report = self.one()
        if report and can_move(report):
            SlotDialog(self, report)
        elif report:
            self.say(NO_OODLE if not has_oodle() else "This mod is not tied to one costume slot.")

    def choose_picture(self):
        report = self.one()
        path = report and filedialog.askopenfilename(
            title="Choose a picture", filetypes=[("Pictures", " ".join("*" + k for k in KINDS))])
        if path:
            try:
                self.manager.pictures.set(report.path, path)
            except (OSError, Image.DecompressionBombError) as e:
                tell(self, "That picture could not be opened", str(e))
            self.on_select()

    def change_screen(self):
        if not has_oodle():
            self.say(NO_OODLE)
        elif self.manager:
            ScreenDialog(self)

    def remove(self):
        paths = self.tree.selection()
        if not paths:
            return
        names = "\n".join(Path(p).stem for p in paths[:8]) + ("\n…" if len(paths) > 8 else "")
        many = f"{len(paths)} mods" if len(paths) > 1 else "this mod"
        if ask(self, f"Remove {many}?", names + f"\n\nUndo can put {'them' if len(paths) > 1 else 'it'} back.", "Remove", kicker="Remove"):
            self.change("Removing…", lambda: [self.manager.remove(p) for p in paths], "Removed.")

    def clear(self):
        if not self.manager:
            return
        found = startscreen.look(self.manager.game.folder)
        count = len(self.reports)
        lines = [f"Every mod ({count}) is moved to a backup folder." if count else "No mods are installed."]
        if found.original:
            lines.append("The game's own start screen picture goes back.")
        if found.addons:
            lines.append("Wallpaper Studio's Tekken 8 add-on is switched off.")
        if found.launch:
            lines.append("Steam is open, so its launch option stays, but it will find no picture to use. "
                         "Clear the TEKKEN 8 launch options in Steam to remove it."
                         if found.steam_running else
                         "The Steam launch option that changes the start screen is cleared.")
        if not count and not found.changed:
            tell(self, "Nothing to remove", "No mods are installed and the start screen is the game's own.")
            return
        lines.append("The opening videos setting and tools such as OpenDojo stay as they are.")
        if not ask(self, "Back up and remove all mods?", "\n".join(lines) + "\n\nUndo puts it all back.",
                   "Remove all", kicker="Remove all"):
            return

        def done(result):
            self.show(result[1])
            left = "   Clear the launch options in Steam too." if result[0]["launch_left"] else ""
            self.say("All mods removed and backed up." + left + "   Ctrl+Z undoes it.", 10)

        self.run_job("Backing up and removing all mods…", lambda: (self.manager.clear(found), self.scan()), done)

    def show_videos(self):
        try:
            on = bool(self.manager) and self.manager.skipping_videos()
        except OSError:
            on = False
        self.videos.set(on)
        self.videos_note["text"] = ("Starts on the continue screen" if on
                                    else "Plays the logo and opening movie")

    def toggle_videos(self, on):
        if self.manager:
            self.videos.set(on)
            self.run_job("Changing the opening videos…", lambda: self.manager.skip_videos(on),
                         lambda _: self.show_videos())

    def undo(self):
        self.change("Undoing…", lambda: self.manager.undo(), "Undone.")

    def install_file(self):
        path = filedialog.askopenfilename(
            title="Choose a mod", filetypes=[("Mods", "*.zip *.rar *.7z *.utoc *.pak")])
        if path:
            self.install(path)

    def install_folder(self):
        path = filedialog.askdirectory(title="Choose a folder with mod files")
        if path:
            self.install(path)

    def install(self, source):
        if self.manager is None:
            return
        tmp = tempfile.TemporaryDirectory()

        def look():
            game, paths = self.manager.game, unpack(source, tmp.name)
            others = open_mods([*game.installed(), *paths])
            found = [check(game, p, others) for p in paths]
            order = self.manager.preview(paths)
            for r in found:
                r.order = order.get(r.path, [])
            return found, {str(r.path): nearby(r.path, source, tmp.name) for r in found}

        self.run_job("Reading the mod…", look, lambda found: Picker(self, *found, tmp))


def show_preview(preview, manager, report, own):
    try:
        preview.show(manager.game, report, own)
    except (ContainerError, OSError) as e:
        preview.set(None, f"The game's picture could not be read: {e}")


class SlotDialog(tk.Toplevel):
    """Moves an installed costume to another slot."""

    def __init__(self, app, report):
        super().__init__(app)
        self.app, self.report = app, report
        self.title("Change costume slot")
        self.resizable(False, False)
        body = ttk.Frame(self, padding=(24, 22, 24, 0))
        body.pack(fill="x")
        ttk.Label(body, text=theme.spaced("Change slot"), style="Section.TLabel").pack(anchor="w")
        ttk.Label(body, text=report.path.stem, font=theme.HEADING_FONT).pack(anchor="w", pady=(2, 0))
        self.slots = SlotRow(body, app.manager.game, lambda _: None)
        self.slots.pack(fill="x", pady=(6, 0))
        self.slots.show(report)
        others = app.manager.companions(report.path)
        if others:
            ttk.Label(body, wraplength=620, style="Small.TLabel", text=(
                "These mods change parts of this costume and move with it: "
                + ", ".join(p.stem for p in others))).pack(anchor="w", pady=(4, 0))
        self.note = ttk.Label(body, wraplength=620, style="Warning.TLabel", font=theme.SMALL_FONT)
        self.note.pack(anchor="w", pady=(6, 0))
        self.slots.value.trace_add("write", lambda *_: self.on_choose())
        self.on_choose()
        dialog_buttons(self, "Change slot", self.apply, self.destroy).pack(fill="x")
        self.bind("<Escape>", lambda _: self.destroy())
        self.transient(app)
        place_over(self, app)
        self.grab_set()

    def on_choose(self):
        target = self.slots.value.get()
        try:
            there = self.app.manager.occupants(self.report.path, target) if target else []
        except ManageError:
            there = []
        self.note["text"] = ("Already made for that slot: " + ", ".join(p.stem for p in there)
                             + ". The moved costume is shown instead, and stays undoable.") if there else ""

    def apply(self):
        app, path, target = self.app, self.report.path, self.slots.value.get()
        same = target == self.report.slots[0][1]
        self.destroy()
        if not same:
            app.change("Changing slot…", lambda: app.manager.change_slot(path, target), "Slot changed.")


class ScreenDialog(tk.Toplevel):
    """Chooses the character on the continue screen and what they wear."""

    def __init__(self, app):
        super().__init__(app)
        self.app, game = app, app.manager.game
        self.title("Continue screen")
        self.resizable(False, False)
        self.codes = sorted(menu.characters(game), key=character)
        old = app.manager.screens()
        now = (menu.read(old[0]) if old else None) or menu.Choice(menu.STOCK)

        dialog_buttons(self, "Apply", self.apply, self.destroy).pack(side="bottom", fill="x")
        self.preview = Preview(self)
        self.preview.pack(side="right", fill="y", padx=(0, 24), pady=(22, 0))
        left = ttk.Frame(self, padding=(24, 22, 20, 0))
        left.pack(side="left", fill="both", expand=True)
        ttk.Label(left, text=theme.spaced("Continue screen"), style="Section.TLabel").pack(anchor="w")
        ttk.Label(left, text="Who greets you", font=theme.HEADING_FONT).pack(anchor="w", pady=(2, 14))
        box = theme.card(left, padding=(2, 6, 4, 6))
        box.pack(fill="both", expand=True)
        self.list = theme.list_box(box, exportselection=False, activestyle="none", width=32, height=13)
        self.list.insert("end", *(character(c) + ("  (the game's own)" if c == menu.STOCK else "")
                                  for c in self.codes))
        bar = theme.scrollbar(box, command=self.list.yview)
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.list.pack(side="left", fill="both", expand=True, padx=(10, 0))

        ttk.Label(left, text=theme.spaced("Costume"), style="Section.TLabel").pack(anchor="w", pady=(16, 6))
        self.saved = ttk.Combobox(left, state="readonly", font=theme.BODY_FONT, values=[
            saved_label(n).capitalize() for n in (None, *menu.SAVED)])
        self.saved.current(now.saved or 0)
        self.saved.pack(fill="x")
        ttk.Label(left, wraplength=300, style="Small.TLabel", text=(
            "This screen can only show a costume saved in the game's own customization menu. "
            "To show one of the four standard costumes, save it there first, then choose its "
            "number here.")).pack(anchor="w", pady=(8, 0))

        self.now = now
        self.list.bind("<<ListboxSelect>>", self.on_select)
        self.list.bind("<Double-Button-1>", lambda _: self.apply())
        self.list.selection_set(self.codes.index(now.code))
        self.list.see(self.codes.index(now.code))
        self.on_select()
        self.bind("<Escape>", lambda _: self.destroy())
        self.bind("<Return>", lambda _: self.apply())
        self.transient(app)
        place_over(self, app)
        self.grab_set()
        self.list.focus_set()

    def choice(self):
        return menu.Choice(self.codes[self.list.curselection()[0]], self.saved.current() or None)

    def on_select(self, _=None):
        code, game = self.choice().code, self.app.manager.game
        try:
            first = slots.slots(game, code)[:1]
            self.preview.set(first and slot_picture(game, code, first[0]), character(code))
        except (ContainerError, OSError) as e:
            self.preview.set(None, f"The game's picture could not be read: {e}")

    def apply(self):
        app, choice = self.app, self.choice()
        self.destroy()
        if choice != self.now:
            app.change("Changing the continue screen…", lambda: app.manager.set_screen(choice),
                       "Continue screen changed.")


class Picker(tk.Toplevel):
    """Shows what a download contains, then installs the chosen files and slots."""

    def __init__(self, app, reports, pictures, tmp):
        super().__init__(app)
        self.app, self.tmp, self.pictures = app, tmp, pictures
        self.reports, self.targets = {str(r.path): r for r in reports}, {}
        self.title("Install")
        self.geometry(f"1180x{820 if len(reports) > 8 else 720}")
        self.minsize(980, 620)
        head = ttk.Frame(self, padding=(24, 22, 24, 14))
        head.pack(fill="x")
        ttk.Label(head, text=theme.spaced("Install"), style="Section.TLabel").pack(anchor="w")
        ttk.Label(head, text=f"{len(reports)} file{'s' * (len(reports) != 1)} found",
                  font=theme.HEADING_FONT).pack(anchor="w", pady=(2, 4))
        ttk.Label(head, wraplength=1100, style="Small.TLabel", text=(
            "Ctrl+click picks several and Ctrl+A picks all. Files for the same costume are usually "
            "alternatives, so choose one. Load order is set for you.")).pack(anchor="w")
        row = dialog_buttons(self, "Install", self.install, self.close)
        row.pack(side="bottom", fill="x")
        self.ok = row.ok
        self.slots = SlotRow(self, app.manager.game, self.choose)
        self.slots.configure(padding=(24, 4, 24, 0))
        self.slots.pack(side="bottom", fill="x")
        middle = ttk.Frame(self, padding=(24, 0))
        middle.pack(fill="both", expand=True)
        side = ttk.Frame(middle, padding=(16, 0, 0, 0))
        side.pack(side="right", fill="y")
        self.preview = Preview(side)
        self.preview.pack()
        self.text = theme.text_box(middle, height=5)
        self.text.pack(side="bottom", fill="x", pady=(16, 0))
        frame, self.tree = make_tree(middle, selectmode="extended")
        frame.pack(fill="both", expand=True)
        fill(self.tree, reports)
        self.tree.bind("<<TreeviewSelect>>", self.on_select, add=True)
        if len(reports) == 1:
            self.tree.selection_set(str(reports[0].path))
        self.on_select()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _: self.close())
        self.bind("<Control-a>", lambda _: (self.tree.selection_set(self.tree.get_children()), "break")[1])
        self.transient(app)
        place_over(self, app)
        self.grab_set()

    def on_select(self, _=None):
        """Preview the file clicked last; its slot is the one being chosen."""
        picked = self.tree.selection()
        self.ok["text"] = f"Install {len(picked)} mods" if len(picked) > 1 else "Install"
        self.ok.state(["!disabled" if picked else "disabled"])
        self.current = self.tree.focus() if self.tree.focus() in picked else (picked or ("",))[-1]
        report = self.reports.get(self.current)
        self.slots.show(report, self.targets.get(self.current))
        write(self.text, details(report) if report else "")
        if not report:
            self.preview.clear()
            return
        own = None
        if self.pictures[self.current]:
            try:
                own = Image.open(self.pictures[self.current]).convert("RGBA")
            except (OSError, Image.DecompressionBombError):
                pass  # not a usable picture
        show_preview(self.preview, self.app.manager, report, own)

    def choose(self, slot):
        self.targets[self.current] = slot

    def close(self):
        self.tmp.cleanup()
        self.destroy()

    def install(self):
        paths = self.tree.selection()
        if not paths:
            return
        app, tmp, targets = self.app, self.tmp, self.targets
        pictures = {p: self.pictures[p] for p in paths}

        def job():
            with tmp:
                app.manager.install(paths, {p: s for p, s in targets.items() if p in paths}, pictures)

        self.destroy()
        app.change("Installing…", job, "Installed.")


def run(folder=None):
    App(folder).mainloop()
    return 0
