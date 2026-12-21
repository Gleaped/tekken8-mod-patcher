import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from PIL import Image

from t8patcher import manage, package, slots
from t8patcher.check import OK, WARN, check, open_mods
from t8patcher.cityhash import name_hash, package_id, path_hash
from t8patcher.game import Game
from t8patcher.iostore import Container, Entry
from t8patcher.manage import Manager, ManageError
from t8patcher.pictures import Pictures, nearby
from t8patcher.writer import _hash, write_container

ROOT = "/Game/Character/Item/"
MAIN, BULK = b"\0\0\0\1", b"\0\0\0\2"


def cooked(name, kind, names=(), uses=()):
    """A package with one public export. uses: [(package name, object name)]."""
    names = [name, *names]
    raw = [n.encode("latin1") for n in names]
    table = struct.pack("<2IQ", len(raw), sum(map(len, raw)), 0) \
        + b"".join(struct.pack("<Q", name_hash(n)) for n in names) \
        + b"".join(struct.pack(">H", len(r)) for r in raw) + b"".join(raw)
    hashes_at = 44 + len(table)
    imports_at = hashes_at + 8 * len(uses)
    exports_at = imports_at + 8 * len(uses)
    bundles_at = exports_at + 72
    export = bytearray(72)
    struct.pack_into("<Q", export, 32, kind)
    struct.pack_into("<Q", export, 56, path_hash(name.rsplit("/", 1)[-1]))
    graph = bytes(16) + struct.pack("<i", 0) * (1 + len(uses))
    return struct.pack("<6I5i", 0, bundles_at + len(graph), 0, 0, 0, 0,
                       hashes_at, imports_at, exports_at, bundles_at, bundles_at) + table \
        + b"".join(struct.pack("<Q", path_hash(o)) for _, o in uses) \
        + b"".join(struct.pack("<Q", 2 << 62 | i << 32 | i) for i in range(len(uses))) \
        + bytes(export) + graph + b"data"


