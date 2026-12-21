"""The app window."""
import queue
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from . import menu, slots, theme
from .check import CRASH, LABELS, NOTE, OK, WARN, character, check, open_mods, saved_label
from .game import Game, find_game
from .iostore import ContainerError, has_oodle
from .manage import Manager, ManageError, unpack
from .pictures import KINDS, nearby, slot_picture

COLOURS = {OK: theme.GOOD, NOTE: theme.NEUTRAL, WARN: theme.CAUTION, CRASH: theme.DANGER}
NO_OODLE = ("Costume slots, the continue screen and the game's pictures need the Oodle library. "
            "Put oo2core_8_win64.dll next to the app and restart it.")
LARGE, SMALL = (252, 344), (105, 143)


def details(report):
    lines = [report.path.name, f"{LABELS[report.level]}. {report.packages} assets."]
    if report.places:
        lines.append("Costume: " + "; ".join(report.places))
    elif report.characters:
        count = f"{len(report.characters)} characters: " if len(report.codes) > 1 else ""
        lines.append("Changes: " + count + ", ".join(report.characters))
    lines += [f"\n{line}" for line in getattr(report, "order", ())]
    lines += [f"\n{f.text}" + (" Repair can fix this." if f.fixable else "")
              for f in report.findings]
    return "\n".join(lines)


