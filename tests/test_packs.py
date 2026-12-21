from t8patcher import packs
from t8patcher.check import NOTE, OK, check, open_mods
from t8patcher.game import Game
from t8patcher.iostore import load_order
from t8patcher.manage import Manager

from tests.test_patcher import A, DEPS, Case, write

C, T = b"assetCCC", b"assetTTT"
SHIRT = "Character/Item/model/common/female/upper/cmn_bdu_f_shirt/meshes/SK_CH_cmn_bdu_f_shirt_msl.uasset"
SKIN = "Character/Item/shared/female_body/textures/T_CH_femalebody_body_C.uasset"


class PackTest(Case):
    def setUp(self):
        super().setUp()
        write(self.paks, "pakchunk2-Windows_0_P", {
            C: ("SK_CH_kgr_body.uasset", []), T: (SKIN, []),
            b"ipkal001": ("Character/Item/Item_Prefab/kal/bdu/IP_kal_bdu_f_shirt.uasset", []),
            b"ipkgr001": ("Character/Item/Item_Prefab/kgr/bdu/IP_kgr_bdu_f_shirt.uasset", []),
            b"skinkal1": ("Character/Item/shared/unique_body/kal/materials/MI_CH_kal_body_skin.uasset", [T]),
            b"skinker1": ("Character/Item/shared/unique_body/ker/materials/MI_CH_ker_body_skin.uasset", [T])})
        self.game = Game(self.root / "game")
        self.manager = Manager(self.game, self.root / "state")

    def characters(self, path):
        return check(self.game, path, open_mods(self.game.installed())).characters

    def test_shared_item_names_everyone_who_wears_it(self):
        p = write(self.root / "src", "Shirt_P", {b"shirt001": (SHIRT, [])})
        self.assertEqual(self.characters(p), ["Anna", "Nina"])

    def test_shared_texture_names_the_characters_that_use_it(self):
        p = write(self.root / "src", "Skin_P", {T: (SKIN, [])})
        self.assertEqual(self.characters(p), ["Kunimitsu", "Nina"])
        self.assertEqual(packs.Index(self.game).named("T_plain.uasset"), set())

    def pack(self, stem, folder=None):
        return write(folder or self.mods, stem, {A: ("SK_CH_kal_body.uasset", DEPS[:2]),
                                                 C: ("SK_CH_kgr_body.uasset", [])})

    def test_new_pack_goes_below_a_mod_made_for_one_character(self):
        nina = self.mod("Nina_1500_P")
        new, = self.manager.install([self.pack("Pack_P", self.root / "src")])
        self.assertTrue(nina.exists())
        self.assertGreater(load_order(new.name), load_order("x_0_P"))
        self.assertLess(load_order(new.name), load_order(nina.name))
        self.assertEqual(self.characters(new), ["Anna", "Nina"])
        self.assertEqual(check(self.game, nina, open_mods(self.game.installed())).level, OK)

    def test_repair_puts_the_single_character_mod_on_top(self):
        pack, nina = self.pack("Pack_1001_P"), self.mod("Nina_1000_P")
        moved = self.manager.repair([pack])
        self.assertEqual({a.name: b.name for a, b in moved.items()},
                         {"Nina_1000_P.utoc": "Nina_1002_P.utoc"})
        report = check(self.game, pack.with_name("Pack_1001_P.utoc"), open_mods(self.game.installed()))
        self.assertEqual(report.level, NOTE)  # hidden on purpose, by a narrower mod
        self.manager.undo()
        self.assertTrue(pack.exists() and nina.exists())

    def test_install_of_a_pack_is_one_undo(self):
        self.pack("Pack_1000_P")
        new = self.manager.install([self.mod("Nina_P", folder=self.root / "src"),
                                    self.pack("Pack2_P", self.root / "src")])
        self.assertEqual(len(self.game.installed()), 3)
        self.manager.undo()
        self.assertEqual([p.name for p in self.game.installed()], ["Pack_1000_P.utoc"])
        self.assertFalse(any(p.exists() for p in new))

    def test_pack_that_hides_a_single_character_mod_is_a_warning(self):
        nina, self_pack = self.mod("Nina_1000_P"), self.pack("Pack_1001_P")
        report = check(self.game, nina, open_mods(self.game.installed()))
        self.assertTrue(report.fixable)
        self.assertIn("more characters", report.findings[0].text)

    def test_low_number_is_repaired_for_future_updates(self):
        p = self.mod("Old_5_P")
        report = check(self.game, p, open_mods(self.game.installed()))
        self.assertEqual((report.level, report.fixable), (NOTE, True))
        self.assertEqual(self.manager.fix(p).name, "Old_1000_P.utoc")
