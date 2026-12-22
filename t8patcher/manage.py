"""Install, repair, remove and undo. Files are moved, never deleted."""
import json
import re
import shutil
import struct
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from PIL import Image

from . import game as game_mod
from . import menu
from . import movies
from . import slots as slot_mod
from . import startscreen
from .check import FUTURE_SAFE, codes, find_slots, open_mods
from .iostore import PARTS, Container, load_order
from .pictures import Pictures

FIRST_NUMBER = 1000


def _list(names, limit=4):
    more = len(names) - limit
    return ", ".join(names[:limit]) + (f" and {more} more" if more > 0 else "")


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
        freed = set()
        for src, dst in pairs:  # a file may go where an earlier one in the list moved away from
            if dst.exists() and dst not in freed:
                raise ManageError(f"{dst.name} already exists")
            freed.add(src)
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

    def _shelf(self, kind="removed"):
        base = self.state / kind / time.strftime("%Y%m%d-%H%M%S")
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
        if last["kind"] == "install" and "added" not in last:  # made by an older version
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

    def _bounds(self, path, in_place, leaving=()):
        """Load orders the mod must stay above and below. Mods in `leaving` do not count."""
        mods = open_mods({path, *self.game.installed()} - set(leaving))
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
        """Give an installed mod its own load number. Contents are not changed.

        Returns its new path. Other mods may move too, see repair().
        """
        path = Path(path)
        return self.repair([path]).get(path, path)

    def repair(self, paths):
        """Give installed mods load numbers that are safe now and after game updates.

        Mods that change the same assets are put in order: a mod made for fewer
        characters loads after a pack for many, otherwise the current order is kept.
        Returns {old path: new path} for every mod that moved.
        """
        self._guard()
        plan = self.plan(paths)
        if not plan:
            raise ManageError("Nothing needs repair")
        self._do("repair", [(p, p.with_name(stem + p.suffix)) for path, stem in plan.items()
                            for p in parts(path)])
        return {path: path.with_name(stem + path.suffix) for path, stem in plan.items()}

    def plan(self, paths, new=()):
        """{path: new stem} for the mods that settle() would move.

        `paths` are installed mods to repair, `new` are mods about to be installed.
        """
        start, new = {Path(p) for p in (*paths, *new)}, [Path(p) for p in new]
        mods = open_mods({*self.game.installed(), *new})
        breadth = {p: len(codes(self.game, c, e)) for p, (c, e) in mods.items()}
        key = lambda p: (-breadth[p], p in new, load_order(p.name), p.name.lower())
        order = {p: load_order(p.name) for p in mods}
        unread = {load_order(p.name) for p in self.game.installed() if p not in mods}
        done, moved = [], {}
        for path in sorted(mods, key=key):
            entries = mods[path][1]
            game = [o for pid in entries for o, _, _ in self.game.packages.get(pid, ())]
            below = [q for q in done if mods[q][1].keys() & entries.keys()]
            floor = max(game + [order[q] for q in below], default=0)
            taken = unread | {order[q] for q in mods if q != path}
            need = order[path] <= floor or order[path] in taken
            if path in start:
                need |= bool(game) and order[path] < FUTURE_SAFE or path in new and order[path] <= 103
            else:
                need &= any(q in start or q in moved for q in below)
            if need:
                above = [order[q] for q in mods if q not in done and q != path and q not in start
                         and mods[q][1].keys() & entries.keys()]
                try:  # below the mods that load later, so they need not move
                    n = pick_number(floor, min(above, default=None), taken)
                except ManageError:
                    n = pick_number(floor, None, taken)
                order[path] = load_order(f"x_{n}_P.utoc")
                moved[path] = numbered(path.stem, n)
            done.append(path)
        return moved

    def _slot_of(self, path):
        c = Container(path)
        found = find_slots(self.game, c, c.entries())
        if not found:
            raise ManageError(f"{Path(path).name} has no costume that can change slots")
        if len(found) > 1:
            raise ManageError(f"{Path(path).name} covers several costumes, so it cannot change slots")
        return found[0]

    def _to_slot(self, path, target, folder, layers=()):
        """A copy of the mod in another costume slot, or the mod itself if it is there."""
        code, source = self._slot_of(path)
        if source == target:
            return path
        try:
            return slot_mod.move(self.game, path, code, source, target, folder, layers)[0]
        except slot_mod.SlotError as e:
            raise ManageError(f"{path.name}: {e}") from e

    def companions(self, path):
        """Other installed mods for the same costume that share parts with this one.

        They move with it, so the costume stays whole in its new slot.
        """
        path = Path(path)
        mods = open_mods(self.game.installed())
        me = mods.pop(path)
        try:
            mine = self._slot_of(path)
        except ManageError:
            return []
        same = {p: e for p, (c, e) in mods.items() if find_slots(self.game, c, e) == [mine]}
        group, keys, grew = [], set(me[1]), True
        while grew:
            grew = False
            for p, e in same.items():
                if p not in group and e.keys() & keys:
                    group.append(p)
                    keys |= e.keys()
                    grew = True
        return sorted(group, key=lambda p: (load_order(p.name), p.name))

    def occupants(self, path, target):
        """Installed mods already made for the slot a costume would move to."""
        code, _ = self._slot_of(path)
        return [p for p, (c, e) in open_mods(self.game.installed()).items()
                if p != Path(path) and (code, target) in find_slots(self.game, c, e)]

    def change_slot(self, path, target):
        """Put an installed costume, with the mods that change its parts, in another slot.

        Returns its new path.
        """
        self._guard()
        path = Path(path)
        layers = self.companions(path)
        with tempfile.TemporaryDirectory() as tmp:
            new = self._to_slot(path, target, Path(tmp), layers)
            if new == path:
                raise ManageError("The costume is already in that slot")
            stem = numbered(new.stem, pick_number(self._bounds(new, False)[0], None, self._taken()))
            shelf = self._shelf()
            self.pictures.copy(path, new)
            self._do("slot change", [(p, shelf / p.name) for m in (path, *layers) for p in parts(m)],
                     [(p, path.with_name(stem + p.suffix)) for p in parts(new)])
        return path.with_name(stem + ".utoc")

    def screens(self):
        """Installed mods that only change the continue screen."""
        return [p for p, (_, entries) in open_mods(self.game.installed()).items() if menu.ours(entries)]

    def set_screen(self, choice):
        """Put a character on the continue screen, in place of any earlier choice.

        Returns the new mod's path, or None when the game's own screen is back.
        """
        self._guard()
        old = self.screens()
        shelf = self._shelf()
        pairs = [(p, shelf / p.name) for path in old for p in parts(path)]
        if choice == menu.Choice(menu.STOCK):
            if not old:
                raise ManageError("The game's own continue screen is already in use")
            self._do("continue screen change", pairs)
            return None
        with tempfile.TemporaryDirectory() as tmp:
            try:
                new = menu.build(self.game, choice, Path(tmp) / "Continue_Screen_P.utoc")
            except menu.MenuError as e:
                raise ManageError(str(e)) from e
            stem = numbered(new.stem, pick_number(self._bounds(new, False, old)[0], None, self._taken()))
            self._do("continue screen change", pairs,
                     [(p, self.game.mods / (stem + p.suffix)) for p in parts(new)])
        return self.game.mods / (stem + ".utoc")

    def skipping_videos(self):
        return movies.skipping(self.game)

    def skip_videos(self, skip=True):
        """Cut the start-up videos to a single picture, or put the originals back."""
        self._guard()
        videos = movies.startup_videos(self.game)
        if not videos:
            raise ManageError("No start-up videos found in this game folder")
        shelf = self._shelf()
        if not skip:
            originals = self._saved_videos()
            if not originals:
                raise ManageError("The original start-up videos are already in place")
            back = [v for v in videos if v.name in originals]
            self._swap("opening videos back", [(v, shelf / v.name) for v in back],
                       [(originals[v.name], v) for v in back])
            return
        todo = []
        for v in videos:
            try:
                if not movies.is_short(movies.read_head(v)):
                    todo.append(v)
            except (movies.MovieError, struct.error) as e:
                raise ManageError(f"{v.name} could not be read: {e}") from e
        if not todo:
            raise ManageError("The opening videos are already skipped")
        with tempfile.TemporaryDirectory(dir=self.state if self.state.is_dir() else None) as tmp:
            added = []
            for v in todo:
                try:
                    short = movies.shorten_file(v)
                except (movies.MovieError, struct.error) as e:
                    raise ManageError(f"{v.name} could not be shortened: {e}") from e
                (Path(tmp) / v.name).write_bytes(short)
                added.append((Path(tmp) / v.name, v))
            self._swap("skip opening videos", [(v, shelf / v.name) for v in todo], added)

    def _swap(self, kind, out, into):
        """Set files aside, put others in their place, and record it as one change."""
        self._move(out)
        try:
            self._move(into)
        except ManageError:
            self._move([(b, a) for a, b in out])
            raise
        self._save(self.history() + [{"kind": kind, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                                      "moves": [[str(a), str(b)] for a, b in out],
                                      "added": [str(b) for _, b in into]}])

    def _saved_videos(self):
        """The originals set aside by the latest skip that are still on the shelf."""
        for record in reversed(self.history()):
            if record["kind"] == "skip opening videos":
                found = {Path(a).name: Path(b) for a, b in record["moves"] if Path(b).is_file()}
                return found
        return {}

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

    def preview(self, paths):
        """{path: [lines]} on how mods about to be installed sit among the installed ones."""
        paths = [Path(p) for p in paths if Path(p).suffix.lower() == ".utoc"]
        plan = self.plan((), paths)
        mods = open_mods({*self.game.installed(), *paths})
        order = {p: load_order(plan.get(p, p.stem) + ".utoc") for p in mods}
        out = {}
        for path in paths:
            if path not in mods:
                continue
            mine, lines = mods[path][1], []
            overlap = [q for q in mods if q != path and mods[q][1].keys() & mine.keys()]
            later = sorted(q.name for q in overlap if order[q] > order[path] and q not in plan)
            moved = sorted(q.name for q in overlap if order[q] > order[path] and q in plan
                           and q not in paths)
            if later:
                lines.append(f"Loads before {_list(later)}, which keep their changes where they overlap.")
            if moved:
                lines.append(f"{_list(moved)} get a new load number, so they still load after it.")
            if path in plan and path.stem != plan[path]:
                lines.append(f"Installs as {plan[path]}, a load number safe from game updates.")
            out[path] = lines
        return out

    def _install(self, paths):
        for path in paths:
            if path.suffix.lower() == ".utoc" and not Container(path).entries():
                raise ManageError(f"{path.name} is not a Tekken 8 mod")
        plan = self.plan((), [p for p in paths if p.suffix.lower() == ".utoc"])
        taken = self._taken() | {load_order(n + ".utoc") for n in plan.values()}
        names = []
        for p in paths:
            if p in plan:
                names.append(plan[p])
            elif p.suffix.lower() != ".utoc" and load_order(p.name) <= 103:  # contents unknown
                names.append(numbered(p.stem, pick_number(103, None, taken)))
                taken.add(load_order(names[-1] + ".utoc"))
            else:
                names.append(p.stem)
        if len({n.lower() for n in names}) < len(names):
            raise ManageError("Two of the mods have the same file name")
        moves = [(p, p.with_name(stem + p.suffix)) for path, stem in plan.items()
                 if path not in paths for p in parts(path)]
        with tempfile.TemporaryDirectory() as tmp:
            added = []
            for i, path in enumerate(paths):
                for p in parts(path):
                    copy = Path(tmp) / str(i) / p.name
                    copy.parent.mkdir(exist_ok=True)
                    shutil.copyfile(p, copy)
                    added.append((copy, self.game.mods / (names[i] + p.suffix.lower())))
            self._do("install", moves, added)
        return [self.game.mods / (n + p.suffix.lower()) for n, p in zip(names, paths)]

    def remove(self, path):
        """Move a mod out of the game folder. undo() brings it back."""
        self._guard()
        shelf = self._shelf()
        self._do("remove", [(p, shelf / p.name) for p in parts(path)])

    def clear(self, found=None):
        """Set every mod aside in one backup, put the game's own start screen picture back and
        turn off the tools that replace it. undo() reverses all of it."""
        self._guard()
        found = found or startscreen.look(self.game.folder)
        shelf = self._shelf("backups")
        mods = len(self.game.installed())
        out = []
        for d in game_mod.MOD_DIRS:
            root = self.game.paks / d
            if root.is_dir():
                out += [(p, shelf / d / p.relative_to(root)) for p in sorted(root.rglob("*")) if p.is_file()]
        left = [] if not found.steam_running else list(found.launch)
        with tempfile.TemporaryDirectory(dir=self.state if self.state.is_dir() else None) as tmp:
            into = []

            def replace(path, name, data):
                new = Path(tmp) / f"{len(into)}-{path.name}"
                new.write_bytes(data)
                out.append((path, shelf / name))
                into.append((new, path))

            if found.original:
                replace(found.splash, "Splash.bmp", found.original.read_bytes())
            for i, manifest in enumerate(found.addons):
                text = startscreen.without_addon(manifest.read_text("utf-8"))
                replace(manifest, f"addon-{i + 1}/{manifest.name}", text.encode("utf-8"))
            for i, pictures in enumerate(found.lists):
                replace(pictures, f"addon-{i + 1}/{pictures.name}", b"")
            for i, ready in enumerate(found.waiting):
                out.append((ready, shelf / f"waiting-{i + 1}" / ready.name))
            for i, config in enumerate([] if found.steam_running else found.launch):
                text = startscreen.without_launch(config.read_bytes().decode("utf-8"))
                replace(config, f"steam-{i + 1}/{config.name}", text.encode("utf-8"))
            if not out:
                raise ManageError("No mods are installed and the start screen is the game's own")
            self._swap("remove all mods", out, into)
        return {"mods": mods, "picture": bool(found.original), "addons": len(found.addons),
                "launch": len(found.launch) - len(left), "launch_left": len(left), "backup": shelf}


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
