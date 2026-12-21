"""Reader for Unreal Engine 5 IoStore containers (.utoc / .ucas)."""
import ctypes
import re
import struct
import zlib
from collections import namedtuple
from pathlib import Path

MAGIC = b"-==--==--==--==-"
PACKAGE, CONTAINER_HEADER = 1, 6
PACKAGE_CHUNKS = (1, 2, 3, 4)  # export data and the three kinds of bulk data
NONE = 0xFFFFFFFF
PARTS = (".utoc", ".ucas", ".pak", ".sig")  # the files of one mod

# What the game's package store knows about one package before it opens it.
# `shaders` is the raw list of 20-byte shader map hashes.
Entry = namedtuple("Entry", "exports bundles imports shaders", defaults=(b"",))


class ContainerError(Exception):
    """The container is damaged, encrypted or in an unsupported format."""


class OodleMissing(ContainerError):
    """The chunk is Oodle-compressed and no Oodle library was found."""


_oodle = None


def has_oodle():
    return _oodle is not None


def load_oodle(folders):
    """Look for an oo2core DLL in `folders`. Returns its path, or None."""
    global _oodle
    for folder in folders:
        for path in sorted(Path(folder).glob("oo2core_*_win64.dll")):
            try:
                fn = ctypes.CDLL(str(path)).OodleLZ_Decompress
            except (OSError, AttributeError):
                continue
            fn.restype = ctypes.c_int64
            fn.argtypes = (
                [ctypes.c_char_p, ctypes.c_int64, ctypes.c_char_p, ctypes.c_int64]
                + [ctypes.c_int] * 3
                + [ctypes.c_void_p] * 5
                + [ctypes.c_int64, ctypes.c_int]
            )
            _oodle = fn
            return path
    return None


def _decompress(method, data, size):
    if method == "zlib":
        out = zlib.decompress(data)
    elif method == "oodle":
        if _oodle is None:
            raise OodleMissing("Oodle library not found")
        buf = ctypes.create_string_buffer(size + 64)
        got = _oodle(data, len(data), buf, size, 1, 0, 0, None, None, None, None, None, 0, 3)
        out = buf.raw[:got] if got > 0 else b""
    else:
        raise ContainerError(f"unsupported compression {method!r}")
    if len(out) != size:
        raise ContainerError("a compressed block is damaged")
    return out


def load_order(name):
    """Unreal's load order for a container in Content/Paks, from its file name.

    "X_P" and "X_0_P" give the same order, which is why old mods can tie with
    the game's own patch files.
    """
    stem = Path(name).stem
    if not stem.lower().endswith("_p"):
        return 3
    m = re.search(r"_(\d+)_P$", stem, re.I)
    version = int(m[1]) + 1 if m else 1
    return 3 + 100 * version


class Stored:
    """A chunk that has not been read from its container yet."""

    def __init__(self, container, k):
        self.container, self.k = container, k

    def __len__(self):
        return self.container._spans[self.k][1]

    def blocks(self):
        return self.container.stored(self.k)


