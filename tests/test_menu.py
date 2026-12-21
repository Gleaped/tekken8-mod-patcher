import struct
import unittest
from unittest import mock

from t8patcher import manage, menu, package
from t8patcher.check import OK, check
from t8patcher.cityhash import name_hash, path_hash
from t8patcher.game import Game
from t8patcher.iostore import Container
from t8patcher.manage import Manager, ManageError
from t8patcher.menu import Choice
from tests.test_slots import MAIN, GameTest, container

NAME = menu.ROOT + "BP/BP_CharacterSwitch"


def prop(n):
    return struct.pack("<4I", 1, n, 0, 1)


def let(n, value):
    return b"\x0f" + prop(n) + b"\x01" + prop(n) + value


def script():
    """The statements the patch looks for, padded to the size of the real function."""
    s = let(1, menu._number(-1)) + b"\x14" + bytes(17) + b"\x28" + let(2, menu._number(-1)) \
        + let(3, menu._number(55)) + b"\x4d" + let(1, b"\x01" + prop(4)) + b"\x14"
    return s + b"\x0b" * (menu.DISK - len(s) - 1) + b"\x53"


def blueprint():
    """A package with the patched function in its first export and another export after it."""
    raw = NAME.encode()
    names = struct.pack("<2IQ", 1, len(raw), 0) + struct.pack("<Q", name_hash(NAME)) \
        + struct.pack(">H", len(raw)) + raw
    first = b"head" + struct.pack("<2i", menu.MEMORY, menu.DISK) + script() + b"tail"
    at = 44 + len(names)
    exports, bundles, graph = at + 8, at + 8 + 144, at + 8 + 144 + 32
    table = bytearray(144)
    struct.pack_into("<2Q", table, 0, 1000, len(first))
    struct.pack_into("<2Q", table, 72, 1000 + len(first), 5)
    calls = struct.pack("<Q", path_hash(menu.NOT_EQUAL) & (1 << 62) - 1 | 1 << 62)
    order = struct.pack("<8I", 0, 0, 1, 0, 0, 1, 1, 1)
    tail = bytes(20)
    return struct.pack("<6I5i", 0, graph + len(tail), 0, 0, 0, 0, at, at, exports, bundles, graph) \
        + names + calls + bytes(table) + order + tail + first + b"other"


class MenuTest(GameTest):
    def setUp(self):
        super().setUp()
        paks = self.root / "game/Polaris/Content/Paks"
        container(paks, "pakchunk2-Windows", {
            menu.data_name(c): (7, [f"DA_MainMenu_{c}"], []) for c in ("inu", "kgr", "kal")})
        original = blueprint()
        with mock.patch("tests.test_slots.cooked", return_value=original):
            container(paks, "pakchunk3-Windows", {NAME: (1, [], [])})
        self.original, self.game = original, Game(self.root / "game")
        self.manager = Manager(self.game, self.root / "state")

    def test_patch_adds_a_branch_and_leaves_the_rest(self):
        for choice, extra in ((Choice("kgr"), 113 - 23), (Choice("kgr", 3), 113)):
            new = menu.patch_switch(self.original, choice)
            grown = len(new) - len(self.original)
            at = new.index(struct.pack("<2i", menu.MEMORY + extra, menu.DISK + grown))
            old = self.original[at + 8:at + 8 + menu.DISK]
            code = new[at + 8:at + 8 + menu.DISK + grown]
            start = old.index(let(1, b"\x01" + prop(4)))
            self.assertEqual(code[:start], old[:start])
            self.assertEqual(code[start:start + 27], menu._jump(menu.MEMORY) + b"\x0b" * 22)
            self.assertEqual(code[start + 27:menu.DISK - 24], old[start + 51:])
            self.assertTrue(new.endswith(b"\x53tailother"))
            sizes = [struct.unpack_from("<2Q", new, package.Header(new).exports_at + 72 * i) for i in (0, 1)]
            before = [struct.unpack_from("<2Q", self.original, package.Header(new).exports_at + 72 * i)
                      for i in (0, 1)]
            self.assertEqual(sizes, [(1000, before[0][1] + grown), (before[1][0] + grown, 5)])
            self.assertEqual(menu.read_switch(new), choice)
        self.assertIsNone(menu.read_switch(self.original))

    def test_refuses_a_menu_it_does_not_know(self):
        for bad in (self.original.replace(menu._number(55), b"\x1e" + bytes(4)),
                    self.original.replace(struct.pack("<2i", menu.MEMORY, menu.DISK), bytes(8))):
            with self.assertRaises(menu.MenuError):
                menu.patch_switch(bad, Choice("kgr"))

    def test_choose_change_and_restore(self):
        first = self.manager.set_screen(Choice("kgr", 3))
        c = Container(first)
        data = c.read(c.ids.index(menu.package_id(menu.data_name("inu")) + MAIN))
        self.assertEqual(package.package_name(data)[1], menu.data_name("inu"))
        self.assertEqual(package.Header(data).public_exports(), package.Header(self.stock()).public_exports())
        report = check(self.game, first)
        self.assertEqual(report.level, OK, report.findings)
        self.assertEqual(report.characters, ["continue screen (Anna, saved costume 3)"])
        second = self.manager.set_screen(Choice("kal"))
        self.assertEqual((self.installed(), menu.read(second)), ({second.name}, Choice("kal")))
        self.manager.undo()
        self.assertEqual((self.installed(), menu.read(first)), ({first.name}, Choice("kgr", 3)))
        self.assertIsNone(self.manager.set_screen(Choice("inu")))
        self.assertEqual(self.installed(), set())
        self.manager.undo()
        self.assertEqual(self.installed(), {first.name})

    def stock(self):
        pid = menu.package_id(menu.data_name("inu"))
        return self.game.package(pid)[1][pid + MAIN]

    def test_own_character_with_a_saved_costume(self):
        new = self.manager.set_screen(Choice("inu", 10))
        self.assertEqual((menu.read(new), len(Container(new).entries())), (Choice("inu", 10), 1))

    def test_loads_after_other_mods_and_keeps_them(self):
        with mock.patch("tests.test_slots.cooked", return_value=self.original):
            other = container(self.game.mods, "Other_5000_P", {NAME: (1, [], []), "/Game/Other/A": (1, [], [])})
        new = self.manager.set_screen(Choice("kgr"))
        self.assertEqual(self.installed(), {other.name, new.name})
        self.assertGreater(Container(new).order, Container(other).order)

    def test_refusals_change_nothing(self):
        for bad in (Choice("inu"), Choice("aml"), Choice("kgr", 11)):
            with self.assertRaises(ManageError):
                self.manager.set_screen(bad)
        with mock.patch.object(manage.game_mod, "is_running", return_value=True), \
                self.assertRaises(ManageError):
            self.manager.set_screen(Choice("kgr"))
        self.assertEqual(self.installed(), set())

    def test_empty_pak(self):
        pak = menu.empty_pak()
        self.assertEqual((len(pak), pak[-204:-200]), (339, struct.pack("<I", 0x5A6F12E1)))


if __name__ == "__main__":
    unittest.main()
