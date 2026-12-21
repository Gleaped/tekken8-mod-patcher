"""Shortening the videos the game plays when it starts.

The game's videos are CRI USM files: a run of chunks, each with a 4-byte signature and a
big-endian size. A video is shortened by keeping its headers and only its first picture (one
thirtieth of a second, a key picture that shows on its own), then updating the frame count, file size and seek table
to match. The picture size and codec stay the same, so the player sees a normal video
that simply ends early. Replacing a video with one of another size can crash the game.
"""
import struct
from pathlib import Path

STARTUP = "Polaris/Content/Movies/usm/StartUp"
SHORT_FRAMES = 60  # a video with at most this many pictures counts as shortened
KEEP = 1  # pictures a shortened video keeps


class MovieError(Exception):
    """The file is not a video this app can shorten."""


_SIZE = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 8, 7: 8, 8: 4, 0xA: 4, 0xB: 8}
_FORMAT = {0: ">B", 1: ">b", 2: ">H", 3: ">h", 4: ">I", 5: ">i", 6: ">Q", 7: ">q", 8: ">f", 0xA: ">I"}


def chunks(data):
    """(offset, signature, total length, kind, channel, time) of each chunk."""
    at = 0
    while at + 8 <= len(data):
        size = struct.unpack_from(">I", data, at + 4)[0]
        if at + 8 + size > len(data) or size < 16:
            raise MovieError("The video ends in the middle of a chunk")
        yield (at, bytes(data[at:at + 4]), 8 + size, data[at + 15] & 3, data[at + 12],
               struct.unpack_from(">I", data, at + 16)[0])
        at += 8 + size
    if at != len(data):
        raise MovieError("The video has data after its last chunk")


def table(data, chunk):
    """Rows of the @UTF table in a header chunk, as {column: (value, offset, type)}."""
    base = chunk + 8 + struct.unpack_from(">H", data, chunk + 8)[0]
    if data[base:base + 4] != b"@UTF":
        raise MovieError("A video header is not readable")
    t = base + 8
    rows, strings, _, _, columns, width, count = struct.unpack_from(">HIIIHHI", data, t + 2)

    def text(offset):
        start = t + strings + offset
        return bytes(data[start:data.index(b"\0", start)]).decode("ascii", "replace")

    cols, p = [], t + 24
    for _ in range(columns):
        flags, name = data[p], text(struct.unpack_from(">I", data, p + 1)[0])
        p += 5
        storage, kind = flags & 0xF0, flags & 0x0F
        constant = None
        if storage == 0x30:
            constant, p = p, p + _SIZE[kind]
        cols.append((name, storage, kind, constant))
    out = []
    for r in range(count):
        q, row = t + rows + r * width, {}
        for name, storage, kind, constant in cols:
            if storage == 0x50:
                at, q = q, q + _SIZE[kind]
            elif storage == 0x30:
                at = constant
            else:
                continue
            if kind in _FORMAT and kind != 0xA:
                row[name] = (struct.unpack_from(_FORMAT[kind], data, at)[0], at, kind)
        out.append(row)
    return out


def _set(data, field, value):
    _, at, kind = field
    struct.pack_into(_FORMAT[kind], data, at, value)


def describe(data):
    """Total pictures and picture size of a video, from its header."""
    for at, sig, _, kind, _, _ in chunks(data):
        if sig == b"@SFV" and kind == 1:
            row = table(data, at)[0]
            return row["total_frames"][0], (row["width"][0], row["height"][0])
    raise MovieError("The video has no picture stream")


def is_short(data):
    return describe(data)[0] <= SHORT_FRAMES


def shorten(data):
    """The same video, cut after its first picture."""
    data = bytearray(data)
    found = list(chunks(data))
    seek = [table(data, at) for at, sig, _, kind, _, _ in found if sig == b"@SFV" and kind == 3]
    header = [at for at, sig, _, kind, _, _ in found if sig == b"@SFV" and kind == 1]
    if len(header) != 1 or len(seek) != 1 or not seek[0]:
        raise MovieError("Only videos with one picture stream and a seek table can be shortened")
    keep = KEEP
    if any(sig not in (b"CRID", b"@SFV") for _, sig, *_ in found):
        raise MovieError("Videos with sound or subtitles inside are not shortened")

    out, frames = bytearray(), 0
    for at, sig, length, kind, channel, _ in found:
        if sig == b"@SFV" and kind == 0:
            if frames >= keep:
                continue
            frames += 1
        out += data[at:at + length]
    # offsets inside `out` differ from `data`; read the tables again from the new copy
    new = list(chunks(out))
    _set(out, table(out, header_at(new, 1))[0]["total_frames"], frames)
    rows = table(out, header_at(new, 3))
    for row in rows[1:]:
        _set(out, row["ofs_byte"], rows[0]["ofs_byte"][0])
        _set(out, row["ofs_frmid"], 0)
    crid = table(out, 0)
    size_gap = crid[0]["filesize"][0] - crid[1]["filesize"][0] if len(crid) > 1 else 0
    _set(out, crid[0]["filesize"], len(out))
    if len(crid) > 1:
        _set(out, crid[1]["filesize"], len(out) - size_gap)
    return bytes(out)


def header_at(found, kind):
    return next(at for at, sig, _, k, _, _ in found if sig == b"@SFV" and k == kind)


def startup_videos(game):
    folder = Path(game.folder) / STARTUP
    return sorted(folder.glob("*.usm")) if folder.is_dir() else []


def read_head(path, size=1 << 16):
    """Enough of a video to read its headers."""
    with open(path, "rb") as f:
        head = bytearray(f.read(size))
    out, at = bytearray(), 0
    while at + 8 <= len(head):
        length = 8 + struct.unpack_from(">I", head, at + 4)[0]
        if head[at:at + 4] == b"@SFV" and head[at + 15] & 3 == 0:
            break
        out += head[at:at + length]
        at += length
    return bytes(out)


def skipping(game):
    """True when every start-up video is already shortened."""
    videos = startup_videos(game)
    try:
        return bool(videos) and all(describe(read_head(v))[0] <= SHORT_FRAMES for v in videos)
    except (MovieError, struct.error, OSError):
        return False


def shorten_file(path):
    """shorten() for a file on disk, reading only the parts that are kept."""
    picked = bytearray()
    frames = 0
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        at = 0
        while at < size:
            f.seek(at)
            head = f.read(16)
            if len(head) < 16:
                raise MovieError("The video ends in the middle of a chunk")
            length = 8 + struct.unpack_from(">I", head, 4)[0]
            if head[:4] == b"@SFV" and head[15] & 3 == 0:
                frames += 1
                if frames > KEEP:
                    at += length
                    continue
            f.seek(at)
            picked += f.read(length)
            at += length
    return shorten(picked)
