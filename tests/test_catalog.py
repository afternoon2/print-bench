import unittest

from printbench.catalog import CATALOG, lookup
from printbench.config import load_config
from tests.helpers import TempEnv, run_cli


class CatalogTests(unittest.TestCase):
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

    def test_two_nozzle_printers_use_the_one_nozzle_volume(self):
        # Two nozzles together reach 350 mm (H2D) and 330 mm (H2C). One nozzle reaches 325 mm.
        self.assertEqual(lookup("Bambu Lab H2D"), (325, 320, 325))
        self.assertEqual(lookup("Bambu Lab H2C"), (325, 320, 325))

    def test_lookup(self):
        self.assertEqual(lookup("Prusa MK4S"), (250, 210, 220))
        self.assertEqual(lookup("Bambu Lab A1 mini"), (180, 180, 180))
        self.assertIsNone(lookup("Voron 2.4"))
        self.assertIsNone(lookup("MK4S"))

    def test_lookup_ignores_case_and_spacing(self):
        self.assertEqual(lookup("  prusa   mk4s "), (250, 210, 220))


class CatalogCliTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