def photo(image, size):
    """A PhotoImage of exactly `size`, with the picture centred."""
    canvas = Image.new("RGBA", size, theme.PICTURE)
    if image:
        image = image.copy()
        image.thumbnail(size)
        canvas.alpha_composite(image, ((size[0] - image.width) // 2, (size[1] - image.height) // 2))
    return ImageTk.PhotoImage(canvas)


def can_move(report):
    return len(report.slots) == 1


def make_tree(parent, **kw):
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=("status", "who"), **kw)
    for col, title, width in (("#0", "Mod", 330), ("status", "Status", 120), ("who", "Costume", 190)):
        tree.heading(col, text=title, anchor="w")
        tree.column(col, width=width, anchor="w")
    for level, colour in COLOURS.items():
        tree.tag_configure(str(level), foreground=colour)
    tree.tag_configure("odd", background="#191c22")
    bar = ttk.Scrollbar(frame, command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)
    return frame, tree


def fill(tree, reports):
    tree.delete(*tree.get_children())
    for n, r in enumerate(reports):
        tree.insert("", "end", iid=str(r.path), text=r.path.name,
                    tags=(str(r.level), "odd") if n % 2 else (str(r.level),),
                    values=(LABELS[r.level], who(r)))


def who(report):
    if report.places:
        return "; ".join(report.places)
    if len(report.codes) > 3:
        return f"{len(report.codes)} characters"
    return ", ".join(report.characters)


class Preview(ttk.Frame):
    """The picture beside a list."""

    def __init__(self, parent):
        super().__init__(parent, padding=(12, 0, 0, 0))
        ttk.Label(self, text="PREVIEW", style="Section.TLabel").pack(anchor="w", pady=(0, 4))
        self.picture = tk.Label(self, bg=theme.LINE, bd=0, padx=1, pady=1)
        self.picture.pack()
        self.caption = ttk.Label(self, wraplength=LARGE[0], justify="center", style="Muted.TLabel")
        self.caption.pack(pady=8)
        self.clear()

    def set(self, image, caption):
        self.image = photo(image, LARGE)
        self.picture["image"] = self.image
        self.caption["text"] = caption

    def clear(self):
        self.set(None, "")

    def show(self, game, report, own):
        if own:
            self.set(own, "Picture of this mod")
        elif report.slots:
            self.set(slot_picture(game, *report.slots[0]),
                     f"No picture of this mod. This is the game's own {report.places[0]}, "
                     "which it replaces.")
        else:
            self.set(None, "No picture of this mod" if has_oodle() else NO_OODLE)


class SlotRow(ttk.Frame):
    """The character's four costume slots as pictures to choose from."""

    def __init__(self, parent, game, chosen):
        super().__init__(parent, padding=8)
        self.game, self.chosen = game, chosen
        self.value, self.images = tk.StringVar(), []
        self.title = ttk.Label(self, wraplength=560)
        self.title.pack(anchor="w")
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
            self.title["text"] = NO_OODLE if not has_oodle() else ("This file covers several costumes, so it stays as made."
                                  if report.slots else "This file is not tied to one costume slot.")
            return
        code, source = report.slots[0]
        self.title["text"] = f"Costume slot for {character(code)}. Made for {slots.label(self.game, code, source)}."
        self.value.set(current or source)
        for slot in slots.slots(self.game, code):
            image = photo(slot_picture(self.game, code, slot), SMALL)
            self.images.append(image)
            tk.Radiobutton(self.row, image=image, text=slots.label(self.game, code, slot),
                           compound="top", indicatoron=False, selectcolor=theme.ACCENT, bd=0,
                           bg=theme.RAISED, fg=theme.TEXT, activebackground=theme.LINE,
                           activeforeground=theme.TEXT, padx=4, pady=4, relief="flat",
                           offrelief="flat", overrelief="flat", cursor="hand2",
                           variable=self.value, value=slot,
                           command=lambda: self.chosen(self.value.get())).pack(side="left", padx=(0, 6))


class App(tk.Tk):
    def __init__(self, folder=None):
        super().__init__()
        self.title("Tekken 8 Mod Patcher")
        theme.apply(self)
        theme.set_icon(self)
        self.geometry("1180x760")
        self.minsize(1000, 640)
        self.reports, self.manager = {}, None
        self.results = queue.Queue()

        header = ttk.Frame(self, style="Panel.TFrame", padding=(0, 0, 20, 0))
        header.pack(fill="x")
        theme.banner(header, "Tekken 8 Mod Patcher", "Check, repair and manage installed mods").pack(
            side="left", fill="x", expand=True)
        self.folder = tk.StringVar(value=str(folder or find_game() or ""))
        browse = ttk.Button(header, text="Change folder…", command=self.browse)
        browse.pack(side="right")
        place = ttk.Frame(header, style="Panel.TFrame", padding=(0, 0, 12, 0))
        place.pack(side="right")
        ttk.Label(place, text="GAME FOLDER", style="PanelMuted.TLabel",
                  font=("Segoe UI Semibold", 8)).pack(anchor="e")
        ttk.Label(place, textvariable=self.folder, style="Panel.TLabel").pack(anchor="e")
        ttk.Frame(self, height=1, style="Line.TFrame").pack(fill="x")

        bar = ttk.Frame(self, padding=(20, 8, 20, 10))
        bar.pack(side="bottom", fill="x")
        self.status = ttk.Label(bar, style="Muted.TLabel")
        self.status.pack(side="left")

        row = ttk.Frame(self, padding=(20, 14, 20, 6))
        row.pack(fill="x")
        self.buttons = [browse]
        groups = (
            (("Install archive…", self.install_file, "Accent.TButton"),
             ("Install folder…", self.install_folder, "TButton")),
            (("Repair", self.fix, "TButton"), ("Change slot…", self.change_slot, "TButton"),
             ("Choose picture…", self.choose_picture, "TButton")),
            (("Remove", self.remove, "TButton"), ("Undo", self.undo, "TButton")),
        )
        for group in groups:
            for label, command, style in group:
                b = ttk.Button(row, text=label, command=command, style=style)
                b.pack(side="left", padx=(0, 6))
                self.buttons.append(b)
            ttk.Frame(row, width=14).pack(side="left")
        b = ttk.Button(row, text="Check again", command=self.refresh)
        b.pack(side="right")
        self.buttons.append(b)

        game_row = ttk.Frame(self, padding=(20, 4, 20, 12))
        game_row.pack(fill="x")
        ttk.Label(game_row, text="GAME", style="Section.TLabel").pack(side="left", padx=(0, 12))
        b = ttk.Button(game_row, text="Continue screen…", command=self.change_screen)
        b.pack(side="left", padx=(0, 6))
        self.buttons.append(b)
        self.videos = ttk.Button(game_row, text="Skip opening videos", command=self.toggle_videos)
        self.videos.pack(side="left", padx=(0, 10))
        self.buttons.append(self.videos)
        self.videos_note = ttk.Label(game_row, style="Muted.TLabel")
        self.videos_note.pack(side="left")

        middle = ttk.Frame(self, padding=(20, 0))
        middle.pack(fill="both", expand=True)
        self.preview = Preview(middle)
        self.preview.pack(side="right", fill="y")
        self.text = theme.text_box(middle, height=8)
        self.text.pack(side="bottom", fill="x", pady=(4, 0))
        ttk.Label(middle, text="DETAILS", style="Section.TLabel").pack(side="bottom", anchor="w", pady=(12, 0))
        ttk.Label(middle, text="INSTALLED MODS", style="Section.TLabel").pack(anchor="w", pady=(0, 4))
        frame, self.tree = make_tree(middle)
        frame.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.after(100, self.refresh if self.folder.get() else self.browse)

    # background work ---------------------------------------------------

    def run_job(self, message, job, then):
        """Run job() on a thread, then then(result) on the window's thread."""
        self.status["text"] = message
        for b in self.buttons:
            b["state"] = "disabled"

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
            for b in self.buttons:
                b["state"] = "normal"
            self.status["text"] = ""
            if error:
                messagebox.showerror(self.title(), str(error) or type(error).__name__)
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
        return [check(game, p, others) for p in paths]

    def show(self, reports):
        self.reports = {str(r.path): r for r in reports}
        fill(self.tree, reports)
        bad = sum(r.level == CRASH for r in reports)
        fixable = sum(r.fixable for r in reports)
        self.status["text"] = (f"{len(reports)} mods installed, {bad} with a crash risk, "
                               f"{fixable} can be repaired.")
        self.preview.clear()
        self.show_videos()
        self.write("Select a mod to see what was found." if reports else "No mods installed.")

    def change(self, message, job):
        """Run a change, then check everything again."""
        self.run_job(message, lambda: (job(), self.scan()), lambda r: self.show(r[1]))

    # buttons -----------------------------------------------------------

    def write(self, text):
        self.text["state"] = "normal"
        self.text.replace("1.0", "end", text)
        self.text["state"] = "disabled"

    def on_select(self, _=None):
        picked = self.tree.selection()
        if picked:
            self.write("\n\n".join(details(self.reports[p]) for p in picked))
            show_preview(self.preview, self.manager, self.reports[picked[0]],
                         self.manager.pictures.get(picked[0]))

    def one(self):
        picked = self.tree.selection()
        if len(picked) != 1:
            self.status["text"] = "Select one mod first."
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
            self.status["text"] = "Nothing here needs a repair."
            return
        self.change("Repairing…", lambda: self.manager.repair(paths))

    def change_slot(self):
        report = self.one()
        if report and can_move(report):
            SlotDialog(self, report)
        elif report:
            self.status["text"] = NO_OODLE if not has_oodle() else "This mod is not tied to one costume slot, so it cannot change slots."

    def choose_picture(self):
        report = self.one()
        path = report and filedialog.askopenfilename(
            title="Choose a picture", filetypes=[("Pictures", " ".join("*" + k for k in KINDS))])
        if path:
            try:
                self.manager.pictures.set(report.path, path)
            except (OSError, Image.DecompressionBombError) as e:
                messagebox.showerror(self.title(), f"That picture could not be opened: {e}")
            self.on_select()

    def change_screen(self):
        if not has_oodle():
            self.status["text"] = NO_OODLE
        elif self.manager:
            ScreenDialog(self)

    def remove(self):
        paths = self.tree.selection()
        if paths:
            self.change("Removing…", lambda: [self.manager.remove(p) for p in paths])

    def show_videos(self):
        try:
            on = bool(self.manager) and self.manager.skipping_videos()
        except OSError:
            on = False
        self.videos["text"] = "Play opening videos" if on else "Skip opening videos"
        self.videos_note["text"] = ("The game starts on the continue screen." if on
                                    else "The game plays its logo and opening movie first.")

    def toggle_videos(self):
        def job():
            self.manager.skip_videos(not self.manager.skipping_videos())
            return self.manager.skipping_videos()
        if self.manager:
            self.run_job("Changing the opening videos…", job, lambda on: self.show_videos())

    def undo(self):
        self.change("Undoing…", lambda: self.manager.undo())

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
        ttk.Label(self, padding=(16, 14, 16, 0), text=report.path.name,
                  font=("Segoe UI Semibold", 12)).pack(anchor="w")
        self.slots = SlotRow(self, app.manager.game, lambda _: None)
        self.slots.configure(padding=(16, 8))
        self.slots.pack(fill="x")
        self.slots.show(report)
        others = app.manager.companions(report.path)
        if others:
            ttk.Label(self, padding=(16, 0), wraplength=560, style="Muted.TLabel", text=(
                "These mods change parts of this costume and move with it: "
                + ", ".join(p.name for p in others))).pack(anchor="w")
        self.note = ttk.Label(self, padding=(16, 6, 16, 0), wraplength=560, style="Warning.TLabel")
        self.note.pack(anchor="w")
        self.slots.value.trace_add("write", lambda *_: self.on_choose())
        self.on_choose()
        row = ttk.Frame(self, padding=16)
        row.pack(fill="x")
        ttk.Button(row, text="Change slot", command=self.apply, style="Accent.TButton").pack(side="right")
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        self.transient(app)
        self.grab_set()

    def on_choose(self):
        target = self.slots.value.get()
        try:
            there = self.app.manager.occupants(self.report.path, target) if target else []
        except ManageError:
            there = []
        self.note["text"] = ("Already made for that slot: " + ", ".join(p.name for p in there)
                             + ". The moved costume is shown instead, and stays undoable.") if there else ""

    def apply(self):
        app, path, target = self.app, self.report.path, self.slots.value.get()
        same = target == self.report.slots[0][1]
        self.destroy()
        if not same:
            app.change("Changing slot…", lambda: app.manager.change_slot(path, target))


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

        self.preview = Preview(self)
        self.preview.pack(side="right", fill="y", padx=16, pady=16)
        left = ttk.Frame(self, padding=16)
        left.pack(side="left", fill="both", expand=True)
        ttk.Label(left, text="CHARACTER", style="Section.TLabel").pack(anchor="w")
        box = ttk.Frame(left)
        box.pack(fill="both", expand=True, pady=(2, 8))
        self.list = theme.list_box(box, exportselection=False, activestyle="none", width=34, height=14)
        self.list.insert("end", *(character(c) + (" (the game's own)" if c == menu.STOCK else "")
                                  for c in self.codes))
        bar = ttk.Scrollbar(box, command=self.list.yview)
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.list.pack(side="left", fill="both", expand=True)

        ttk.Label(left, text="COSTUME", style="Section.TLabel").pack(anchor="w")
        self.saved = ttk.Combobox(left, state="readonly", values=[
            saved_label(n).capitalize() for n in (None, *menu.SAVED)])
        self.saved.current(now.saved or 0)
        self.saved.pack(fill="x", pady=(2, 4))
        ttk.Label(left, wraplength=300, style="Muted.TLabel", text=(
            "On this screen the game can only be told to use a costume saved in its own "
            "customization menu. To show one of the four standard costumes, save it there "
            "first, then choose its number here.")).pack(anchor="w")
        row = ttk.Frame(left)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Apply", command=self.apply, style="Accent.TButton").pack(side="right")
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="right", padx=6)

        self.now = now
        self.list.bind("<<ListboxSelect>>", self.on_select)
        self.list.selection_set(self.codes.index(now.code))
        self.list.see(self.codes.index(now.code))
        self.on_select()
        self.transient(app)
        self.grab_set()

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
            app.change("Changing the continue screen…", lambda: app.manager.set_screen(choice))


