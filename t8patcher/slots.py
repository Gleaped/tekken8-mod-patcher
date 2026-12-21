"""Work out which costume a mod replaces and move it to another costume slot.

A slot is an item package, IP_<character>_bdf_<slot>. It imports three small
packages, and one of them (BI_) names the costume's mesh. Moving a costume keeps
the target slot's own item package and points it at private copies of the mod's
packages, so only that slot changes.
"""
import re
import shutil
import struct
import zlib
from pathlib import Path

from . import package
from .cityhash import package_id
from .iostore import PACKAGE, PACKAGE_CHUNKS, Container, ContainerError
from .writer import write_container

SLOTS = ("1p", "1p_v1", "1p_v2", "1p_p", "1p_v3", "sp01")
# Extra costumes that a mod may replace. They are not offered as a place to install to.
EXTRAS = """80s_hiphop acala battle_sirius beast_dogi bewitching bijou black_suit black_wrestler
blackmottled bluecaw cheering demon_dogi detective diablo_jacket elegant_style farmer goodold
guardian honeybee ift_bk intelligence kimono luxurysuit miko mods_style nike paint pantsdress
phoenix_dress plant_suit president ranger red_dogi rudo_jaguar sbq_armor school_uniform sengoku
shaman skull_coat sneaking street summer_style underground_suit whitetiger yuzen_dogi""".split()


class SlotError(Exception):
    """The costume cannot be moved; nothing was written."""


def item_name(code, slot):
    return f"/Game/Character/Item/Item_Prefab/{code}/bdf/IP_{code}_bdf_{slot}"


def item_id(code, slot):
    return package_id(item_name(code, slot))


def slots(game, code):
    """The character's four costume slots, in order."""
    return [s for s in SLOTS if item_id(code, s) in game.packages][:4]


def all_slots(game, code):
    return [s for s in (*SLOTS, *EXTRAS) if item_id(code, s) in game.packages]


def label(game, code, slot):
    four = slots(game, code)
    return f"Costume {four.index(slot) + 1}" if slot in four else f"Extra costume ({slot})"


def last(name):
    return name.rsplit("/", 1)[-1]


class View:
    """The game's packages with one mod on top."""

    def __init__(self, game, container=None, entries=None):
        self.game, self.mod, self.own = game, container, entries or {}
        self._cache = {}

    def get(self, pid):
        """(Entry, {chunk id: data}, package name) or None."""
        if pid not in self._cache:
            found = None
            if pid in self.own:
                chunks = {self.mod.ids[k]: self.mod.load(k) for k in self.mod.find(pid)}
                found = self.own[pid], chunks
            elif pid in self.game.packages:
                found = self.game.package(pid)
            data = found and found[1].get(pid + bytes([0, 0, 0, PACKAGE]))
            self._cache[pid] = (*found, package.package_name(data)[1]) if data else None
        return self._cache[pid]

    def data(self, pid):
        return self.get(pid)[1][pid + bytes([0, 0, 0, PACKAGE])]

    def links(self, pid, item=True):
        """Packages this one uses. For mod and item packages, also those it only names."""
        if pid not in self.own and not item:  # quick: the game's files are not opened
            entry = self.game.entry(pid)
            out = set(entry.imports) if entry else set()
        else:
            got = self.get(pid)
            if not got:
                return set()
            out = set(got[0].imports)
            out |= {package_id(n) for n in package.names(self.data(pid)) if n.startswith("/")}
        out.discard(pid)
        return {i for i in out if i in self.own or i in self.game.packages}

    def reach(self, start):
        """{package id: links} for everything that item package `start` leads to."""
        items = {start} | self.links(start)
        out, todo = {}, [start]
        while todo:
            pid = todo.pop()
            if pid not in out:
                out[pid] = self.links(pid, pid in items)
                todo += out[pid] - out.keys()
        return out