class Container:
    def __init__(self, utoc):
        self.path = Path(utoc)
        self.order = load_order(self.path.name)
        try:
            self._parse(self.path.read_bytes())
        except (struct.error, IndexError, UnicodeDecodeError) as e:
            raise ContainerError(f"{self.path.name} is damaged: {e}") from e

    def _parse(self, b):
        if b[:16] != MAGIC:
            raise ContainerError(f"{self.path.name} is not an IoStore container")
        self.version = b[16]
        head, n, blocks, _, methods, method_len, self.block_size, dir_size, _ = (
            struct.unpack_from("<9I", b, 20))
        self.encrypted = bool(b[80] & 2)
        seeds, = struct.unpack_from("<I", b, 84)
        unhashed, = struct.unpack_from("<I", b, 96)
        i = head
        self.ids = [b[i + 12 * k:i + 12 * k + 12] for k in range(n)]
        i += 12 * n
        self._spans = [(int.from_bytes(b[i + 10 * k:i + 10 * k + 5], "big"),
                        int.from_bytes(b[i + 10 * k + 5:i + 10 * k + 10], "big"))
                       for k in range(n)]
        i += 10 * n + 4 * seeds + 4 * unhashed
        self._blocks = b[i:i + 12 * blocks]
        i += 12 * blocks
        self._methods = ["none"] + [
            b[i + method_len * k:i + method_len * (k + 1)].rstrip(b"\0").decode("ascii").lower()
            for k in range(methods)]
        i += method_len * methods
        if b[80] & 4:  # signed: hash size, two signatures, one SHA1 per block
            sig, = struct.unpack_from("<I", b, i)
            i += 4 + 2 * sig + 20 * blocks
        self._dir = b[i:i + dir_size]
        if len(b) < i + dir_size:
            raise ContainerError(f"{self.path.name} is cut short")
        self._names = self._index = None

    @property
    def names(self):
        """Chunk index -> asset path. Empty if the container has no directory."""
        if self._names is None:
            try:
                self._names = self._read_names() if self._dir and not self.encrypted else {}
            except (struct.error, IndexError, UnicodeDecodeError):
                self._names = {}  # names are only used for display
        return self._names

    def _read_names(self):
        b, pos = self._dir, 0

        def u32(count):
            nonlocal pos
            out = struct.unpack_from(f"<{count}I", b, pos)
            pos += 4 * count
            return out

        def text():
            nonlocal pos
            size, = struct.unpack_from("<i", b, pos)
            pos += 4
            raw = b[pos:pos + (size if size >= 0 else -2 * size)]
            pos += len(raw)
            return raw.decode("utf-16le" if size < 0 else "latin1").rstrip("\0")

        mount = text()
        dirs = [u32(4) for _ in range(u32(1)[0])]
        files = [u32(3) for _ in range(u32(1)[0])]
        strings = [text() for _ in range(u32(1)[0])]
        out, stack = {}, [(0, mount)] if dirs else []
        while stack:
            d, prefix = stack.pop()
            while d != NONE:
                name, child, sibling, f = dirs[d]
                here = prefix + (strings[name] + "/" if name != NONE else "")
                while f != NONE:
                    out[files[f][2]] = here + strings[files[f][0]]
                    f = files[f][1]
                if child != NONE:
                    stack.append((child, here))
                d = sibling
        return out

    def package_names(self):
        """Package id -> asset path."""
        return {self.ids[k][:8]: p for k, p in self.names.items()
                if self.ids[k][11] == PACKAGE}

    def read(self, k):
        if self.encrypted:
            raise ContainerError(f"{self.path.name} is encrypted")
        start, size = self._spans[k]
        bs = self.block_size
        first, last = start // bs, (start + size + bs - 1) // bs
        out = []
        with open(self.path.with_suffix(".ucas"), "rb") as f:
            for q in range(first, last):
                e = self._blocks[12 * q:12 * q + 12]
                f.seek(int.from_bytes(e[:5], "little"))
                packed, raw = int.from_bytes(e[5:8], "little"), int.from_bytes(e[8:11], "little")
                data = f.read(packed)
                if len(data) != packed:
                    raise ContainerError(f"{self.path.stem}.ucas is cut short")
                out.append(data[:raw] if e[11] == 0
                           else _decompress(self._methods[e[11]], data, raw))
        skip = start - first * bs
        return b"".join(out)[skip:skip + size]

    def stored(self, k):
        """Blocks of a chunk as they are on disk: [(method, unpacked size, bytes)]."""
        start, size = self._spans[k]
        out = []
        with open(self.path.with_suffix(".ucas"), "rb") as f:
            for q in range(start // self.block_size, -(-(start + size) // self.block_size)):
                e = self._blocks[12 * q:12 * q + 12]
                f.seek(int.from_bytes(e[:5], "little"))
                data = f.read(int.from_bytes(e[5:8], "little"))
                if len(data) != int.from_bytes(e[5:8], "little"):
                    raise ContainerError(f"{self.path.stem}.ucas is cut short")
                out.append((self._methods[e[11]], int.from_bytes(e[8:11], "little"), data))
        return out

    def load(self, k):
        """Asset data as bytes; anything else as a Stored, which is copied as it is."""
        plain = self._spans[k][0] % self.block_size or self.block_size != 65536
        if self.ids[k][11] == PACKAGE or plain or self.encrypted:
            return self.read(k)
        return Stored(self, k)

    def find(self, pid):
        """Chunk indexes of one package, including its bulk data."""
        if self._index is None:
            self._index = {}
            for k, i in enumerate(self.ids):
                if i[11] in PACKAGE_CHUNKS:
                    self._index.setdefault(i[:8], []).append(k)
        return self._index.get(pid, [])

    def chunks(self, kind):
        return [k for k, i in enumerate(self.ids) if i[11] == kind]

    def entries(self):
        """Package id -> Entry, from the container header."""
        out = {}
        for k in self.chunks(CONTAINER_HEADER):
            h = self.read(k)
            try:
                n, = struct.unpack_from("<I", h, 16)
                base = 20 + 8 * n + 4
                for j in range(n):
                    e = base + 24 * j
                    exports, bundles, count, offset = struct.unpack_from("<4I", h, e)
                    at = e + 8 + offset
                    ids = tuple(h[at + 8 * x:at + 8 * x + 8] for x in range(count))
                    if ids and len(ids[-1]) != 8:
                        raise ContainerError(f"{self.path.name}: package list is damaged")
                    count, offset = struct.unpack_from("<2I", h, e + 16)
                    at = e + 16 + offset
                    out[h[20 + 8 * j:28 + 8 * j]] = Entry(
                        exports, bundles, ids, h[at:at + 20 * count])
            except struct.error as e:
                raise ContainerError(f"{self.path.name}: package list is damaged") from e
        return out