class Picker(tk.Toplevel):
    """Shows what a download contains, then installs the chosen files and slots."""

    def __init__(self, app, reports, pictures, tmp):
        super().__init__(app)
        self.app, self.tmp, self.pictures = app, tmp, pictures
        self.reports, self.targets = {str(r.path): r for r in reports}, {}
        self.title("Choose what to install")
        self.geometry("1100x780")
        ttk.Label(self, padding=(16, 14), wraplength=1060, style="Muted.TLabel", text=(
            "Select the files to install (Ctrl+click for several). Files that change the same "
            "costume are usually alternatives, so pick one. Load order is repaired "
            "during installation: a mod made for fewer characters loads after a pack for many.")
            ).pack(fill="x")
        row = ttk.Frame(self, padding=16)
        row.pack(side="bottom", fill="x")
        ttk.Button(row, text="Install selected", command=self.install,
                   style="Accent.TButton").pack(side="right")
        ttk.Button(row, text="Cancel", command=self.close).pack(side="right", padx=6)
        self.slots = SlotRow(self, app.manager.game, self.choose)
        self.slots.pack(side="bottom", fill="x")
        middle = ttk.Frame(self, padding=(16, 0))
        middle.pack(fill="both", expand=True)
        self.preview = Preview(middle)
        self.preview.pack(side="right", fill="y")
        self.text = theme.text_box(middle, height=8)
        self.text.pack(side="bottom", fill="x", pady=8)
        frame, self.tree = make_tree(middle, selectmode="extended")
        frame.pack(fill="both", expand=True)
        fill(self.tree, reports)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        if len(reports) == 1:
            self.tree.selection_set(str(reports[0].path))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.transient(app)
        self.grab_set()

    def on_select(self, _=None):
        """Preview the file clicked last; its slot is the one being chosen."""
        picked = self.tree.selection()
        self.current = self.tree.focus() if self.tree.focus() in picked else (picked or ("",))[-1]
        report = self.reports.get(self.current)
        self.slots.show(report, self.targets.get(self.current))
        App.write(self, details(report) if report else "")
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
        app.change("Installing…", job)


def run(folder=None):
    App(folder).mainloop()
    return 0
