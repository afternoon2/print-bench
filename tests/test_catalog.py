import json
import unittest

from printbench.catalog import CATALOG, load_own, lookup
from printbench.config import load_config
from printbench.errors import PrintbenchError
from tests.helpers import TempEnv, run_cli


class CatalogTests(unittest.TestCase):
    def setUp(self):  # never read the real ~/.config/printbench
        self.env = TempEnv()
        self.env.__enter__()
        self.addCleanup(self.env.__exit__)

    def test_catalog_shape(self):
        # The question tool takes 2 to 4 options, so brands, series and models all obey that.
        self.assertEqual(list(CATALOG), ["Bambu Lab", "Prusa", "Creality", "Elegoo"])
        for brand, series in CATALOG.items():
            self.assertTrue(2 <= len(series) <= 4, brand)
            names = [m for models in series.values() for m in models]
            self.assertEqual(len(names), len(set(names)), f"{brand}: duplicate model")
            for title, models in series.items():
                self.assertTrue(2 <= len(models) <= 4, f"{brand} {title}")
                for model, volume in models.items():
                    self.assertEqual(len(volume), 3, model)
                    self.assertTrue(all(d > 0 for d in volume), model)

    def test_every_model_is_found(self):
        for brand, series in CATALOG.items():
            for models in series.values():
                for model, volume in models.items():
                    self.assertEqual(lookup(f"{brand} {model}"), volume)

    def test_two_nozzle_printer_uses_the_one_nozzle_volume(self):
        # Two nozzles together reach 350 mm. One nozzle reaches 325 mm.
        self.assertEqual(lookup("Bambu Lab H2D"), (325, 320, 325))

    def test_models_without_a_confirmed_volume_are_not_listed(self):
        # H2C: 325x320x320 or 305x320x325, by nozzle. Neptune 3: the sources disagree.
        for name in ("Bambu Lab H2C", "Elegoo Neptune 3"):
            self.assertIsNone(lookup(name), name)

    def test_lookup(self):
        self.assertEqual(lookup("Prusa MK4S"), (250, 210, 220))
        self.assertEqual(lookup("Bambu Lab A1 mini"), (180, 180, 180))
        self.assertIsNone(lookup("Voron 2.4"))
        self.assertIsNone(lookup("MK4S"))

    def test_lookup_ignores_case_and_spacing(self):
        self.assertEqual(lookup("  prusa   mk4s "), (250, 210, 220))


class CatalogCliTests(unittest.TestCase):
    def setUp(self):  # never read the real ~/.config/printbench
        self.env = TempEnv()
        self.env.__enter__()
        self.addCleanup(self.env.__exit__)

    def test_cli_catalog(self):
        r = run_cli("printer", "catalog")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(lines[0], "Bambu Lab / A series: A1 mini, A1, A2L")
        self.assertEqual(len(lines), sum(len(series) for series in CATALOG.values()))

    def test_cli_add_preset(self):
        with TempEnv():
            r = run_cli("printer", "add", "Bambu Lab A1", "--preset", "bambu lab a1")
            self.assertEqual(r.returncode, 0, r.stderr)
            p = load_config().printer("Bambu Lab A1")
            self.assertEqual(p.build_volume_mm, [256, 256, 256])
            self.assertEqual(p.filaments, ["PLA"])
            self.assertEqual(p.nozzle_mm, 0.4)

    def test_preset_and_volume_rules(self):
        with TempEnv():
            r = run_cli("printer", "add", "X", "--preset", "Prusa MK4S", "--volume", "1", "2", "3")
            self.assertEqual(r.returncode, 1)
            self.assertIn("not both", r.stderr)
            r = run_cli("printer", "add", "X")
            self.assertEqual(r.returncode, 1)
            self.assertIn("--volume or --preset", r.stderr)
            r = run_cli("printer", "add", "X", "--preset", "Voron 2.4")
            self.assertEqual(r.returncode, 1)
            self.assertIn("Unknown printer preset: Voron 2.4 (run: printbench printer catalog)",
                          r.stderr)
            self.assertEqual(load_config().printers, [])


