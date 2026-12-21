"""Choose the character on the continue screen, the one with "Press any button".

The game has no setting for it. A blueprint asks for the newest character, Roger,
by number. The patch adds a branch to that blueprint: when it is about to ask for
Roger it asks for the chosen character instead. The rest of the blueprint stays
as it is. Roger's menu data (pose and props) is replaced with the character's own.
"""
import hashlib
import re
import struct
from typing import NamedTuple

from . import package
from .cityhash import package_id, path_hash
from .iostore import PACKAGE, Container
from .writer import write_container

# The game's own number for each character.
NUMBERS = {code: n for n, code in enumerate(
    "grf pig pgn cml snk rat ant cht grl bsn ccn der swl klw hms kmd ghp lzd mnt ctr hrs kal "
    "wlf rbt ttr crw jly aml zbr cat lon bbn got dog cbr bee okm kgr tgr knk wkz ker usi inu".split())}
STOCK = "inu"
SAVED = range(1, 11)  # the costumes a player can save for a character

ROOT = "/Game/Stage/UI_Stage/MainMenu/"
SWITCH = package_id(ROOT + "BP/BP_CharacterSwitch")

# The part of the blueprint that is patched, in the game's bytecode. Sizes and
# positions are counted as the game counts them in memory, where references are
# larger than on disk.
MEMORY, DISK = 2181, 3089  # size of the whole function
START, AFTER = 281, 308  # the statement "fighter = default fighter", and the next one
_LET = rb"\x0f(?P<%s>.{16})\x01(?P=%s)"
CODE = re.compile(
    _LET % (b"fighter", b"fighter") + rb"\x1d\xff{4}\x14.{17,40}?"
    + _LET % (b"saved", b"saved") + rb"\x1d\xff{4}\x0f.{33}\x1d.{4}\x4d"
    + rb"(?P<let>\x0f(?P=fighter)\x01(?P=fighter)(?P<default>\x01.{16}))\x14", re.S)
NOT_EQUAL = "/Script/Engine/KismetMathLibrary/NotEqual_IntInt"
LET_SIZE, LET_NUMBER_SIZE, CONDITION_SIZE, JUMP_SIZE = 27, 23, 24, 5


class MenuError(Exception):
    """The continue screen cannot be changed; nothing was written."""


class Choice(NamedTuple):
    code: str
    saved: int | None = None  # 1 to 10, or None to let the game choose


def data_name(code):
    return f"{ROOT}character/{code}/DA_MainMenu_{code}"


def characters(game):
    """Codes of the characters that have their own menu data."""
    return [c for c in NUMBERS if package_id(data_name(c)) in game.packages]


def ours(entries):
    """Whether a mod with these packages changes the continue screen and nothing else."""
    return SWITCH in entries and entries.keys() <= {SWITCH, package_id(data_name(STOCK))}


def _number(n):
    return b"\x1d" + struct.pack("<i", n)


def _jump(to):
    return b"\x06" + struct.pack("<I", to)


def _export_of(d, at):
    """Index of the export whose data holds byte `at`."""
    h = package.Header(d)
    here = h.size
    for p in range(h.bundles_at, h.graph_at, 8):
        i, command = struct.unpack_from("<2I", d, p)
        if command != 1:
            continue
        size, = struct.unpack_from("<Q", d, h.exports_at + package.EXPORT_SIZE * i + 8)
        if here <= at < here + size:
            return i
        here += size
    raise MenuError("The game's menu is not laid out as expected")


def patch_switch(d, choice):
    """The menu blueprint, asking for another character in Roger's place."""
    changed = MenuError("This build of the game has a different menu, so the app needs an update")
    size = struct.pack("<2i", MEMORY, DISK)
    if d.count(size) != 1:
        raise changed
    at = d.index(size)
    script = d[at + 8:at + 8 + DISK]
    found = list(CODE.finditer(script))
    calls = package.Header(d).imports()
    wanted = path_hash(NOT_EQUAL) & (1 << 62) - 1 | 1 << 62
    if len(found) != 1 or wanted not in calls or script[-1:] != b"\x53":
        raise changed
    m = found[0]
    let, fighter, saved = m["let"], m["fighter"], m["saved"]

    def assign(variable, value):
        return b"\x0f" + variable + b"\x01" + variable + _number(value)

    condition = b"\x68" + struct.pack("<i", -calls.index(wanted) - 1) + m["default"] \
        + _number(NUMBERS[STOCK]) + b"\x16"
    swap = MEMORY + JUMP_SIZE + CONDITION_SIZE + LET_SIZE + JUMP_SIZE
    extra = [assign(fighter, NUMBERS[choice.code])]
    if choice.saved is not None:
        extra.append(assign(saved, choice.saved - 1))
    # if (default != Roger) { fighter = default } else { fighter = chosen; saved = chosen }
    added = b"\x07" + struct.pack("<I", swap) + condition + let + _jump(AFTER) \
        + b"".join(extra) + _jump(AFTER) + b"\x53"
    memory = swap + LET_NUMBER_SIZE * len(extra) + JUMP_SIZE + 1
    start, end = m.span("let")
    new = script[:start] + _jump(MEMORY) + b"\x0b" * (AFTER - START - JUMP_SIZE) + script[end:] + added

    out = bytearray(d[:at] + struct.pack("<2i", memory, len(new)) + new + d[at + 8 + DISK:])
    grown, h = len(out) - len(d), package.Header(d)
    first = h.exports_at + package.EXPORT_SIZE * _export_of(d, at)
    offset, length = struct.unpack_from("<2Q", d, first)
    struct.pack_into("<Q", out, first + 8, length + grown)
    for e in range(h.exports_at, h.bundles_at, package.EXPORT_SIZE):
        other, = struct.unpack_from("<Q", d, e)
        if other > offset:
            struct.pack_into("<Q", out, e, other + grown)
    return bytes(out)


