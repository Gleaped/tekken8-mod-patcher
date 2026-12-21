"""Consistency checks on a cooked package (.uasset inside a container)."""
import struct

from .cityhash import name_hash

EXPORT_SIZE = 72


class Header:
    def __init__(self, d):
        (_, self.size, *_, self.hashes_at, self.imports_at, self.exports_at,
         self.bundles_at, self.graph_at) = struct.unpack_from("<6I5i", d, 0)
        self.data = d

    def public_exports(self):
        """[(public hash, class)] of the exports other packages can use."""
        out = []
        for at in range(self.exports_at, self.bundles_at, EXPORT_SIZE):
            kind, = struct.unpack_from("<Q", self.data, at + 32)
            public, = struct.unpack_from("<Q", self.data, at + 56)
            if public:
                out.append((public, kind))
        return out

    def imports(self):
        n = (self.exports_at - self.imports_at) // 8
        return struct.unpack_from(f"<{n}Q", self.data, self.imports_at)

    def script_imports(self):
        return [i for i in self.imports() if i >> 62 == 1]


def problems(d, entry):
    """Why the loader would run past this package's header, or [].

    Walks the same tables the game walks, using the export, bundle and import
    counts from the package store entry.
    """
    try:
        h = Header(d)
        exports = (h.bundles_at - h.exports_at) // EXPORT_SIZE
        if exports != entry.exports:
            return [f"has {exports} exports but is registered with {entry.exports}"]
        p = h.graph_at + 16 * entry.bundles
        arcs, = struct.unpack_from("<i", d, p)
        p += 4 + 8 * arcs
        for i in range(len(entry.imports)):
            if arcs < 0 or p + 4 > h.size:
                return [f"has data for {i} imports but is registered with {len(entry.imports)}"]
            arcs, = struct.unpack_from("<i", d, p)
            p += 4 + 9 * arcs
        if p != h.size:
            return [f"load graph ends at byte {p}, header at {h.size}"]
    except struct.error:
        return ["header is damaged"]
    return []


def _names_at(d):
    """Offset, length and wide flag of each entry in the name table."""
    count, _ = struct.unpack_from("<2I", d, 44)
    at = 60 + 10 * count
    out = []
    for k in range(count):
        size, = struct.unpack_from(">H", d, 60 + 8 * count + 2 * k)
        wide, size = bool(size & 0x8000), size & 0x7FFF
        out.append((at, size, wide))
        at += size * (2 if wide else 1)
    return out


def names(d):
    return [d[a:a + n * (2 if w else 1)].decode("utf-16le" if w else "latin1")
            for a, n, w in _names_at(d)]


def package_name(d):
    """(name table index, full package name)."""
    index, number = struct.unpack_from("<2I", d, 8)
    base = names(d)[index & 0x3FFFFFFF]
    return index & 0x3FFFFFFF, base + (f"_{number - 1}" if number else "")


def replace_names(d, new):
    """Replace name table entries. Lengths must match, so that nothing moves."""
    d = bytearray(d)
    for k, (at, size, wide) in enumerate(_names_at(d)):
        if wide:
            continue
        to = new.get(d[at:at + size].decode("latin1"))
        if to is not None:
            if len(to) != size:
                raise ValueError("replacement name has a different length")
            d[at:at + size] = to.encode("latin1")
            struct.pack_into("<Q", d, 60 + 8 * k, name_hash(to))
    return bytes(d)
