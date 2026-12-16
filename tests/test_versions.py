import unittest

from printbench.errors import PrintbenchError
from printbench.versions import Version, suggest


class VersionTest(unittest.TestCase):
    def test_suggest(self):
        self.assertEqual(suggest(None, False), Version(1, 0, 0))
        self.assertEqual(suggest(Version.parse("2.1.3"), True), Version(3, 0, 0))
        self.assertEqual(suggest(Version.parse("2.1.3"), False), Version(2, 2, 0))

    def test_parse_rejects(self):
        for bad in ("2.0", "v2.0.0", "2.0.0-beta", "", "\u0661.\u0660.\u0660", "1.0.\uff10"):
            with self.assertRaises(PrintbenchError, msg=bad):
                Version.parse(bad)

    def test_ordering_and_str(self):
        self.assertGreater(Version.parse("2.10.0"), Version.parse("2.9.0"))
        self.assertEqual(str(Version.parse("1.2.0")), "1.2.0")