def read_switch(d):
    """The Choice in a patched blueprint, or None if it was not made this way."""
    m = re.search(re.escape(_number(NUMBERS[STOCK]) + b"\x16") + rb"\x0f.{50}" + re.escape(_jump(AFTER))
                  + rb"\x0f.{33}\x1d(.{4})(?:\x0f.{33}\x1d(.{4}))?" + re.escape(_jump(AFTER)), d, re.S)
    if not m:
        return None
    fighter, = struct.unpack("<i", m[1])
    code = next((c for c, n in NUMBERS.items() if n == fighter), None)
    return code and Choice(code, struct.unpack("<i", m[2])[0] + 1 if m[2] else None)


def _menu_data(game, code):
    """(Entry, data) of the character's menu data, under Roger's name."""
    def get(c):
        pid = package_id(data_name(c))
        entry, chunks = game.package(pid)
        return entry, chunks[pid + bytes([0, 0, 0, PACKAGE])]

    entry, data = get(code)
    old, new = data_name(code), data_name(STOCK)
    data = bytearray(package.replace_names(data, {old: new, old.rsplit("/", 1)[-1]: new.rsplit("/", 1)[-1]}))
    ours_at, stock = package.Header(bytes(data)).exports_at, get(STOCK)[1]
    stock_at = package.Header(stock).exports_at
    data[ours_at + 56:ours_at + 64] = stock[stock_at + 56:stock_at + 64]
    if package.package_name(bytes(data))[1] != new:
        raise MenuError("The character's menu data is not laid out as expected")
    return entry, bytes(data)


def empty_pak():
    """The .pak that must accompany a container. It holds no files."""
    def part(offset, data):
        return struct.pack("<I2Q", 1, offset, len(data)) + hashlib.sha1(data).digest()

    hashes, folders = bytes(8), bytes(4)
    index = b"\2\0\0\0/\0" + struct.pack("<IQ", 0, 0xC4D06817) \
        + part(106, hashes) + part(114, folders) + bytes(8)
    return index + hashes + folders + bytes(17) + struct.pack("<2I2Q", 0x5A6F12E1, 11, 0, len(index)) \
        + hashlib.sha1(index).digest() + bytes(160)


def build(game, choice, utoc):
    """Write a mod that puts the chosen character on the continue screen."""
    if choice.code not in characters(game):
        raise MenuError("This character cannot be shown on the continue screen")
    if choice.saved is not None and choice.saved not in SAVED:
        raise MenuError(f"Choose a saved costume from {SAVED[0]} to {SAVED[-1]}")
    found = game.package(SWITCH)
    if not found:
        raise MenuError("The game's menu was not found")
    files = {SWITCH: (found[0], patch_switch(found[1][SWITCH + bytes([0, 0, 0, PACKAGE])], choice),
                      ROOT + "BP/BP_CharacterSwitch")}
    if choice.code != STOCK:
        files[package_id(data_name(STOCK))] = (*_menu_data(game, choice.code), data_name(STOCK))
    write_container(utoc, {p + bytes([0, 0, 0, PACKAGE]): d for p, (_, d, _) in files.items()},
                    {p: e for p, (e, _, _) in files.items()},
                    {p: "Polaris/Content/" + n.split("/", 2)[-1] + ".uasset" for p, (_, _, n) in files.items()})
    utoc.with_suffix(".pak").write_bytes(empty_pak())
    return utoc


def read(path):
    """The Choice in an installed mod, or None."""
    c = Container(path)
    for k in c.find(SWITCH):
        if c.ids[k][11] == PACKAGE:
            return read_switch(c.read(k))
    return None