class Layers:
    """Several mods for one costume read as one, the later loading ones on top.

    A costume often comes as a base mod and smaller mods that change some of its
    parts, such as colours. Moving only one of them would leave the others behind.
    """

    def __init__(self, paths):
        self.layers = sorted((Container(p) for p in paths), key=lambda c: (c.order, c.path.name))
        self.path, self.order = self.layers[-1].path, self.layers[-1].order
        self._entries, owner = {}, {}
        for c in self.layers:
            for pid, entry in c.entries().items():
                self._entries[pid], owner[pid] = entry, c
        chunks = {}
        for c in self.layers:
            for k, i in enumerate(c.ids):
                if i[11] in PACKAGE_CHUNKS:
                    if owner.get(i[:8]) is c:
                        chunks[i] = c, k
                elif i[11] != 6:  # container headers are written again
                    chunks[i] = c, k
        self.ids, self._from = list(chunks), list(chunks.values())
        self.names = {n: c.names[k] for n, (c, k) in enumerate(self._from) if k in c.names}
        self._index = {}
        for n, i in enumerate(self.ids):
            if i[11] in PACKAGE_CHUNKS:
                self._index.setdefault(i[:8], []).append(n)

    def entries(self):
        return dict(self._entries)

    def load(self, n):
        c, k = self._from[n]
        return c.load(k)

    def find(self, pid):
        return self._index.get(pid, [])

    def package_names(self):
        return {self.ids[k][:8]: p for k, p in self.names.items() if self.ids[k][11] == PACKAGE}


def _meshes(view, code, slot):
    """Item packages and meshes that belong to a slot."""
    ip = item_id(code, slot)
    found = {ip}
    for pid in view.links(ip):
        got = view.get(pid)
        if got and last(got[2]).startswith("BI_"):
            found |= {pid} | {package_id(n) for n in package.names(view.data(pid))
                              if n.startswith("/") and last(n).startswith("SK_")}
    return found


def codes(names):
    return sorted({m[1].lower() for n in names
                   for m in re.finditer(r"(?:_CH|IP|BI)_([a-z0-9]{3})_(?:bd[a-z]|body)_", n, re.I)})


def replaced(game, container, entries):
    """[(character code, slot)] whose costume this mod replaces."""
    view, out = View(game, container, entries), []
    for code in codes(container.names.values()):
        where = all_slots(game, code)
        found = [s for s in where if _meshes(view, code, s) & entries.keys()]
        if not found:  # perhaps only materials or textures of one costume
            mine = {pid for pid in entries
                    if f"_{code}_" in last(container.package_names().get(pid, "")).lower()}
            found = [s for s in where if view.reach(item_id(code, s)).keys() & mine] if mine else []
        out += [(code, s) for s in found]
    return out


def _private(name, tag):
    """A name of the same length that no other package uses."""
    cut = name.index("/", 1) + 1
    room = len(name) - len(last(name)) - 1 - cut
    if room < len(tag):
        raise SlotError(f"{last(name)} has a path that is too short to copy")
    return name[:cut] + tag + name[cut + len(tag):]


def _part(view, pid):
    """(class, public hash) of an item package's asset."""
    exports = package.Header(view.data(pid)).public_exports() if view.get(pid) else []
    if len(exports) != 1:
        raise SlotError("The costume's item files are not laid out as expected")
    return exports[0][1], exports[0][0]


def _point(view, target_ip, source_ip, new_ids):
    """The target slot's item package, using the source slot's parts."""
    entry, chunks = view.game.package(target_ip)
    key = target_ip + bytes([0, 0, 0, PACKAGE])
    data = bytearray(chunks[key])
    parts = {}
    for pid in view.get(source_ip)[0].imports:
        kind, public = _part(view, pid)
        parts[kind] = pid, public
    stock = View(view.game)
    h, imports = package.Header(bytes(data)), list(entry.imports)
    done = 0
    for ref in h.imports():
        if ref >> 62 != 2 or ref == (1 << 64) - 1:
            continue
        p, q = ref >> 32 & 0x3FFFFFFF, ref & 0xFFFFFFFF
        kind, public = _part(stock, entry.imports[p])
        at = h.hashes_at + 8 * q
        if kind not in parts or struct.unpack_from("<Q", data, at)[0] != public:
            raise SlotError("The game's costume slots are not laid out as expected")
        pid, export = parts[kind]
        imports[p] = new_ids.get(pid, pid)
        struct.pack_into("<Q", data, at, export)
        done += 1
    if done != len(entry.imports):
        raise SlotError("The game's costume slots are not laid out as expected")
    return entry._replace(imports=tuple(imports)), bytes(data)


