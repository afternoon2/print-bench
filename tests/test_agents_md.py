import unittest

from printbench.agents_md import render_agents_md
from printbench.project import ProjectMeta
from tests.helpers import make_printer

ALL_LINES = [
    "- PLA: default rules above.",
    "- PETG: add 0.1 mm to the fit clearance.",
    "- ABS: expect ~0.6% shrinkage; avoid large flat areas that warp.",
    "- ASA: expect ~0.6% shrinkage; avoid large flat areas that warp.",
    "- TPU: walls at least 1.2 mm; avoid fine details and bridges.",
    "- PA: add 0.1 mm to the fit clearance; prone to warping.",
    "- PC: add 0.1 mm to the fit clearance; prone to warping.",
]


def meta(printer):
    return ProjectMeta(format=2, name="Stand", slug="stand", printer=printer, models=[])


class AgentsMdTest(unittest.TestCase):
    def test_contents(self):
        text = render_agents_md(meta(make_printer()))
        self.assertTrue(text.startswith("# Stand\n"))
        for s in ["250 × 210 × 220 mm", "Minimum wall thickness: 0.8 mm",
                  "- TPU: walls at least 1.2 mm", "Multi-material: no.",
                  "## Printer: Test MK4", "Fit clearance: 0.2 mm",
                  "printbench-freecad", "export_model", "check_printability", "Z up", "printbench commit-turn",
                  "`in/`", "`src/<model>/`", "`out/<model>/`", "`README.md`"]:
            self.assertIn(s, text)
        self.assertNotIn("- PETG:", text)

    def test_all_material_lines(self):
        printer = make_printer(filaments=["PLA", "PETG", "ABS", "ASA", "TPU", "PA", "PC"],
                               multi_material=True)
        text = render_agents_md(meta(printer))
        self.assertIn("Multi-material: yes.", text)
        mats = text.split("## Materials\n")[1].split("\n\n")[0].splitlines()
        self.assertEqual(mats, ALL_LINES)


if __name__ == "__main__":
    unittest.main()
