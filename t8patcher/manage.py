"""Install, repair, remove and undo. Files are moved, never deleted."""
import json
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from PIL import Image

from . import game as game_mod
from . import slots as slot_mod
from .check import find_slots, open_mods
from .iostore import PARTS, Container, load_order
from .pictures import Pictures

FIRST_NUMBER = 1000


class ManageError(Exception):
    """The operation was refused; nothing was changed."""


def parts(path):
    path = Path(path)
    return [p for p in (path.with_name(path.stem + s) for s in PARTS) if p.is_file()]


def numbered(stem, number):
    return re.sub(r"(_\d+)?_P$", "", stem, flags=re.I) + f"_{number}_P"


def pick_number(floor, ceiling, taken):
    """Lowest free number whose load order is above `floor` and below `ceiling`."""
    n = FIRST_NUMBER
    while load_order(f"x_{n}_P.utoc") <= floor or load_order(f"x_{n}_P.utoc") in taken:
        n += 1
    if ceiling is not None and load_order(f"x_{n}_P.utoc") >= ceiling:
        raise ManageError("No free load number between the game and a mod that must load later")
    return n


class Manager:
    def __init__(self, game, state=None):
        self.game = game
        self.state = Path(state) if state else Path.home() / ".tekken8-mod-patcher"
        self.log = self.state / "history.json"
        self.pictures = Pictures(self.state / "pictures")

    # history -----------------------------------------------------------

    def history(self):
        return json.loads(self.log.read_text("utf-8")) if self.log.is_file() else []

    def _save(self, history):
        self.state.mkdir(parents=True, exist_ok=True)
        tmp = self.log.with_suffix(".tmp")
        tmp.write_text(json.dumps(history, indent=1), "utf-8")
        tmp.replace(self.log)

    def _guard(self):
        if game_mod.is_running():
            raise ManageError("Close Tekken 8 first")

    def _move(self, pairs):
        for _, dst in pairs:
            if dst.exists():
                raise ManageError(f"{dst.name} already exists")
        done = []
        try:
            for src, dst in pairs:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(src, dst)
                done.append((src, dst))
        except OSError as e:
            for src, dst in reversed(done):
                shutil.move(dst, src)
            raise ManageError(f"Could not move files, so nothing was changed: {e}") from e

    def _do(self, kind, pairs, added=()):
        """Move files and record it. `added` are pairs that bring in new files."""
        self._move([*pairs, *added])
        self._save(self.history() + [{"kind": kind, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                                      "moves": [[str(a), str(b)] for a, b in pairs],
                                      "added": [str(b) for _, b in added]}])

    def _shelf(self):
        base = self.state / "removed" / time.strftime("%Y%m%d-%H%M%S")
        folder, n = base, 1
        while folder.exists():
            n += 1
            folder = base.with_name(f"{base.name}-{n}")
        return folder

    def undo(self):
        """Reverse the last change. Returns a short description."""
        self._guard()
        history = self.history()
        if not history:
            raise ManageError("Nothing to undo")
        last = history[-1]
        moves = [(Path(a), Path(b)) for a, b in last["moves"]]
        if last["kind"] == "install":
            shelf = self._shelf()
            back = [(b, shelf / b.name) for _, b in moves]
        else:
            shelf = self._shelf()
            back = [(Path(b), shelf / Path(b).name) for b in last.get("added", ())]
            back += [(b, a) for a, b in moves]
        gone = [a.name for a, _ in back if not a.exists()]
        if gone:
            raise ManageError(f"{gone[0]} was moved or deleted outside this app")
        self._move(back)
        self._save(history[:-1])
        return f"Undid {last['kind']} from {last['time']}"

    # operations --------------------------------------------------------

    def _taken(self):
        return {load_order(p.name) for p in self.game.installed()}

    def _bounds(self, path, in_place):
        """Load orders the mod must stay above and below."""
        mods = open_mods({path, *self.game.installed()})
        if path not in mods:
            return 0, None
        me, mine = mods.pop(path)
        orders = [o for pid in mine for o, _, _ in self.game.packages.get(pid, ())]
        ceiling = None
        for other, theirs in mods.values():
            if mine.keys() & theirs.keys():
                if in_place and other.order > me.order:
                    ceiling = min(ceiling or other.order, other.order)
                else:
                    orders.append(other.order)
        return max(orders, default=0), ceiling

    def fix(self, path):
        """Give an installed mod its own load number. Contents are not changed."""
        self._guard()
        path = Path(path)
        n = pick_number(*self._bounds(path, True), self._taken())
        target = numbered(path.stem, n)
        self._do("fix", [(p, p.with_name(target + p.suffix)) for p in parts(path)])
        return path.with_name(target + path.suffix)

    def _to_slot(self, path, target, folder):
        """A copy of the mod in another costume slot, or the mod itself if it is there."""
        c = Container(path)
        found = find_slots(self.game, c, c.entries())
        if not found:
            raise ManageError(f"{path.name} has no costume that can change slots")
        if len(found) > 1:
            raise ManageError(f"{path.name} covers several costumes, so it cannot change slots")
        code, source = found[0]
        if source == target:
            return path
        try:
            return slot_mod.move(self.game, path, code, source, target, folder)[0]
        except slot_mod.SlotError as e:
            raise ManageError(f"{path.name}: {e}") from e

    def companions(self, path):
        """Installed mods that change parts of this one. They do not follow it to a new slot."""
        mods = open_mods(self.game.installed())
        me, mine = mods.pop(Path(path))
        return [p.name for p, (c, e) in mods.items() if c.order > me.order and e.keys() & mine.keys()]

    def change_slot(self, path, target):
        """Put an installed costume in another slot. Returns its new path."""
        self._guard()
        path = Path(path)
        with tempfile.TemporaryDirectory() as tmp:
            new = self._to_slot(path, target, Path(tmp))
            if new == path:
                raise ManageError("The costume is already in that slot")
            stem = numbered(new.stem, pick_number(self._bounds(new, False)[0], None, self._taken()))
            shelf = self._shelf()
            self.pictures.copy(path, new)
            self._do("slot change", [(p, shelf / p.name) for p in parts(path)],
                     [(p, path.with_name(stem + p.suffix)) for p in parts(new)])
        return path.with_name(stem + ".utoc")

    def install(self, paths, targets=None, pictures=None):
        """Copy containers into ~mods, each with a load number of its own.

        targets: {path: slot} for costumes that go in another slot.
        pictures: {path: picture file or None} to keep for the mods.
        """
        self._guard()
        targets = {Path(p): s for p, s in (targets or {}).items()}
        for path, picture in (pictures or {}).items():
            if picture:
                try:
                    self.pictures.set(path, picture)
                except (OSError, Image.DecompressionBombError):
                    pass  # a mod is still worth installing without its picture
        with tempfile.TemporaryDirectory() as tmp:
            ready = []
            for i, path in enumerate(map(Path, paths)):
                new = path
                if targets.get(path):
                    new = self._to_slot(path, targets[path], Path(tmp) / str(i))
                    self.pictures.copy(path, new)
                ready.append(new)
            return self._install(ready)

    def _install(self, paths):
        done = []
        for path in paths:
            if path.suffix.lower() == ".utoc" and not Container(path).entries():
                raise ManageError(f"{path.name} is not a Tekken 8 mod")
        for path in paths:
            files = parts(path)
            name = path.stem
            floor, _ = self._bounds(path, False)
            if load_order(path.name) <= floor or load_order(path.name) in self._taken() \
                    or load_order(path.name) <= load_order("x_0_P.utoc"):
                name = numbered(name, pick_number(floor, None, self._taken()))
            with tempfile.TemporaryDirectory() as tmp:
                pairs = []
                for p in files:
                    copy = Path(tmp) / p.name
                    shutil.copyfile(p, copy)
                    pairs.append((copy, self.game.mods / (name + p.suffix.lower())))
                self._do("install", pairs)
            done.append(self.game.mods / (name + path.suffix.lower()))
        return done

    def remove(self, path):
        """Move a mod out of the game folder. undo() brings it back."""
        self._guard()
        shelf = self._shelf()
        self._do("remove", [(p, shelf / p.name) for p in parts(path)])