def container(folder, stem, packages, bulk=None):
    """packages: {name: cooked() arguments after the name}."""
    chunks, entries, names = {}, {}, {}
    for name, (kind, extra, uses) in packages.items():
        pid = package_id(name)
        chunks[pid + MAIN] = cooked(name, kind, extra, uses)
        h = package.Header(chunks[pid + MAIN])
        entries[pid] = Entry((h.bundles_at - h.exports_at) // package.EXPORT_SIZE, 1, tuple(package_id(u) for u, _ in uses))
        names[pid] = "Polaris/Content/" + name.split("/", 2)[-1] + ".uasset"
        if name in (bulk or {}):
            chunks[pid + BULK] = bulk[name]
    folder.mkdir(parents=True, exist_ok=True)
    write_container(folder / f"{stem}.utoc", chunks, entries, names)
    (folder / f"{stem}.pak").write_bytes(b"pak")
    return folder / f"{stem}.utoc"


def mesh(code, slot):
    return f"{ROOT}Items_{code}/bdf/SK_CH_{code}_bdf_{slot}"


def costume(code, slot):
    part = {k: f"{ROOT}Item_Prefab/{code}/bdf/{k}_{code}_bdf_{slot}" for k in ("CI", "BCI", "BI")}
    return {
        slots.item_name(code, slot): (4, [], [(p, p.rsplit("/", 1)[-1]) for p in part.values()]),
        part["CI"]: (1, [], []), part["BCI"]: (2, [], []), part["BI"]: (3, [mesh(code, slot)], []),
        mesh(code, slot): (5, [], []),
    }


class GameTest(unittest.TestCase):
    """A small game folder to install mods in."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        packages = {}
        for slot in ("1p", "1p_v1", "1p_v2", "1p_p", "intelligence"):
            packages |= costume("kal", slot)
        container(self.root / "game/Polaris/Content/Paks", "pakchunk1-Windows", packages)
        self.game = Game(self.root / "game")
        self.manager = Manager(self.game, self.root / "state")
        p = mock.patch.object(manage.game_mod, "is_running", return_value=False)
        p.start()
        self.addCleanup(p.stop)
        self.bulk = bytes(range(256)) * 600
        self.mod = self.make("1p")

    def make(self, *where, stem="Dress_P"):
        return container(self.root / "src", stem, {mesh("kal", s): (5, [], []) for s in where},
                         {mesh("kal", s): self.bulk for s in where})

    def found(self, utoc):
        c = Container(utoc)
        return slots.replaced(self.game, c, c.entries())

    def installed(self):
        return {p.name for p in self.game.installed()}


class SlotTest(GameTest):
    def test_slots_and_labels(self):
        self.assertEqual(slots.slots(self.game, "kal"), ["1p", "1p_v1", "1p_v2", "1p_p"])
        self.assertEqual(slots.label(self.game, "kal", "1p_p"), "Costume 4")
        self.assertEqual(check(self.game, self.mod).places, ["Nina, Costume 1"])

    def test_move_changes_only_the_target_slot(self):
        new, dropped = slots.move(self.game, self.mod, "kal", "1p", "1p_p", self.root / "out")
        self.assertEqual((self.found(new), dropped), ([("kal", "1p_p")], []))
        c = Container(new)
        entries = c.entries()
        shared = entries.keys() & self.game.packages.keys()
        self.assertEqual(shared, {slots.item_id("kal", "1p_p")})
        self.assertEqual([c.read(k) for k, i in enumerate(c.ids) if i[11] == 2], [self.bulk])
        for pid, entry in entries.items():
            self.assertEqual(package.problems(c.read(c.find(pid)[0]), entry), [])
        self.assertEqual(check(self.game, new).level, OK)

    def test_move_from_an_extra_costume_and_back_again(self):
        mod = self.make("intelligence", stem="Extra_P")
        self.assertEqual(self.found(mod), [("kal", "intelligence")])
        one, _ = slots.move(self.game, mod, "kal", "intelligence", "1p", self.root / "a")
        two, _ = slots.move(self.game, one, "kal", "1p", "1p_v2", self.root / "b")
        self.assertEqual(self.found(two), [("kal", "1p_v2")])

    def test_game_can_look_up_every_chunk(self):
        ids = {struct.pack("<QI", i, 1 << 24): b"x" for i in range(400)}
        utoc = self.root / "many.utoc"
        write_container(utoc, ids, {}, {})
        c, d = Container(utoc), utoc.read_bytes()
        n, count = len(c.ids), struct.unpack_from("<I", d, 84)[0]
        seeds = struct.unpack_from(f"<{count}i", d, 144 + 22 * n)
        for k, i in enumerate(c.ids):
            seed = seeds[_hash(i) % count]
            self.assertEqual(-seed - 1 if seed < 0 else _hash(i, seed) % n, k)

    def test_compressed_chunks_are_copied_as_they_are(self):
        c = Container(self.mod)
        k = next(k for k, i in enumerate(c.ids) if i[11] == 2)
        parts = [("zlib", len(p), zlib.compress(p)) for p in (self.bulk[:65536], self.bulk[65536:131072],
                                                             self.bulk[131072:])]
        with mock.patch.object(Container, "stored", return_value=parts):
            write_container(self.root / "z.utoc", {c.ids[k]: c.load(k)}, {}, {})
        z = Container(self.root / "z.utoc")
        self.assertEqual(z.read(z.ids.index(c.ids[k])), self.bulk)
        self.assertLess((self.root / "z.ucas").stat().st_size, len(self.bulk) // 10)

    def test_install_to_a_slot_and_undo(self):
        done, = self.manager.install([self.mod], {self.mod: "1p_v1"})
        self.assertEqual(self.found(done), [("kal", "1p_v1")])
        self.assertTrue(self.mod.exists())
        self.manager.undo()
        self.assertEqual(self.installed(), set())

    def test_change_slot_and_undo(self):
        old, = self.manager.install([self.mod])
        before = old.read_bytes()
        new = self.manager.change_slot(old, "1p_v2")
        self.assertEqual((self.found(new), self.installed()), ([("kal", "1p_v2")], {new.name}))
        self.manager.undo()
        self.assertEqual((self.installed(), old.read_bytes()), ({old.name}, before))

    def test_refusals_change_nothing(self):
        two = self.make("1p", "1p_v1", stem="Two_P")
        with self.assertRaises(ManageError):
            self.manager.install([two], {two: "1p_p"})
        old, = self.manager.install([self.mod])
        with self.assertRaises(ManageError):
            self.manager.change_slot(old, "1p")
        self.assertEqual(self.installed(), {old.name})

    def test_warns_when_a_moved_costume_hides_this_one(self):
        other = self.make("1p_v1", stem="Other_P")
        self.manager.install([other], {other: "1p"})
        mine, = self.manager.install([self.mod])
        report = check(self.game, mine, open_mods(self.game.installed()))
        self.assertEqual(report.level, WARN)
        self.assertIn("is shown instead", report.findings[-1].text)

    def test_mods_that_change_parts_of_a_costume_move_with_it(self):
        old, = self.manager.install([self.mod])
        colours = container(self.root / "src", "Colours_P", {mesh("kal", "1p"): (5, [], [])},
                            {mesh("kal", "1p"): b"colours" * 100})
        fix, = self.manager.install([colours])
        self.assertEqual(self.manager.companions(old), [fix])
        new = self.manager.change_slot(old, "1p_v2")
        self.assertEqual((self.found(new), self.installed()), ([("kal", "1p_v2")], {new.name}))
        c = Container(new)
        bulk = [c.read(k) for k, i in enumerate(c.ids) if i[11] == 2]
        self.assertEqual(bulk, [b"colours" * 100])  # the later mod's part wins
        self.manager.undo()
        self.assertEqual(self.installed(), {old.name, fix.name})

    def test_a_mod_for_another_slot_does_not_move(self):
        old, = self.manager.install([self.mod])
        other, = self.manager.install([self.make("1p_v1", stem="Other_P")])
        self.assertEqual(self.manager.companions(old), [])
        self.assertEqual(self.manager.occupants(old, "1p_v1"), [other])
        new = self.manager.change_slot(old, "1p_v1")
        self.assertEqual(self.installed(), {new.name, other.name})


class PictureTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def touch(self, name):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(name.encode())
        return p

    def test_picks_the_picture_that_fits(self):
        red, blue = self.touch("Red Dress_P.utoc"), self.touch("Blue Dress_P.utoc")
        pictures = self.touch("preview red dress.png"), self.touch("preview blue dress.jpg")
        self.assertEqual(nearby(red, self.root, self.root), pictures[0])
        self.assertEqual(nearby(blue, self.root / "x.zip", self.root), pictures[1])

    def test_loose_file_only_takes_a_picture_of_the_same_name(self):
        mod = self.touch("Dress_P.utoc")
        self.touch("holiday.png")
        self.assertIsNone(nearby(mod, mod, self.root))
        self.assertEqual(nearby(mod, mod, self.root) or self.touch("Dress_P.png"), self.root / "Dress_P.png")
        self.assertEqual(nearby(mod, mod, self.root), self.root / "Dress_P.png")

    def test_picture_follows_a_renamed_mod(self):
        mod, kept = self.touch("Dress_P.utoc"), Pictures(self.root / "kept")
        Image.new("RGB", (2000, 1000), "red").save(self.root / "a.png")
        kept.set(mod, self.root / "a.png")
        self.assertEqual(kept.get(mod.rename(self.root / "Dress_1000_P.utoc")).width, 504)


if __name__ == "__main__":
    unittest.main()
