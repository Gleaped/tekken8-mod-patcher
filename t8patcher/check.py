"""Decide whether a mod will crash the current game build."""
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

from . import menu, package, packs, slots
from .iostore import PACKAGE, Container, ContainerError, OodleMissing, load_order

OK, NOTE, WARN, CRASH = range(4)
FUTURE_SAFE = load_order("x_1000_P.utoc")  # far above the numbers game updates use
LABELS = {OK: "No problem found", NOTE: "See notes", WARN: "May not work", CRASH: "Crash risk"}

# Character codes used in the game's asset names.
CHARACTERS = {"grf": "Paul", "pig": "Law", "pgn": "King", "cml": "Yoshimitsu", "snk": "Hwoarang",
              "rat": "Xiaoyu", "ant": "Jin", "cht": "Bryan", "grl": "Kazuya", "bsn": "Steve",
              "ccn": "Jack-8", "der": "Asuka", "swl": "Devil Jin", "klw": "Feng", "hms": "Lili",
              "kmd": "Dragunov", "ghp": "Leo", "lzd": "Lars", "mnt": "Alisa", "ctr": "Claudio",
              "hrs": "Shaheen", "kal": "Nina", "wlf": "Lee", "rbt": "Kuma", "ttr": "Panda",
              "crw": "Zafina", "jly": "Leroy", "aml": "Jun", "zbr": "Reina", "cat": "Azucena",
              "lon": "Victor", "bbn": "Raven", "dog": "Eddy", "cbr": "Lidia", "bee": "Heihachi",
              "okm": "Clive", "kgr": "Anna", "tgr": "Fahkumram", "knk": "Armor King",
              "wkz": "Miary Zo", "ker": "Kunimitsu", "usi": "Bob", "inu": "Roger",
              "cmn": "shared parts (any character)"}


@dataclass
class Finding:
    level: int
    text: str
    fixable: bool = False


@dataclass
class Report:
    path: Path
    findings: list = field(default_factory=list)
    characters: list = field(default_factory=list)
    codes: list = field(default_factory=list)  # the same, as the game's codes
    slots: list = field(default_factory=list)  # (character code, slot)
    places: list = field(default_factory=list)  # the same, for people
    packages: int = 0

    @property
    def level(self):
        return max((f.level for f in self.findings), default=OK)

    @property
    def fixable(self):
        return any(f.fixable for f in self.findings)

    def add(self, *args, **kw):
        self.findings.append(Finding(*args, **kw))


def shape(entry):
    return entry.exports, entry.bundles, len(entry.imports)


def characters(game, container, entries, names=None):
    """Names of the playable characters a mod changes, for people."""
    return sorted(character(c) for c in codes(game, container, entries, names))


def codes(game, container, entries, names=None):
    """Codes of the playable characters a mod changes."""
    return [c for c in packs.codes(game, container, entries, names) if c in CHARACTERS]


def character(code):
    return CHARACTERS.get(code, f"code '{code}'")


def place(game, code, slot):
    return f"{character(code)}, {slots.label(game, code, slot)}"


def saved_label(saved):
    return f"saved costume {saved}" if saved else "the game's choice of costume"


def screen(container, entries):
    """What a mod made by this app puts on the continue screen, for people."""
    try:
        choice = menu.ours(entries) and menu.read(container.path)
    except (ContainerError, OSError):
        choice = None
    return [f"continue screen ({character(choice.code)}, {saved_label(choice.saved)})"] if choice else []


def find_slots(game, container, entries):
    """[(code, slot)] a mod replaces. Empty if its assets cannot be read."""
    try:
        return slots.replaced(game, container, entries)
    except (ContainerError, OSError, struct.error, IndexError, ValueError):
        return []


def short(name):
    return name.rsplit("/", 1)[-1].removesuffix(".uasset")


def _some(items, limit=3):
    items = sorted(set(items))
    more = len(items) - limit
    return ", ".join(items[:limit]) + (f" and {more} more" if more > 0 else "")


def open_mods(paths):
    """Path -> (Container, entries) for every readable container."""
    out = {}
    for p in paths:
        if p.suffix.lower() == ".utoc":
            try:
                c = Container(p)
                out[p] = c, c.entries()
            except (ContainerError, OSError):
                pass  # check() on that mod reports it
    return out


