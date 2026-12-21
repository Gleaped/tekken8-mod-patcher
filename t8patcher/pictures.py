"""Pictures of costumes: from the download, chosen by the user, or the game's own."""
import hashlib
import io
import re
import struct
from pathlib import Path

from PIL import Image

from .cityhash import package_id
from .iostore import PACKAGE, PARTS

SIZE = 504, 688  # the game's own costume pictures
KINDS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
FORMATS = {b"PF_BC7\0": 98, b"PF_DXT1\0": 71, b"PF_DXT5\0": 77, b"PF_B8G8R8A8\0": 0}


def _decode(data):
    """Image from a cooked texture that keeps its largest size inline, or None."""
    for name, dxgi in FORMATS.items():
        at = data.find(struct.pack("<i", len(name)) + name)
        if at < 12:
            continue
        w, h = struct.unpack_from("<2I", data, at - 12)
        start = at + 4 + len(name) + 12
        size = w * h * 4 if not dxgi else (w + 3) // 4 * ((h + 3) // 4) * (8 if dxgi == 71 else 16)
        pixels = data[start:start + size]
        if not 0 < w <= 4096 or not 0 < h <= 4096 or len(pixels) < size:
            continue
        if not dxgi:
            return Image.frombytes("RGBA", (w, h), pixels, "raw", "BGRA")
        head = b"DDS " + struct.pack("<7I44x", 124, 0x81007, h, w, size, 0, 1) \
            + struct.pack("<2I4s5I", 32, 4, b"DX10", 0, 0, 0, 0, 0) \
            + struct.pack("<5I", 0x1000, 0, 0, 0, 0) + struct.pack("<5I", dxgi, 3, 0, 1, 0)
        with Image.open(io.BytesIO(head + pixels)) as im:
            return im.convert("RGBA")
    return None


def slot_picture(game, code, slot):
    """The game's own picture of a costume slot, or None."""
    pid = package_id(f"/Game/UI/Rep_Texture/CS_Slot_Thumb/{code}/T_UI_CS_Character_Slot_{code}_{slot}")
    got = game.package(pid)
    return _decode(got[1][pid + bytes([0, 0, 0, PACKAGE])]) if got else None


def _words(name):
    return set(re.findall(r"[a-z]+|\d+", name.lower())) - {"p"}


def nearby(utoc, source, unpacked):
    """The picture in a download that best fits one of its mods, or None."""
    utoc, source = Path(utoc), Path(source)
    if source.suffix.lower() in PARTS:  # a loose mod file: other files there may be unrelated
        return next((p for k in KINDS if (p := utoc.with_suffix(k)).is_file()), None)
    root = source if source.is_dir() else Path(unpacked)
    found = [p for p in root.rglob("*") if p.suffix.lower() in KINDS and p.is_file()]

    def score(p):
        same = len(_words(p.stem) & _words(utoc.stem))
        shared = len([a for a in p.parents if a in utoc.parents])
        return -same, -shared, str(p)

    # A picture beside a different mod in the same download is not this one's.
    found = [p for p in found if p.parent in utoc.parents or score(p)[0]]
    return min(found, key=score, default=None)


class Pictures:
    """Pictures kept for mods. They follow a mod's contents, not its file name."""

    def __init__(self, folder):
        self.folder = Path(folder)

    def _file(self, utoc):
        return self.folder / (hashlib.sha1(Path(utoc).read_bytes()).hexdigest() + ".png")

    def get(self, utoc):
        try:
            with Image.open(self._file(utoc)) as im:
                return im.convert("RGBA")
        except OSError:
            return None

    def set(self, utoc, source):
        with Image.open(source) as im:
            im = im.convert("RGBA")
        im.thumbnail(SIZE)
        self.folder.mkdir(parents=True, exist_ok=True)
        im.save(self._file(utoc))

    def copy(self, old, new):
        if self._file(old).is_file():
            self.set(new, self._file(old))
