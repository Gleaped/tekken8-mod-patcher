"""The app window."""
import queue
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from . import menu, slots
from .check import CRASH, LABELS, NOTE, OK, WARN, character, check, open_mods, saved_label
from .game import Game, find_game
from .iostore import ContainerError, has_oodle
from .manage import Manager, unpack
from .pictures import KINDS, nearby, slot_picture

COLOURS = {OK: "#1a7f37", NOTE: "#57606a", WARN: "#9a6700", CRASH: "#cf222e"}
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
    canvas = Image.new("RGBA", size, "#2b2f36")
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
    bar = ttk.Scrollbar(frame, command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)
    return frame, tree


def fill(tree, reports):
    tree.delete(*tree.get_children())
    for r in reports:
        tree.insert("", "end", iid=str(r.path), text=r.path.name, tags=(str(r.level),),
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
        super().__init__(parent, padding=(8, 0, 0, 0))
        self.picture = ttk.Label(self)
        self.picture.pack()
        self.caption = ttk.Label(self, wraplength=LARGE[0], justify="center")
        self.caption.pack(pady=4)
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
        self.title = ttk.Label(self)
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
                           compound="top", indicatoron=False, selectcolor="#9ecbff", bd=3,
                           variable=self.value, value=slot,
                           command=lambda: self.chosen(self.value.get())).pack(side="left", padx=(0, 6))


class App(tk.Tk):
    def __init__(self, folder=None):
        super().__init__()
        self.title("Tekken 8 Mod Patcher")
        self.geometry("1000x640")
        self.minsize(860, 600)
        self.reports, self.manager = {}, None
        self.results = queue.Queue()

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        self.folder = tk.StringVar(value=str(folder or find_game() or ""))
        ttk.Label(top, text="Game folder").pack(side="left")
        ttk.Entry(top, textvariable=self.folder, state="readonly").pack(
            side="left", fill="x", expand=True, padx=8)
        browse = ttk.Button(top, text="Browse…", command=self.browse)
        browse.pack(side="left")

        self.status = ttk.Label(self, padding=(8, 0, 8, 8))
        self.status.pack(side="bottom", fill="x")
        row = ttk.Frame(self, padding=(8, 0, 8, 8))
        row.pack(side="bottom", fill="x")
        self.buttons = [browse]
        for label, command in (
                ("Install archive…", self.install_file), ("Install folder…", self.install_folder),
                ("Repair", self.fix), ("Change slot…", self.change_slot),
                ("Choose picture…", self.choose_picture),
                ("Continue screen…", self.change_screen), ("Remove", self.remove),
                ("Undo", self.undo), ("Check again", self.refresh)):
            b = ttk.Button(row, text=label, command=command)
            b.pack(side="left", padx=(0, 6))
            self.buttons.append(b)

        middle = ttk.Frame(self, padding=(8, 0))
        middle.pack(fill="both", expand=True)
        self.preview = Preview(middle)
        self.preview.pack(side="right", fill="y")
        self.text = tk.Text(middle, height=9, wrap="word", state="disabled", padx=8, pady=6)
        self.text.pack(side="bottom", fill="x", pady=8)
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
        ttk.Label(self, padding=(8, 8, 8, 0), text=report.path.name).pack(anchor="w")
        self.slots = SlotRow(self, app.manager.game, lambda _: None)
        self.slots.pack()
        self.slots.show(report)
        others = app.manager.companions(report.path)
        if others:
            ttk.Label(self, padding=(8, 0), wraplength=460, text=(
                "These mods change parts of this one and will stop applying to it: "
                + ", ".join(others))).pack(anchor="w")
        row = ttk.Frame(self, padding=8)
        row.pack(fill="x")
        ttk.Button(row, text="Change slot", command=self.apply).pack(side="right")
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        self.transient(app)
        self.grab_set()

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
        self.preview.pack(side="right", fill="y", padx=8, pady=8)
        left = ttk.Frame(self, padding=8)
        left.pack(side="left", fill="both", expand=True)
        ttk.Label(left, text="Character").pack(anchor="w")
        box = ttk.Frame(left)
        box.pack(fill="both", expand=True, pady=(2, 8))
        self.list = tk.Listbox(box, exportselection=False, activestyle="none", width=34, height=14)
        self.list.insert("end", *(character(c) + (" (the game's own)" if c == menu.STOCK else "")
                                  for c in self.codes))
        bar = ttk.Scrollbar(box, command=self.list.yview)
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.list.pack(side="left", fill="both", expand=True)

        ttk.Label(left, text="Costume").pack(anchor="w")
        self.saved = ttk.Combobox(left, state="readonly", values=[
            saved_label(n).capitalize() for n in (None, *menu.SAVED)])
        self.saved.current(now.saved or 0)
        self.saved.pack(fill="x", pady=(2, 4))
        ttk.Label(left, wraplength=300, text=(
            "On this screen the game can only be told to use a costume saved in its own "
            "customization menu. To show one of the four standard costumes, save it there "
            "first, then choose its number here.")).pack(anchor="w")
        row = ttk.Frame(left)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Apply", command=self.apply).pack(side="right")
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
        self.geometry("960x720")
        ttk.Label(self, padding=8, wraplength=920, text=(
            "Select the files to install (Ctrl+click for several). Files that change the same "
            "costume are usually alternatives, so pick one. Load order is repaired "
            "during installation: a mod made for fewer characters loads after a pack for many.")
            ).pack(fill="x")
        row = ttk.Frame(self, padding=8)
        row.pack(side="bottom", fill="x")
        ttk.Button(row, text="Install selected", command=self.install).pack(side="right")
        ttk.Button(row, text="Cancel", command=self.close).pack(side="right", padx=6)
        self.slots = SlotRow(self, app.manager.game, self.choose)
        self.slots.pack(side="bottom", fill="x")
        middle = ttk.Frame(self, padding=(8, 0))
        middle.pack(fill="both", expand=True)
        self.preview = Preview(middle)
        self.preview.pack(side="right", fill="y")
        self.text = tk.Text(middle, height=9, wrap="word", state="disabled", padx=8, pady=6)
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