def check(game, path, others=None):
    """Check one container against the game and the other mods it loads with.

    `others` is the result of open_mods() for those mods.
    """
    path, report = Path(path), Report(Path(path))
    if path.suffix.lower() != ".utoc":
        report.add(NOTE, "This is a .pak-only mod. Its contents are not checked.")
        return report
    try:
        c = Container(path)
        entries = c.entries()
        names = c.package_names()
    except (ContainerError, OSError) as e:
        report.add(CRASH, f"Cannot be read: {e}")
        return report
    if not entries:
        report.add(CRASH, "This is not a Tekken 8 mod: it holds no assets in the game's format.")
        return report
    report.packages = len(entries)
    report.codes = codes(game, c, entries, names)
    report.characters = sorted(map(character, report.codes)) or screen(c, entries)
    report.slots = find_slots(game, c, entries)
    report.places = [place(game, *s) for s in report.slots]
    label = lambda pid: short(names.get(pid, pid.hex()))

    _check_ties(game, c, entries, others or {}, label, report)
    _check_slots(game, c, entries, others or {}, report)
    _check_imports(game, entries, others or {}, label, report)
    _check_data(game, c, entries, label, report)
    if report.level < WARN and c.order < FUTURE_SAFE and game.paks in path.parents \
            and entries.keys() & game.packages.keys():
        report.add(NOTE, "Works today, but a game update could give its files the same load "
                         "order. Repair gives it a load number of its own.", fixable=True)
    return report


def _check_ties(game, c, entries, others, label, report):
    rivals = {pid: list(game.packages.get(pid, ())) for pid in entries}
    for p, (oc, oe) in others.items():
        if p != c.path:
            for pid in oe.keys() & entries.keys():
                rivals[pid].append((oc.order, p.name, oe[pid]))
    crash, unstable, hidden = {}, {}, {}
    for pid, found in rivals.items():
        for order, name, entry in found:
            if order == c.order:
                bad = shape(entry) != shape(entries[pid])
                (crash if bad else unstable).setdefault(name, []).append(label(pid))
            elif order > c.order:
                hidden.setdefault(name, []).append(label(pid))
    for name, assets in crash.items():
        report.add(CRASH, f"Same load order as {name}, which has a different version of "
                          f"{_some(assets)}. The game can mix the two and read past the end "
                          "of the file.", fixable=True)
    for name, assets in unstable.items():
        report.add(WARN, f"Same load order as {name} for {_some(assets)}, so either one "
                         "may be used.", fixable=True)
    game_files = {name for found in game.packages.values() for _, name, _ in found} \
        if hidden else ()
    paths = {p.name: p for p in others}
    for name, assets in hidden.items():
        if name in game_files:
            report.add(WARN, f"{name} loads later and replaces {_some(assets)}.", fixable=True)
        elif len(codes(game, *others[paths[name]])) > len(report.codes):
            report.add(WARN, f"{name} is for more characters, but loads later and replaces "
                             f"{_some(assets)}. Repair moves this mod above it.", fixable=True)
        else:
            report.add(NOTE, f"{name} loads later and replaces {_some(assets)}.")


def _check_slots(game, c, entries, others, report):
    """A costume that was moved here is shown instead of one made for the slot."""
    for where, text in zip(report.slots, report.places):
        ip = slots.item_id(*where)
        for p, (_, oe) in others.items():
            if p != c.path and ip in oe and ip not in entries:
                report.add(WARN, f"{p.name} also uses {text}, and is shown instead. Remove one, "
                                 "or change its slot.")


def _check_imports(game, entries, others, label, report):
    known = game.packages.keys() | entries.keys()
    for _, oe in others.values():
        known |= oe.keys()
    lost = [label(pid) for pid, e in entries.items() if any(i not in known for i in e.imports)]
    if lost:
        report.add(WARN, f"{_some(lost)} use assets that are not in this build or in the "
                         "other mods checked. The mod may need a companion mod, or parts can be "
                         "missing or untextured.")


def _check_data(game, c, entries, label, report):
    broken, natives, unread = [], [], 0
    for k in c.chunks(PACKAGE):
        pid = c.ids[k][:8]
        if pid not in entries:
            broken.append(f"{label(pid)} is not registered")
            continue
        try:
            d = c.read(k)
        except OodleMissing:
            unread += 1
            continue
        except (ContainerError, OSError) as e:
            broken.append(f"{label(pid)}: {e}")
            continue
        bad = package.problems(d, entries[pid])
        broken += [f"{label(pid)} {b}" for b in bad]
        if not bad and game.natives and set(package.Header(d).script_imports()) - game.natives:
            natives.append(label(pid))
    if broken:
        report.add(CRASH, f"The mod's own files do not match each other: {_some(broken)}.")
    if natives:
        report.add(WARN, f"{_some(natives)} use engine classes that this build does not have.")
    if unread:
        report.add(NOTE, f"{unread} compressed asset(s) were not opened (no Oodle library). "
                         "Load order was still checked.")
