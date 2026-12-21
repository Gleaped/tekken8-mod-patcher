"""The installed game: where it is, what it contains and what is running."""
import os
import re
import struct
import subprocess
from pathlib import Path

from . import packs
from .iostore import PACKAGE, Container, ContainerError

EXE = "Polaris-Win64-Shipping.exe"
MOD_DIRS = ("~mods", "LogicMods")
COMMON = r"steamapps\common\TEKKEN 8"


def find_game():
    """The Tekken 8 folder from Steam's own library list, or None."""
    roots = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            roots.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    roots.append(Path(r"C:\Program Files (x86)\Steam"))
    for root in list(roots):
        vdf = root / "steamapps" / "libraryfolders.vdf"
        if vdf.is_file():
            text = vdf.read_text("utf-8", "replace")
            roots += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    for root in roots:
        if (root / COMMON / "Polaris/Content/Paks").is_dir():
            return Path(os.path.realpath(root / COMMON))  # as the folder is spelt on disk
    return None


def is_running():
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {EXE}", "/NH"], capture_output=True,
                         text=True, errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if out.returncode:
        raise RuntimeError("could not check whether the game is running")
    return EXE.lower()[:25] in out.stdout.lower()


class Game:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.paks = self.folder / "Polaris/Content/Paks"
        if not self.paks.is_dir():
            raise FileNotFoundError(f"No Tekken 8 found in {folder}")
        self.mods = self.paks / "~mods"
        self._packages = self._natives = self._names = self._index = None
        self._open = {}
        self.skipped = []

    @property
    def packages(self):
        """Package id -> [(load order, file name, Entry)] for the game's own files."""
        if self._packages is None:
            found = {}
            for utoc in sorted(self.paks.glob("*.utoc")):
                if utoc.name == "global.utoc" or not utoc.name.startswith("pakchunk"):
                    continue
                try:
                    c = Container(utoc)
                    entries = c.entries()
                    self._open[utoc.name] = c
                except (ContainerError, OSError) as e:
                    self.skipped.append(f"{utoc.name}: {e}")
                    continue
                for pid, entry in entries.items():
                    found.setdefault(pid, []).append((c.order, utoc.name, entry))
            if not found:
                raise ContainerError("The game's files could not be read")
            self._packages = found
        return self._packages

    @property
    def names(self):
        """Package id -> asset path for the game's own files."""
        if self._names is None:
            self.packages
            self._names = {}
            for c in self._open.values():
                self._names |= c.package_names()
        return self._names

    @property
    def index(self):
        if self._index is None:
            from .check import CHARACTERS
            self._index = packs.Index(self, set(CHARACTERS) - packs.SHARED)
        return self._index

    def _find(self, pid):
        """(Entry, container, chunk indexes) of the copy of a package the game uses."""
        for _, name, entry in sorted(self.packages.get(pid, ()), key=lambda f: -f[0]):
            c = self._open[name]
            found = c.find(pid)
            if any(c.ids[k][11] == PACKAGE for k in found):
                return entry, c, found
        return None

    def entry(self, pid):
        found = self._find(pid)
        return found and found[0]

    def package(self, pid):
        """(Entry, {chunk id: data}) of one of the game's own packages, or None."""
        found = self._find(pid)
        return found and (found[0], {found[1].ids[k]: found[1].load(k) for k in found[2]})

    @property
    def natives(self):
        """Ids of every native class and object in this build, or None if unreadable."""
        if self._natives is None:
            try:
                d = Container(self.paks / "global.utoc").read(0)
                names, size = struct.unpack_from("<2I", d, 0)
                p = 16 + 10 * names + size
                count, = struct.unpack_from("<i", d, p)
                if p + 4 + 32 * count != len(d):
                    raise ContainerError("unexpected script object table")
                self._natives = {struct.unpack_from("<Q", d, p + 12 + 32 * i)[0]
                                 for i in range(count)}
            except (ContainerError, OSError, struct.error) as e:
                self.skipped.append(f"global.utoc: {e}")
                self._natives = set()
        return self._natives or None

    def installed(self):
        """Paths of installed mod containers, including .pak-only mods."""
        out = []
        for d in MOD_DIRS:
            files = [p for p in (self.paks / d).rglob("*") if p.is_file()]
            utocs = [p for p in files if p.suffix.lower() == ".utoc"]
            has = {p.with_suffix("") for p in utocs}
            out += utocs + [p for p in files
                            if p.suffix.lower() == ".pak" and p.with_suffix("") not in has]
        return sorted(out)