class OwnListTests(unittest.TestCase):
    def setUp(self):
        self.env = TempEnv()
        self.env.__enter__()
        self.addCleanup(self.env.__exit__)
        self.path = self.env.root / "config" / "catalog.json"

    def write(self, text):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text, encoding="utf-8")

    def ok(self, *args):
        r = run_cli("printer", *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def fails(self, *args):
        r = run_cli("printer", *args)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn("Traceback", r.stderr)
        return r.stderr

    def test_add_stores_brand_and_model(self):
        out = self.ok("catalog", "add", "Voron", "2.4 350", "--volume", "350", "350", "340.5")
        self.assertEqual(out, "Added Voron 2.4 350 to your printer list\n")
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         {"Voron": {"2.4 350": [350, 350, 340.5]}})

    def test_hand_written_file_is_used(self):
        self.write('{"Voron": {"2.4 350": [350, 350, 340]}, "Bambu Lab": {"H2D Pro": [325, 320, 325]}}')
        self.assertEqual(lookup("voron 2.4  350"), (350, 350, 340))
        self.assertEqual(lookup("Bambu Lab H2D Pro"), (325, 320, 325))
        self.assertEqual(lookup("Bambu Lab A1"), (256, 256, 256))

    def test_own_entry_wins_over_built_in(self):
        self.write('{"bambu lab": {"a1": [250, 250, 250]}}')
        self.assertEqual(lookup("Bambu Lab A1"), (250, 250, 250))

    def test_catalog_prints_own_printers_first(self):
        self.ok("catalog", "add", "Voron", "2.4 350", "--volume", "350", "350", "340")
        self.ok("catalog", "add", "Voron", "0.2", "--volume", "120", "120", "120")
        lines = self.ok("catalog").splitlines()
        self.assertEqual(lines[:3], ["Your list: Voron 2.4 350", "Your list: Voron 0.2",
                                     "Bambu Lab / A series: A1 mini, A1, A2L"])

    def test_own_printer_works_as_preset(self):
        self.ok("catalog", "add", "Voron", "2.4 350", "--volume", "350", "350", "340")
        self.ok("add", "Voron 2.4 350", "--preset", "voron 2.4 350")
        self.assertEqual(load_config().printer("Voron 2.4 350").build_volume_mm, [350, 350, 340])

    def test_add_again_updates_the_entry(self):
        self.ok("catalog", "add", "Voron", "2.4 350", "--volume", "1", "2", "3")
        out = self.ok("catalog", "add", "voron", "2.4  350", "--volume", "350", "350", "340")
        self.assertEqual(out, "Updated voron 2.4 350 in your printer list\n")
        self.assertEqual(load_own(), {"voron": {"2.4 350": (350, 350, 340)}})

    def test_remove(self):
        self.ok("catalog", "add", "Voron", "2.4 350", "--volume", "350", "350", "340")
        self.ok("catalog", "add", "Voron", "0.2", "--volume", "120", "120", "120")
        self.assertEqual(self.ok("catalog", "remove", "voron", "0.2"),
                         "Removed Voron 0.2 from your printer list\n")
        self.assertEqual(load_own(), {"Voron": {"2.4 350": (350, 350, 340)}})
        self.ok("catalog", "remove", "Voron", "2.4 350")
        self.assertEqual(load_own(), {})

    def test_remove_and_update_take_every_spelling(self):
        twice = '{"Voron": {"0.2": [120, 120, 120], "Trident": [250, 250, 250]}, "voron": {"0.2 ": [1, 1, 1]}}'
        self.write(twice)
        self.ok("catalog", "remove", "Voron", "0.2")
        self.assertEqual(load_own(), {"Voron": {"Trident": (250, 250, 250)}})
        self.write(twice)
        self.ok("catalog", "add", "Voron", "0.2", "--volume", "125", "125", "125")
        self.assertEqual(load_own(), {"Voron": {"Trident": (250, 250, 250), "0.2": (125, 125, 125)}})

    def test_remove_unknown_fails(self):
        self.assertIn("Not in your printer list: Bambu Lab A1",
                      self.fails("catalog", "remove", "Bambu Lab", "A1"))

    def test_add_rejects_bad_values(self):
        for volume in (("0", "1", "1"), ("nan", "1", "1"), ("inf", "1", "1")):
            self.assertIn("3 dimensions greater than 0",
                          self.fails("catalog", "add", "Voron", "0.2", "--volume", *volume))
        self.assertIn("must not be empty",
                      self.fails("catalog", "add", " ", "0.2", "--volume", "1", "1", "1"))
        self.assertFalse(self.path.exists())

    def test_bad_file_gives_a_clear_error(self):
        for text in ("{", "[]", '{"Voron": [1, 2, 3]}', '{"Voron": {"0.2": [120, 120]}}',
                     '{"Voron": {"0.2": ["a", 1, 1]}}', '{"Voron": {"0.2": [true, 1, 1]}}',
                     '{"Voron": {"0.2": 120}}', '{"": {"0.2": [1, 1, 1]}}',
                     '{"Voron": {"0.2": [1, 1, 1%s]}}' % ("0" * 400)):  # too large for a float
            with self.subTest(text=text):
                self.write(text)
                with self.assertRaises(PrintbenchError) as cm:
                    load_own()
                self.assertIn(str(self.path), str(cm.exception))

    def test_bad_file_does_not_block_built_in_printers(self):
        self.write("{")
        r = run_cli("printer", "add", "Bambu Lab A1", "--preset", "Bambu Lab A1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("warning: Cannot read your printer list", r.stderr)
        self.assertEqual(load_config().printer("Bambu Lab A1").build_volume_mm, [256, 256, 256])
        # A name that only the file can hold gives the file error, not "unknown preset".
        self.assertIn("Cannot read your printer list",
                      self.fails("add", "Voron 0.2", "--preset", "Voron 0.2"))

    def test_bad_file_is_not_overwritten(self):
        self.write("{")
        self.assertIn("catalog.json",
                      self.fails("catalog", "add", "Voron", "0.2", "--volume", "1", "1", "1"))
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{")


if __name__ == "__main__":
    unittest.main()
