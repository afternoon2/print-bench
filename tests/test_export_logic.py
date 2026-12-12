import os
import tempfile
import unittest

import tests.mcp  # noqa: F401  (puts freecad_addon on sys.path)
from printbench_export_logic import (
    choose_document, document_for_file, is_reference, select_export_objects)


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

    def test_unsaved_active_chosen_when_target_does_not_exist_yet(self):
        docs = [("Unnamed", "")]
        self.assertEqual(
            choose_document(docs, "Unnamed", self.target, target_exists=False), "Unnamed")

    def test_existing_target_not_open_is_refused(self):
        docs = [("Unnamed", "")]
        with self.assertRaises(ValueError) as ctx:
            choose_document(docs, "Unnamed", self.target, target_exists=True)
        self.assertEqual(
            str(ctx.exception),
            f"{self.target} exists but is not open. Open it in FreeCAD first.")

    def test_existing_target_that_is_open_is_chosen(self):
        docs = [("Unnamed", ""), ("hook", self.target)]
        self.assertEqual(
            choose_document(docs, "Unnamed", self.target, target_exists=True), "hook")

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



def obj(name, visible=True, solids=True, users=(), containers=(), reference=False):
    return {"name": name, "visible": visible, "has_solids": solids,
            "users": list(users), "is_reference": reference,
            "containers": list(containers)}


def body_with_pad(body="Body", pad="Pad", sketch="Sketch", body_visible=True):
    # Pad and Sketch live in the Body; the Pad uses the Sketch.
    return [
        obj(body, visible=body_visible),
        obj(pad, users=[body], containers=[body]),
        obj(sketch, visible=False, solids=False, users=[pad, body],
            containers=[body]),
    ]


class SelectExportObjectsTests(unittest.TestCase):
    def test_body_with_pad_exports_only_body(self):
        self.assertEqual(select_export_objects(body_with_pad()), ["Body"])

    def test_two_independent_bodies_export_both(self):
        objs = body_with_pad("Body", "Pad") + body_with_pad("Body001", "Pad001", "Sketch001")
        self.assertEqual(select_export_objects(objs), ["Body", "Body001"])

    def test_hidden_body_exports_nothing_from_it(self):
        self.assertEqual(select_export_objects(body_with_pad(body_visible=False)), [])

    def test_feature_in_hidden_part_container_is_excluded(self):
        objs = [obj("Part", visible=False, solids=False),
                obj("Body", users=["Part"], containers=["Part"]),
                obj("Pad", users=["Body"], containers=["Body", "Part"])]
        self.assertEqual(select_export_objects(objs), [])

    def test_standalone_box_is_included(self):
        self.assertEqual(select_export_objects([obj("Box")]), ["Box"])

    def test_cut_with_hidden_inputs_exports_only_cut(self):
        objs = [obj("Cut"),
                obj("Box", visible=False, users=["Cut"]),
                obj("Cylinder", visible=False, users=["Cut"])]
        self.assertEqual(select_export_objects(objs), ["Cut"])

    def test_cut_with_visible_inputs_still_exports_only_cut(self):
        objs = [obj("Cut"), obj("Box", users=["Cut"]),
                obj("Cylinder", users=["Cut"])]
        self.assertEqual(select_export_objects(objs), ["Cut"])

    def test_use_through_a_hidden_object_still_consumes(self):
        objs = [obj("Box", users=["Cut"]), obj("Cut", visible=False, users=["Fillet"]),
                obj("Fillet")]
        self.assertEqual(select_export_objects(objs), ["Fillet"])

    def test_body_referenced_by_binder_in_other_body_exports_both(self):
        objs = body_with_pad("Body", "Pad") + body_with_pad("Body001", "Pad001", "Sketch001")
        objs[0]["users"] = ["Binder"]
        objs.append(obj("Binder", users=["Body001"], containers=["Body001"],
                        reference=True))
        self.assertEqual(select_export_objects(objs), ["Body", "Body001"])

    def test_draft_clone_of_box_exports_both(self):
        objs = [obj("Box", users=["Clone"]), obj("Clone", reference=True)]
        self.assertEqual(select_export_objects(objs), ["Box", "Clone"])

    def test_mirrored_visible_original_exports_both(self):
        objs = [obj("Box", users=["Mirror"]),
                obj("Mirror", reference=is_reference("Part::Mirroring", None))]
        self.assertEqual(select_export_objects(objs), ["Box", "Mirror"])

    def test_is_reference_types(self):
        for type_id, proxy in (("PartDesign::ShapeBinder", None),
                               ("PartDesign::SubShapeBinder", None),
                               ("Part::Mirroring", None),
                               ("Part::FeaturePython", "Clone")):
            self.assertTrue(is_reference(type_id, proxy), type_id)
        for type_id, proxy in (("Part::Cut", None), ("PartDesign::Body", None),
                               ("Part::FeaturePython", "Array")):
            self.assertFalse(is_reference(type_id, proxy), type_id)

    def test_cyclic_users_do_not_loop(self):
        objs = [obj("A", users=["B"]), obj("B", users=["A"])]
        self.assertEqual(select_export_objects(objs), [])

    def test_objects_without_solids_are_skipped(self):
        objs = [obj("Box"), obj("Sketch", solids=False), obj("Hidden", visible=False)]
        self.assertEqual(select_export_objects(objs), ["Box"])


if __name__ == "__main__":
    unittest.main()
