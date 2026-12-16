import unittest

from printbench.config import Config, Printer, load_config, save_config
from printbench.errors import PrintbenchError
from tests.helpers import TempEnv, make_printer


class PrinterTests(unittest.TestCase):
    def test_defaults(self):
        p = Printer(name="X", build_volume_mm=[1, 2, 3])
        self.assertEqual(p.nozzle_mm, 0.4)
        self.assertEqual(p.clearance_mm, 0.2)
        self.assertEqual(p.filaments, ["PLA"])
        self.assertFalse(p.multi_material)

    def test_min_wall(self):
        self.assertAlmostEqual(make_printer(nozzle_mm=0.4).min_wall_mm(), 0.8)
        self.assertAlmostEqual(make_printer(nozzle_mm=0.6).min_wall_mm(), 1.2)

    def test_validate_rejects(self):
        for kw in (dict(build_volume_mm=[0, 1, 1]), dict(name=""),
                   dict(filaments=["WOOD"]), dict(filaments=[])):
            with self.assertRaises(PrintbenchError, msg=str(kw)):
                make_printer(**kw).validate()
        make_printer().validate()

    def test_dict_round_trip(self):
        p = make_printer()
        self.assertEqual(Printer.from_dict(p.to_dict()), p)


class ConfigTests(unittest.TestCase):
    def test_missing_file_defaults(self):
        with TempEnv():
            cfg = load_config()
            self.assertEqual(cfg.projects_dir, "~/Documents/3D Prints")
            self.assertEqual(cfg.printers, [])
            self.assertIsNone(cfg.default_printer)

    def test_round_trip(self):
        with TempEnv():
            cfg = load_config()
            cfg.printers.append(make_printer())
            cfg.default_printer = "Test MK4"
            save_config(cfg)
            self.assertEqual(load_config(), cfg)

    def test_valid_json_with_wrong_content_is_a_config_error(self):
        with TempEnv() as env:
            path = env.root / "config" / "config.json"
            path.parent.mkdir()
            for text in ('[]', '{"printers": null}', '{"printers": ["A"]}',
                         '{"printers": [{"name": "A"}]}',
                         '{"printers": [{"name": "A", "build_volume_mm": 5}]}'):
                path.write_text(text)
                with self.subTest(text), self.assertRaises(PrintbenchError) as caught:
                    load_config()
                with self.subTest(text):
                    self.assertIn(f"Cannot read config {path}", str(caught.exception))

    def test_printer_lookup(self):
        a, b = make_printer(name="A"), make_printer(name="B")
        cfg = Config("~/x", "/f", "B", [a, b])
        self.assertIs(cfg.printer(None), b)
        self.assertIs(cfg.printer("A"), a)
        with self.assertRaises(PrintbenchError):
            cfg.printer("nope")


if __name__ == "__main__":
    unittest.main()
