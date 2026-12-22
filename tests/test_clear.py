import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from t8patcher import manage, startscreen
from t8patcher.game import Game
from t8patcher.manage import Manager, ManageError

VDF = '''"UserLocalConfigStore"
{
\t"Software"
\t{
\t\t"Valve"
\t\t{
\t\t\t"Steam"
\t\t\t{
\t\t\t\t"apps"
\t\t\t\t{
\t\t\t\t\t"1778820"
\t\t\t\t\t{
\t\t\t\t\t\t"LastPlayed"\t\t"1"
\t\t\t\t\t\t"LaunchOptions"\t\t"\\"C:\\\\Mod Tools\\\\WallpaperStudio\\\\WallpaperStudio.exe\\" --run-python \\"C:\\\\x\\\\splash.py\\" --launch %command%"
\t\t\t\t\t}
\t\t\t\t\t"10"
\t\t\t\t\t{
\t\t\t\t\t\t"LaunchOptions"\t\t"-novid splash.py"
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t}
\t}
}
'''


class ClearTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.root = Path(self.tmp.name)
        paks = root / "game/Polaris/Content/Paks"
        for name in ("~mods/a_9000_P.utoc", "~mods/a_9000_P.ucas", "~mods/a_9000_P.pak",
                     "~mods/sub/readme.txt", "LogicMods/b_P.pak"):
            (paks / name).parent.mkdir(parents=True, exist_ok=True)
            (paks / name).write_bytes(name.encode())
        (paks / "pakchunk0-Windows.utoc").write_bytes(b"game")
        self.splash = root / "game" / startscreen.SPLASH
        self.splash.parent.mkdir(parents=True)
        self.splash.write_bytes(b"BM shown")
        addon = self.addon = root / "studio/addons/tekken8"
        (addon / "backups").mkdir(parents=True)
        (addon / "backups/Splash.original.bmp").write_bytes(b"BM original")
        (addon / "addon.json").write_text(json.dumps({"id": "tekken8", "enabled": True}), "utf-8")
        (addon / "targets.json").write_text('{"targets": [{"texture": {"names": ["Splash.bmp"]}}]}', "utf-8")
        (addon / "images.txt").write_text("C:\\pictures\\one.jpg\n", "utf-8")
        (addon / "next_splash.bmp").write_bytes(b"BM next")
        self.vdf = root / "steam/userdata/1/config/localconfig.vdf"
        self.vdf.parent.mkdir(parents=True)
        self.vdf.write_bytes(VDF.encode("utf-8"))
        self.game = Game(root / "game")
        self.manager = Manager(self.game, root / "state")
        p = mock.patch.object(manage.game_mod, "is_running", return_value=False)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def look(self, running=False):
        return startscreen.look(self.root / "game", [self.root / "studio"], [self.root / "steam"], running)

    def test_finds_what_changes_the_start_screen(self):
        found = self.look()
        self.assertEqual(found.original, self.addon / "backups/Splash.original.bmp")
        self.assertEqual(found.addons, [self.addon / "addon.json"])
        self.assertEqual(found.launch, [self.vdf])
        self.assertTrue(found.changed)

    def test_launch_options_of_the_game_only(self):
        text = startscreen.without_launch(VDF)
        self.assertIn('"LaunchOptions"\t\t""', text)
        self.assertIn("-novid splash.py", text)  # another game's options are left alone
        self.assertEqual(text.count("\n"), VDF.count("\n"))

    def test_clear_and_undo(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        done = self.manager.clear(self.look())
        self.assertEqual(done["mods"], 2)
        self.assertTrue(done["picture"])
        self.assertEqual(done["launch"], 1)
        self.assertEqual(self.game.installed(), [])
        self.assertEqual(self.splash.read_bytes(), b"BM original")
        self.assertFalse(json.loads((self.addon / "addon.json").read_text("utf-8"))["enabled"])
        self.assertEqual((self.addon / "images.txt").read_bytes(), b"")
        self.assertFalse((self.addon / "next_splash.bmp").exists())
        self.assertNotIn("splash.py --launch", self.vdf.read_text("utf-8").split('"10"')[0])
        backup = done["backup"]
        self.assertTrue((backup / "~mods/sub/readme.txt").is_file())
        self.assertTrue((backup / "LogicMods/b_P.pak").is_file())
        self.assertEqual((backup / "Splash.bmp").read_bytes(), b"BM shown")
        self.assertFalse(self.look().changed)

        self.manager.undo()
        after = {p: p.read_bytes() for p in self.root.rglob("*")
                 if p.is_file() and "state" not in p.relative_to(self.root).parts}
        self.assertEqual(after, before)

    def test_steam_running_leaves_its_settings(self):
        done = self.manager.clear(self.look(running=True))
        self.assertEqual((done["launch"], done["launch_left"]), (0, 1))
        self.assertEqual(self.vdf.read_bytes(), VDF.encode("utf-8"))
        self.assertEqual((self.addon / "images.txt").read_bytes(), b"")  # a launch adds nothing

    def test_nothing_to_clear(self):
        self.manager.clear(self.look())
        with self.assertRaises(ManageError):
            self.manager.clear(self.look())

    def test_closed_game_only(self):
        with mock.patch.object(manage.game_mod, "is_running", return_value=True):
            with self.assertRaises(ManageError):
                self.manager.clear(self.look())
        self.assertEqual(len(self.game.installed()), 2)


if __name__ == "__main__":
    unittest.main()
