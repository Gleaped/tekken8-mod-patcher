"""The start screen picture, and the tools that replace it.

The game shows Polaris/Content/Splash/Splash.bmp while it starts. Wallpaper Studio's Tekken 8
add-on puts a new picture there after every sync and, through a Steam launch option, at every
launch. It keeps the game's own picture in its backups folder as Splash.original.bmp.
"""
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

APP_ID = "1778820"
SPLASH = Path("Polaris/Content/Splash/Splash.bmp")
ORIGINAL = "Splash.original.bmp"
MARKERS = ("splash.py", "wallpaperstudio")  # in a launch option that runs a start screen tool


def studio_folders():
    """Where Wallpaper Studio may be installed."""
    local = os.environ.get("LOCALAPPDATA")
    found = [Path(r"C:\Mod Tools\WallpaperStudio"), Path.home() / "WallpaperStudio"]
    if local:
        found.append(Path(local) / "Programs" / "WallpaperStudio")
    return found


def steam_folders():
    roots = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            roots.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    roots.append(Path(r"C:\Program Files (x86)\Steam"))
    return roots


def steam_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq steam.exe", "/NH"],
                             capture_output=True, text=True, errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        return False
    return "steam.exe" in out.stdout.lower()


def unique(folders):
    seen, out = set(), []
    for f in folders:
        key = os.path.normcase(os.path.realpath(f))
        if key not in seen:
            seen.add(key)
            out.append(Path(f))
    return out


def is_bmp(path):
    try:
        with open(path, "rb") as f:
            return f.read(2) == b"BM"
    except OSError:
        return False


def same(a, b):
    try:
        return a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()
    except OSError:
        return False


@dataclass
class Findings:
    splash: Path                                 # the picture the game shows
    original: Path = None                        # the game's own picture, when another is shown
    addons: list = field(default_factory=list)   # switched-on add-on manifests that change it
    launch: list = field(default_factory=list)   # Steam settings whose launch options change it
    lists: list = field(default_factory=list)    # add-on picture lists, emptied so a launch adds none
    waiting: list = field(default_factory=list)  # pictures an add-on made ready for the next launch
    steam_running: bool = False

    @property
    def changed(self):
        return bool(self.original or self.addons or self.launch or self.lists or self.waiting)


def _addon_writes_splash(folder):
    for name in ("addon.json", "targets.json"):
        try:
            if "splash.bmp" in (folder / name).read_text("utf-8", "replace").lower():
                return True
        except OSError:
            pass
    return False


def look(game_folder, studios=None, steams=None, running=None):
    """What replaced the start screen picture, and the game's own picture if it was kept."""
    splash = Path(game_folder) / SPLASH
    found = Findings(splash)
    originals = []
    for studio in unique(studio_folders() if studios is None else studios):
        for manifest in sorted(Path(studio).glob("addons/*/addon.json")):
            folder = manifest.parent
            if not _addon_writes_splash(folder):
                continue
            originals.append(folder / "backups" / ORIGINAL)
            pictures = folder / "images.txt"
            if pictures.is_file() and pictures.read_text("utf-8", "replace").strip():
                found.lists.append(pictures)
            outs = {folder}
            try:
                outs.add(Path(json.loads((folder / "splash_state.json").read_text("utf-8"))["out"]))
            except (OSError, ValueError, KeyError, TypeError):
                pass
            found.waiting += [f / "next_splash.bmp" for f in sorted(outs)
                              if (f / "next_splash.bmp").is_file()]
            try:
                if json.loads(manifest.read_text("utf-8")).get("enabled", True):
                    found.addons.append(manifest)
            except (OSError, ValueError):
                pass
    if splash.is_file():
        for o in originals:
            if is_bmp(o):
                if not same(o, splash):
                    found.original = o
                break
    for steam in unique(steam_folders() if steams is None else steams):
        for config in sorted(Path(steam).glob("userdata/*/config/localconfig.vdf")):
            try:
                text = config.read_bytes().decode("utf-8", "replace")
            except OSError:
                continue
            if any(any(m in v.lower() for m in MARKERS) for _, _, v in launch_options(text)):
                found.launch.append(config)
    found.steam_running = steam_running() if running is None else running
    return found


def without_addon(manifest_text):
    data = json.loads(manifest_text)
    data["enabled"] = False
    return json.dumps(data, indent=2)


def _blocks(text, key):
    """(start, end) of every { } block named `key` in a Steam settings file."""
    for m in re.finditer(r'"%s"\s*\{' % re.escape(key), text):
        depth, i, quoted = 0, m.end() - 1, False
        while i < len(text):
            c = text[i]
            if quoted:
                if c == "\\":
                    i += 1
                elif c == '"':
                    quoted = False
            elif c == '"':
                quoted = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    yield m.end(), i
                    break
            i += 1


def launch_options(text):
    """(start, end, value) of the game's launch options in a Steam settings file."""
    out = []
    for start, end in _blocks(text, APP_ID):
        for m in re.finditer(r'"LaunchOptions"\s*"((?:[^"\\]|\\.)*)"', text[start:end]):
            if m.group(1):
                out.append((start + m.start(1), start + m.end(1), m.group(1)))
    return out


def without_launch(text):
    """The settings file with the launch options that run a start screen tool cleared."""
    for start, end, value in reversed(launch_options(text)):
        if any(m in value.lower() for m in MARKERS):
            text = text[:start] + text[end:]
    return text