# archives --------------------------------------------------------------

def seven_zip():
    for p in (shutil.which("7z"), r"C:\Program Files\7-Zip\7z.exe",
              r"C:\Program Files (x86)\7-Zip\7z.exe"):
        if p and Path(p).is_file():
            return p
    return None


def unpack(source, folder):
    """Containers in a mod file, folder or archive. Archives go to `folder`."""
    source, folder = Path(source), Path(folder)
    kind = source.suffix.lower()
    if kind in PARTS:
        utoc = source.with_suffix(".utoc")
        return [utoc if utoc.is_file() else source.with_suffix(".pak")]
    if source.is_dir():
        folder = source
    elif kind == ".zip":
        try:
            with zipfile.ZipFile(source) as z:
                z.extractall(folder)  # drops drive letters and ".." itself
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as e:
            raise ManageError(f"Could not open {source.name}: {e}") from e
    elif kind in (".7z", ".rar"):
        exe = seven_zip()
        if not exe:
            raise ManageError(f"Install 7-Zip to open {kind} files")
        r = subprocess.run([exe, "x", "-y", "-p", f"-o{folder}", str(source)],
                           stdin=subprocess.DEVNULL, capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode:
            raise ManageError(f"7-Zip could not open {source.name}")
    else:
        raise ManageError(f"{source.name} is not a mod or an archive")
    files = [p for p in folder.rglob("*") if p.is_file()]
    utocs = [p for p in files if p.suffix.lower() == ".utoc"]
    has = {p.with_suffix("") for p in utocs}
    found = sorted(utocs + [p for p in files
                            if p.suffix.lower() == ".pak" and p.with_suffix("") not in has])
    if not found:
        raise ManageError(f"No mod files found in {source.name}")
    return found