def move(game, utoc, code, source, target, folder, layers=()):
    """Write a copy of the mod that puts its costume in another slot.

    layers: other mods for the same costume, which go into the copy with it.
    Returns (path of the new .utoc, names of parts that were left out). The
    original files are not changed.
    """
    utoc, folder = Path(utoc), Path(folder)
    c = Layers([utoc, *layers]) if layers else Container(utoc)
    entries = c.entries()
    view = View(game, c, entries)
    if source == target:
        raise SlotError("The costume is already in that slot")
    if target not in slots(game, code):
        raise SlotError("This character does not have that slot")
    start = item_id(code, source)
    graph = view.reach(start)
    unread = [p for p in graph if p in entries and not view.get(p)]
    if unread:
        raise SlotError("Part of the mod is missing from its files")

    # Everything that is, or leads to, something the mod changes needs a copy.
    users = {}
    for pid, links in graph.items():
        for i in links:
            users.setdefault(i, set()).add(pid)
    changed, todo = set(), [p for p in graph if p in entries]
    while todo:
        pid = todo.pop()
        if pid not in changed:
            changed.add(pid)
            todo += users.get(pid, ())
    if start not in changed:
        raise SlotError("The mod does not change that costume")
    changed.discard(start)

    stem = re.sub(r"(_\d+)?_P$", "", utoc.stem, flags=re.I)
    stem = re.sub(rf"_{code}_({'|'.join(SLOTS)})$", "", stem) + f"_{code}_{target}"
    tag = f"T8{zlib.crc32((stem + source).encode()):08x}"[:9]
    names = {pid: view.get(pid)[2] for pid in changed}
    fresh = {pid: _private(n, tag) for pid, n in names.items()}
    new_ids = {pid: package_id(n) for pid, n in fresh.items()}
    if len(set(new_ids.values())) != len(new_ids) or any(
            i in game.packages or i in entries for i in new_ids.values()):
        raise SlotError("Could not make unique names for the copies")

    out, out_entries, out_names = {}, {}, {}

    def put(pid, entry, chunks, name):
        out.update(chunks)
        out_entries[pid] = entry
        out_names[pid] = "Polaris/Content/" + name.split("/", 2)[-1] + ".uasset"

    for pid in changed:
        entry, chunks, name = view.get(pid)
        data = view.data(pid)
        renames = {names[i]: fresh[i] for i in graph[pid] if i in fresh}
        index, _ = package.package_name(data)
        base = package.names(data)[index]
        renames[base] = _private(base, tag)
        new = new_ids[pid]
        copies = {new + k[8:]: v for k, v in chunks.items()}
        copies[new + bytes([0, 0, 0, PACKAGE])] = package.replace_names(data, renames)
        entry = entry._replace(imports=tuple(new_ids.get(i, i) for i in entry.imports))
        put(new, entry, copies, fresh[pid])

    # Keep parts that are not tied to a costume slot, such as hair or a face.
    other = set()
    for slot in all_slots(game, code):
        if slot != source:
            other |= view.reach(item_id(code, slot)).keys()
    dropped = []
    for pid in entries.keys() - graph.keys():
        got = view.get(pid)
        if not got:
            raise SlotError("Part of the mod is missing from its files")
        if pid in other or "/CS_Slot_Thumb/" in got[2]:
            dropped.append(last(got[2]))
        else:
            put(pid, *got)

    ip = item_id(code, target)
    entry, data = _point(view, ip, start, new_ids)
    put(ip, entry, {ip + bytes([0, 0, 0, PACKAGE]): data}, item_name(code, target))
    for pid, e in out_entries.items():
        bad = package.problems(out[pid + bytes([0, 0, 0, PACKAGE])], e)
        if bad:
            raise SlotError(f"The moved costume failed a check: {out_names[pid]} {bad[0]}")
    # Shader code and anything else that is not part of a package.
    for k, i in enumerate(c.ids):
        if i[11] not in (1, 2, 3, 4, 6):
            out[i] = c.load(k)

    folder.mkdir(parents=True, exist_ok=True)
    new = folder / f"{stem}_P.utoc"
    write_container(new, out, out_entries, out_names)
    if utoc.with_suffix(".pak").is_file():
        shutil.copyfile(utoc.with_suffix(".pak"), new.with_suffix(".pak"))
    return new, sorted(dropped)
