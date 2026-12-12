import os
import tempfile
import unittest

import tests.mcp  # noqa: F401  (puts freecad_addon on sys.path)
from printbench_export_logic import choose_document, document_for_file


class ChooseDocumentTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.target = os.path.join(self.root, "hook", "hook.FCStd")
        self.other = os.path.join(self.root, "lid", "lid.FCStd")

    def test_match_by_file_wins_over_active(self):
        docs = [("Unnamed", ""), ("hook", self.target)]
        self.assertEqual(choose_document(docs, "Unnamed", self.target), "hook")

    def test_match_by_file_ignores_unnormalised_spelling(self):
        spelled = os.path.join(self.root, "hook", "..", "hook", "hook.FCStd")
        docs = [("hook", spelled)]
        self.assertEqual(choose_document(docs, None, self.target), "hook")

    def test_unsaved_active_chosen_when_no_match(self):
        docs = [("lid", self.other), ("Unnamed", "")]
        self.assertEqual(choose_document(docs, "Unnamed", self.target), "Unnamed")

    def test_active_with_other_file_raises_naming_both_paths(self):
        docs = [("lid", self.other)]
        with self.assertRaises(ValueError) as ctx:
            choose_document(docs, "lid", self.target)
        self.assertEqual(
            str(ctx.exception),
            f"Active document is {self.other}, not {self.target}. "
            "Open or create the model's document first.")

    def test_nothing_open_raises(self):
        with self.assertRaises(ValueError) as ctx:
            choose_document([], None, self.target)
        self.assertEqual(str(ctx.exception), f"No open document for {self.target}")

    def test_no_active_and_no_match_raises(self):
        with self.assertRaises(ValueError) as ctx:
            choose_document([("lid", self.other)], None, self.target)
        self.assertEqual(str(ctx.exception), f"No open document for {self.target}")


class DocumentForFileTests(unittest.TestCase):
    def test_returns_name_of_doc_with_that_file(self):
        docs = [("Unnamed", ""), ("hook", "/p/hook/hook.FCStd")]
        self.assertEqual(document_for_file(docs, "/p/hook/./hook.FCStd"), "hook")

    def test_returns_none_when_not_open(self):
        docs = [("Unnamed", ""), ("lid", "/p/lid/lid.FCStd")]
        self.assertIsNone(document_for_file(docs, "/p/hook/hook.FCStd"))


if __name__ == "__main__":
    unittest.main()
