import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from t8patcher import manage
from t8patcher.check import CRASH, NOTE, OK, WARN, check, open_mods
from t8patcher.game import Game
from t8patcher.iostore import MAGIC, Container, ContainerError, load_order
from t8patcher.manage import Manager, ManageError, pick_number, unpack

A, B = b"assetAAA", b"assetBBB"
DEPS = [bytes([i]) * 8 for i in range(1, 9)]


def asset(imports):
    """A minimal package: one export, one bundle, no arcs."""
    exports_at = 44
    bundles_at = exports_at + 72
    graph = struct.pack("<QII", 0, 0, 0) + struct.pack("<i", 0) * (1 + imports)
    return struct.pack("<6I5i", 0, bundles_at + len(graph), 0, 0, 0, 0,
                       exports_at, exports_at, exports_at, bundles_at, bundles_at) \
        + bytes(72) + graph


def text(s):
    return struct.pack("<i", len(s) + 1) + s.encode() + b"\0"


def write(folder, stem, packages, registered=None):
    """Write a container. packages: {id: (asset name, import ids)}."""
    ids = list(packages)
    n = len(ids)
    deps = b"".join(b"".join((registered or {}).get(p, packages[p][1])) for p in ids)
    table, at = b"", 24 * n
    for j, p in enumerate(ids):
        count = len((registered or {}).get(p, packages[p][1]))
        table += struct.pack("<6I", 1, 1, count, at - 24 * j - 8, 0, 0)
        at += 8 * count
    header = bytes(16) + struct.pack("<I", n) + b"".join(ids) \
        + struct.pack("<I", len(table + deps)) + table + deps
    chunks = [(p + b"\0\0\0\1", asset(len(packages[p][1]))) for p in ids] \
        + [(b"contain!" + b"\0\0\0\6", header)]
    ucas, blocks, spans = b"", b"", b""
    for i, (_, d) in enumerate(chunks):
        spans += (i * 65536).to_bytes(5, "big") + len(d).to_bytes(5, "big")
        blocks += len(ucas).to_bytes(5, "little") + len(d).to_bytes(3, "little") * 2 + b"\0"
        ucas += d + bytes(-len(d) % 16)
    x = 0xFFFFFFFF
    listing = text("../../../") + struct.pack("<I4I", 1, x, x, x, 0) + struct.pack("<I", n) \
        + b"".join(struct.pack("<3I", i, i + 1 if i + 1 < n else x, i) for i in range(n)) \
        + struct.pack("<I", n) + b"".join(text(packages[p][0]) for p in ids)
    head = bytearray(144)
    head[:16], head[16], head[80] = MAGIC, 5, 8
    struct.pack_into("<9I", head, 20, 144, len(chunks), len(chunks), 12, 0, 32, 65536,
                     len(listing), 1)
    folder.mkdir(parents=True, exist_ok=True)
    utoc = folder / f"{stem}.utoc"
    utoc.write_bytes(bytes(head) + b"".join(i for i, _ in chunks) + spans + blocks + listing)
    utoc.with_suffix(".ucas").write_bytes(ucas)
    utoc.with_suffix(".pak").write_bytes(b"pak")
    return utoc


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.paks = self.root / "game/Polaris/Content/Paks"
        write(self.paks, "pakchunk1-Windows_0_P", {
            A: ("SK_CH_kal_body.uasset", DEPS[:3]), B: ("T_other.uasset", []),
            **{d: (f"dep{i}.uasset", []) for i, d in enumerate(DEPS)}})
        self.game = Game(self.root / "game")
        self.mods = self.game.mods
        self.manager = Manager(self.game, self.root / "state")
        p = mock.patch.object(manage.game_mod, "is_running", return_value=False)
        self.running = p.start()
        self.addCleanup(p.stop)

    def mod(self, stem="Old_P", imports=2, folder=None, **kw):
        return write(folder or self.mods, stem, {A: ("SK_CH_kal_body.uasset", DEPS[:imports])}, **kw)

    def check(self, path):
        return check(self.game, path, open_mods(self.game.installed()))


