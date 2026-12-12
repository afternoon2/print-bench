import unittest

from printbench.errors import PrintbenchError
from printbench.slug import slugify


class SlugTests(unittest.TestCase):
    def test_polish_diacritics(self):
        self.assertEqual(slugify("Uchwyt na śmieci"), "uchwyt-na-smieci")
        self.assertEqual(slugify("Półka łazienkowa"), "polka-lazienkowa")

    def test_punctuation_and_spaces(self):
        self.assertEqual(slugify("  Paper -- Towel  Stand!! "), "paper-towel-stand")

    def test_empty_raises(self):
        for bad in ("!!!", ""):
            with self.assertRaises(PrintbenchError):
                slugify(bad)


if __name__ == "__main__":
    unittest.main()
