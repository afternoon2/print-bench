import unittest
from pathlib import Path

ADDON = Path(__file__).resolve().parent.parent.parent / "freecad_addon"


class AddonModuleNameTests(unittest.TestCase):
    def test_flat_modules_have_unique_prefix(self):
        # FreeCAD puts every Mod/<addon> folder on sys.path and shares sys.modules,
        # so generic names (core, rpc_server) would collide with Mod/freecad_mcp.
        names = sorted(p.stem for p in ADDON.glob("*.py") if p.stem != "InitGui")
        self.assertTrue(names)
        for name in names:
            self.assertTrue(name.startswith("printbench_"), name)


if __name__ == "__main__":
    unittest.main()