class CheckTest(Case):
    def test_load_order_rule(self):
        self.assertEqual(load_order("x_P.utoc"), load_order("pakchunk1-Windows_0_P.utoc"))
        self.assertLess(load_order("x.utoc"), load_order("x_P.utoc"))
        self.assertLess(load_order("x_P.utoc"), load_order("x_1_P.utoc"))
        self.assertLess(load_order("x_999_P.utoc"), load_order("x_1000_P.utoc"))

    def test_tie_with_different_version_is_a_crash(self):
        r = self.check(self.mod())
        self.assertEqual((r.level, r.fixable, r.characters), (CRASH, True, ["Nina"]))

    def test_tie_with_same_shape_is_only_a_warning(self):
        self.assertEqual(self.check(self.mod(imports=3)).level, WARN)

    def test_numbered_mod_is_fine(self):
        self.assertEqual(self.check(self.mod("Old_9001_P")).level, OK)

    def test_mod_without_suffix_never_shows(self):
        r = self.check(self.mod("Old"))
        self.assertEqual((r.level, r.fixable), (WARN, True))

    def test_two_mods_can_tie_with_each_other(self):
        self.mod("One_50_P", 2)
        self.assertEqual(self.check(self.mod("Two_50_P", 4)).level, CRASH)

    def test_missing_dependency(self):
        p = write(self.mods, "M_5_P", {A: ("a.uasset", [b"notthere"])})
        self.assertEqual(self.check(p).level, WARN)

    def test_mod_that_contradicts_itself(self):
        r = self.check(self.mod("Bad_5_P", 2, registered={A: DEPS[:4]}))
        self.assertEqual((r.level, r.fixable), (CRASH, False))

    def test_mod_for_another_game(self):
        src = write(self.root / "src", "Other_P", {})
        self.assertEqual(self.check(src).level, CRASH)
        with self.assertRaises(ManageError):
            self.manager.install([src])

    def test_damaged_and_pak_only(self):
        p = self.mod("Cut_5_P")
        p.write_bytes(p.read_bytes()[:150])
        self.assertEqual(self.check(p).level, CRASH)
        with self.assertRaises(ContainerError):
            Container(p)
        pak = self.mods / "only.pak"
        pak.write_bytes(b"x")
        self.assertEqual(self.check(pak).level, NOTE)


class ManageTest(Case):
    def test_fix_renames_and_keeps_contents(self):
        p = self.mod()
        before = [q.read_bytes() for q in manage.parts(p)]
        new = self.manager.fix(p)
        self.assertEqual(new.name, "Old_1000_P.utoc")
        self.assertEqual([q.read_bytes() for q in manage.parts(new)], before)
        self.assertEqual(self.check(new).level, OK)
        self.assertFalse(p.exists())
        self.manager.undo()
        self.assertTrue(p.exists() and not new.exists())

    def test_fix_stays_below_a_mod_that_already_wins(self):
        p = self.mod()
        patch = self.mod("Patch_1000_P")
        moved = self.manager.repair([p])
        self.assertEqual({a.name: b.name for a, b in moved.items()},
                         {"Old_P.utoc": "Old_1001_P.utoc", "Patch_1000_P.utoc": "Patch_1002_P.utoc"})
        self.manager.undo()
        self.assertTrue(p.exists() and patch.exists())
        self.assertEqual(pick_number(103, load_order("x_8002_P"), set()), 1000)

    def test_install_goes_above_older_mods(self):
        self.mod("Old_1500_P")
        src = self.mod("New_P", folder=self.root / "src")
        new, = self.manager.install([src])
        self.assertGreater(load_order(new.name), load_order("x_1500_P"))
        self.assertEqual(self.check(new).level, OK)
        self.assertTrue(src.exists())
        self.manager.undo()
        self.assertFalse(new.exists())
        self.assertEqual(len(list((self.root / "state/removed").rglob("*.utoc"))), 1)

    def test_remove_and_undo(self):
        p = self.mod()
        self.manager.remove(p)
        self.assertEqual(self.game.installed(), [])
        self.manager.undo()
        self.assertEqual(self.game.installed(), [p])

    def test_refuses_while_game_runs(self):
        p = self.mod()
        self.running.return_value = True
        for action in (self.manager.fix, self.manager.remove, lambda q: self.manager.install([q])):
            with self.assertRaises(ManageError):
                action(p)
        self.assertTrue(p.exists())

    def test_unpack(self):
        src = self.mod("Z_P", folder=self.root / "src")
        z = self.root / "mod.zip"
        with zipfile.ZipFile(z, "w") as f:
            for q in manage.parts(src):
                f.write(q, f"inner/{q.name}")
            f.writestr("readme.txt", "hi")
        self.assertEqual([p.name for p in unpack(z, self.root / "out")], ["Z_P.utoc"])
        empty = self.root / "empty"
        empty.mkdir()
        with self.assertRaises(ManageError):
            unpack(empty, self.root / "out2")


if __name__ == "__main__":
    unittest.main()
