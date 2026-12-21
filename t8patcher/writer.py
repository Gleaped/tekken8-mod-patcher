"""Writer for IoStore containers.

New data is stored uncompressed. Chunks taken from another container keep the
compression they had.
"""
import struct

from .cityhash import path_hash
from .iostore import CONTAINER_HEADER, MAGIC, NONE, PACKAGE, Stored

BLOCK = 65536
MOUNT = "../../../"


def _hash(chunk_id, seed=0):
    h = seed or 0xCBF29CE484222325
    for b in chunk_id:
        h = (h * 0x100000001B3 & (1 << 64) - 1) ^ b
    return h


def _arrange(ids):
    """Order the chunks for the game's lookup table. Returns (ids, seeds)."""
    count = len(ids) | 1
    while True:
        found = _try_arrange(ids, count)
        if found:
            return found
        count = 2 * count + 1  # more buckets, so fewer chunks share one


def _try_arrange(ids, count):
    n = len(ids)
    buckets = {}
    for i in ids:
        buckets.setdefault(_hash(i) % count, []).append(i)
    slots, seeds, single = [None] * n, [0] * count, []
    for b, items in sorted(buckets.items(), key=lambda x: -len(x[1])):
        if len(items) == 1:
            single.append((b, items[0]))
            continue
        for seed in range(1, 500):
            want = [_hash(i, seed) % n for i in items]
            if len(set(want)) == len(want) and all(slots[w] is None for w in want):
                break
        else:
            return None
        for w, i in zip(want, items):
            slots[w] = i
        seeds[b] = seed
    free = (k for k, i in enumerate(slots) if i is None)
    for b, i in single:
        at = next(free)
        slots[at], seeds[b] = i, -at - 1
    return slots, seeds


def _header(container_id, entries):
    n, at, table, extra = len(entries), 24 * len(entries), b"", b""
    for j, e in enumerate(entries.values()):
        table += struct.pack("<4I", e.exports, e.bundles, len(e.imports), at + len(extra) - 24 * j - 8)
        extra += b"".join(e.imports)
        table += struct.pack("<2I", len(e.shaders) // 20, at + len(extra) - 24 * j - 16)
        extra += e.shaders + bytes(-len(e.shaders) % 8)
    return struct.pack("<2I", 0x496F436E, 2) + container_id + struct.pack("<I", n) \
        + b"".join(entries) + struct.pack("<I", len(table + extra)) + table + extra + bytes(20)


def _text(s):
    return struct.pack("<i", len(s) + 1) + s.encode("ascii") + b"\0"


def _directory(names):
    """Directory index. names: {chunk index: path below the mount point}."""
    strings, dirs, files = {}, [[NONE] * 4], []

    def string(s):
        return strings.setdefault(s, len(strings))

    known = {(): 0}
    for index, path in sorted(names.items()):
        *folders, name = path.split("/")
        here = ()
        for f in folders:
            parent, here = known[here], here + (f,)
            if here not in known:
                known[here] = len(dirs)
                dirs.append([string(f), NONE, dirs[parent][1], NONE])
                dirs[parent][1] = known[here]
        d = dirs[known[here]]
        files.append((string(name), d[3], index))
        d[3] = len(files) - 1
    return _text(MOUNT) + struct.pack("<I", len(dirs)) + b"".join(struct.pack("<4I", *d) for d in dirs) \
        + struct.pack("<I", len(files)) + b"".join(struct.pack("<3I", *f) for f in files) \
        + struct.pack("<I", len(strings)) + b"".join(_text(s) for s in strings)


def write_container(utoc, chunks, entries, names):
    """Write a .utoc and .ucas pair.

    chunks: {12-byte chunk id: bytes or Stored}; entries: {package id: Entry};
    names: {package id: path below the mount point}.
    """
    container_id = struct.pack("<Q", path_hash(utoc.stem))
    chunks = dict(chunks)
    chunks[container_id + bytes([0, 0, 0, CONTAINER_HEADER])] = _header(container_id, entries)
    ids, seeds = _arrange(list(chunks))
    spans, blocks, methods, start, at = b"", [], ["none"], 0, 0
    with open(utoc.with_suffix(".ucas"), "wb") as f:
        for i in ids:
            data = chunks[i]
            spans += start.to_bytes(5, "big") + len(data).to_bytes(5, "big")
            for method, size, part in data.blocks() if isinstance(data, Stored) else (
                    ("none", len(data[p:p + BLOCK]), data[p:p + BLOCK])
                    for p in range(0, len(data), BLOCK)):
                if method not in methods:
                    methods.append(method)
                blocks.append(at.to_bytes(5, "little") + len(part).to_bytes(3, "little")
                              + size.to_bytes(3, "little") + bytes([methods.index(method)]))
                part += bytes(-len(part) % 16)
                f.write(part)
                at += len(part)
            start += -(-len(data) // BLOCK) * BLOCK
    listing = _directory({k: names[i[:8]] for k, i in enumerate(ids)
                          if i[11] == PACKAGE and i[:8] in names})
    head = bytearray(144)
    head[:16], head[16], head[80] = MAGIC, 5, 8 | (len(methods) > 1)
    packing = b"".join(m.capitalize().encode().ljust(32, b"\0") for m in methods[1:])
    struct.pack_into("<9I", head, 20, 144, len(ids), len(blocks), 12, len(methods) - 1, 32, BLOCK,
                     len(listing), 1)
    head[56:64] = container_id
    struct.pack_into("<IQ", head, 84, len(seeds), (1 << 64) - 1)
    # Per-chunk metadata: a 32-byte hash, which the game does not verify, and flags.
    utoc.write_bytes(bytes(head) + b"".join(ids) + spans + struct.pack(f"<{len(seeds)}i", *seeds)
                     + b"".join(blocks) + packing + listing + bytes(33 * len(ids)))
