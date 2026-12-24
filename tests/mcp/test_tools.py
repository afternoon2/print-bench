import json
import os
import tempfile
import unittest
from pathlib import Path

from freecad_mcp.server import MCPServer
from freecad_mcp.rpc_client import FreeCADConnectionError
from freecad_mcp.tools import register_tools


class FakeClient:
    def __init__(self, **overrides):
        self._overrides = overrides
        self.calls = []

    def ping(self):
        return self._overrides.get("ping", {"version": "1.0", "gui": True})

    def run_python(self, code):
        if "run_python" in self._overrides:
            return self._overrides["run_python"]
        return {"ok": True, "stdout": "hello\n", "result_repr": "42",
                "error": None, "traceback": None}

    def get_screenshot(self, view, width, height):
        return {"ok": True, "image_b64": "aGVsbG8=", "error": None}

    def get_objects(self, doc=None):
        return [{"name": "Box", "label": "Box", "type": "Part::Box", "visible": True}]

    def get_document_info(self):
        return {"active_doc": "Unnamed", "docs": ["Unnamed"],
                "objects_count": 1, "errors": []}

    def export_model(self, fcstd, stl, threemf):
        self.calls.append(("export_model", fcstd, stl, threemf))
        if "export_model" in self._overrides:
            return self._overrides["export_model"]
        return {"ok": True, "files": [fcstd, stl, threemf]}

    def check_printability(self, fcstd, limits):
        self.calls.append(("check_printability", fcstd, limits))
        return self._overrides.get(
            "check_printability", {"ok": True, "report": {"status": "pass", "parts": []}})

    def close_document(self, fcstd):
        self.calls.append(("close_document", fcstd))
        return self._overrides.get("close_document", {"ok": True, "closed": True})


class UnreachableClient(FakeClient):
    def ping(self):
        raise FreeCADConnectionError("FreeCAD not reachable ... run_headless")

    def run_python(self, code):
        raise FreeCADConnectionError("FreeCAD not reachable ... run_headless")


def build(client, run_headless=None):
    server = MCPServer()
    if run_headless is None:
        run_headless = lambda script, timeout=60: {
            "ok": True, "returncode": 0, "stdout": "ok", "stderr": ""}
    register_tools(server, client, run_headless=run_headless)
    return server


def call(server, name, arguments):
    return server.handle_message({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    })["result"]


class ToolRegistrationTests(unittest.TestCase):
    def test_all_tools_registered(self):
        server = build(FakeClient())
        listed = server.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
        names = {t["name"] for t in listed["result"]["tools"]}
        self.assertEqual(
            names, {"run_python", "get_screenshot", "get_scene",
                    "run_headless", "connection_status",
                    "export_model", "close_model", "check_printability"})


class RunPythonToolTests(unittest.TestCase):
    def test_success_returns_text_with_result(self):
        result = call(build(FakeClient()), "run_python", {"code": "6*7"})
        self.assertFalse(result["isError"])
        text = result["content"][0]["text"]
        self.assertIn("42", text)
        self.assertIn("hello", text)

    def test_python_error_is_described_in_text_not_iserror(self):
        client = FakeClient(run_python={
            "ok": False, "stdout": "", "result_repr": "",
            "error": "NameError: name 'foo' is not defined",
            "traceback": "Traceback...\nNameError"})
        result = call(build(client), "run_python", {"code": "foo"})
        self.assertFalse(result["isError"])
        self.assertIn("NameError", result["content"][0]["text"])

    def test_connection_error_becomes_iserror(self):
        result = call(build(UnreachableClient()), "run_python", {"code": "1"})
        self.assertTrue(result["isError"])
        self.assertIn("run_headless", result["content"][0]["text"])

    def test_post_processing_warning_is_surfaced_on_ok_path(self):
        client = FakeClient(run_python={
            "ok": True, "stdout": "", "result_repr": "None",
            "error": "Recompute failed: X", "traceback": "..."})
        result = call(build(client), "run_python", {"code": "1"})
        self.assertFalse(result["isError"])
        self.assertIn("Recompute failed: X", result["content"][0]["text"])


class ScreenshotToolTests(unittest.TestCase):
    def test_returns_image_content(self):
        result = call(build(FakeClient()), "get_screenshot", {})
        block = result["content"][0]
        self.assertEqual(block["type"], "image")
        self.assertEqual(block["mimeType"], "image/png")
        self.assertEqual(block["data"], "aGVsbG8=")


class SceneToolTests(unittest.TestCase):
    def test_returns_document_and_objects_json(self):
        result = call(build(FakeClient()), "get_scene", {})
        payload = json.loads(result["content"][0]["text"])
        self.assertEqual(payload["document"]["active_doc"], "Unnamed")
        self.assertEqual(payload["objects"][0]["name"], "Box")


class HeadlessToolTests(unittest.TestCase):
    def test_reports_returncode_and_output(self):
        result = call(build(FakeClient()), "run_headless", {"script": "print(1)"})
        self.assertIn("returncode", result["content"][0]["text"])


class ConnectionStatusToolTests(unittest.TestCase):
    def test_connected(self):
        result = call(build(FakeClient()), "connection_status", {})
        self.assertIn("connected", result["content"][0]["text"].lower())

    def test_not_connected(self):
        result = call(build(UnreachableClient()), "connection_status", {})
        self.assertIn("not", result["content"][0]["text"].lower())


def make_project(root, folders=("wall-hook",), format=2):
    meta = {"format": format, "name": "Demo", "slug": "demo", "printer": "Test MK4",
            "models": [{"name": f, "folder": f, "filament": "PLA"} for f in folders]}
    (root / ".printbench").mkdir(parents=True)
    (root / ".printbench" / "project.json").write_text(json.dumps(meta))


class ModelToolTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "demo"
        make_project(self.project)
        saved = os.environ.pop("CLAUDE_PROJECT_DIR", None)
        if saved is not None:
            self.addCleanup(os.environ.__setitem__, "CLAUDE_PROJECT_DIR", saved)
        else:
            self.addCleanup(os.environ.pop, "CLAUDE_PROJECT_DIR", None)
        self.client = FakeClient()
        self.server = build(self.client)

    def paths(self, folder="wall-hook", project=None):
        root = str(project or self.project)
        out = os.path.join(root, "out", folder, folder)
        return os.path.join(root, "src", folder, folder) + ".FCStd", out + ".stl", out + ".3mf"

    def text(self, result):
        self.assertFalse(result["isError"])
        return result["content"][0]["text"]


class ExportModelToolTests(ModelToolTestCase):
    def test_exports_three_absolute_paths(self):
        result = call(self.server, "export_model",
                      {"folder": "wall-hook", "project_dir": str(self.project)})
        self.assertEqual(self.client.calls, [("export_model", *self.paths())])
        text = self.text(result)
        for path in self.paths():
            self.assertIn(path, text)

    def test_creates_the_output_folder(self):
        # The bridge in FreeCAD only creates the folder of the .FCStd.
        call(self.server, "export_model",
             {"folder": "wall-hook", "project_dir": str(self.project)})
        self.assertTrue((self.project / "out/wall-hook").is_dir())

    def test_legacy_project_keeps_one_folder_per_model(self):
        old = self.root / "old"
        make_project(old, format=1)
        call(self.server, "export_model", {"folder": "wall-hook", "project_dir": str(old)})
        base = str(old / "wall-hook" / "wall-hook")
        self.assertEqual(self.client.calls,
                         [("export_model", base + ".FCStd", base + ".stl", base + ".3mf")])
        self.assertFalse((old / "out").exists())

    def test_project_dir_defaults_to_claude_project_dir(self):
        os.environ["CLAUDE_PROJECT_DIR"] = str(self.project)
        call(self.server, "export_model", {"folder": "wall-hook"})
        self.assertEqual(self.client.calls, [("export_model", *self.paths())])

    def test_project_dir_falls_back_to_cwd(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.project)
        call(self.server, "export_model", {"folder": "wall-hook"})
        project = Path(os.getcwd())
        self.assertEqual(self.client.calls,
                         [("export_model", *self.paths(project=project))])

    def test_relative_project_dir_is_made_absolute(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        call(self.server, "export_model", {"folder": "wall-hook", "project_dir": "demo"})
        project = Path(os.getcwd()) / "demo"
        self.assertEqual(self.client.calls,
                         [("export_model", *self.paths(project=project))])

    def test_outside_project_is_error_without_rpc(self):
        result = call(self.server, "export_model",
                      {"folder": "wall-hook", "project_dir": str(self.root)})
        self.assertIn("not a print-bench project", self.text(result))
        self.assertEqual(self.client.calls, [])

    def test_unknown_folder_is_error_without_rpc(self):
        result = call(self.server, "export_model",
                      {"folder": "lid", "project_dir": str(self.project)})
        self.assertIn("No model folder 'lid'", self.text(result))
        self.assertEqual(self.client.calls, [])

    def test_unsafe_folder_is_error_without_rpc(self):
        make_project(self.root / "odd", folders=("../escape",))
        result = call(self.server, "export_model",
                      {"folder": "../escape", "project_dir": str(self.root / "odd")})
        self.assertIn("Invalid model folder", self.text(result))
        self.assertEqual(self.client.calls, [])

    def test_unreadable_project_json_is_error_without_rpc(self):
        (self.project / ".printbench" / "project.json").write_text("{not json")
        result = call(self.server, "export_model",
                      {"folder": "wall-hook", "project_dir": str(self.project)})
        self.assertIn("Cannot read", self.text(result))
        self.assertEqual(self.client.calls, [])

    def test_bridge_failure_is_reported(self):
        client = FakeClient(export_model={"ok": False, "error": "Active document is X"})
        result = call(build(client), "export_model",
                      {"folder": "wall-hook", "project_dir": str(self.project)})
        text = self.text(result)
        self.assertIn("Export failed", text)
        self.assertIn("Active document is X", text)

    def test_connection_error_becomes_iserror(self):
        class Unreachable(FakeClient):
            def export_model(self, fcstd, stl, threemf):
                raise FreeCADConnectionError("FreeCAD not reachable")
        result = call(build(Unreachable()), "export_model",
                      {"folder": "wall-hook", "project_dir": str(self.project)})
        self.assertTrue(result["isError"])

    def test_description_tells_agent_when_to_call(self):
        listed = self.server.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
        tool = next(t for t in listed["result"]["tools"] if t["name"] == "export_model")
        self.assertIn("src/<folder>/<folder>.FCStd", tool["description"])
        self.assertIn("out/<folder>/<folder>.stl", tool["description"])
        self.assertIn("end of every change", tool["description"])
        self.assertEqual(tool["inputSchema"]["required"], ["folder"])


class CloseModelToolTests(ModelToolTestCase):
    def test_closes_document_by_absolute_path(self):
        result = call(self.server, "close_model",
                      {"folder": "wall-hook", "project_dir": str(self.project)})
        self.assertEqual(self.client.calls, [("close_document", self.paths()[0])])
        self.assertIn("Closed", self.text(result))

    def test_not_open_is_ok(self):
        client = FakeClient(close_document={"ok": True, "closed": False})
        result = call(build(client), "close_model",
                      {"folder": "wall-hook", "project_dir": str(self.project)})
        self.assertIn("was not open", self.text(result))

    def test_project_dir_defaults_to_claude_project_dir(self):
        os.environ["CLAUDE_PROJECT_DIR"] = str(self.project)
        call(self.server, "close_model", {"folder": "wall-hook"})
        self.assertEqual(self.client.calls, [("close_document", self.paths()[0])])

    def test_outside_project_is_error_without_rpc(self):
        result = call(self.server, "close_model",
                      {"folder": "wall-hook", "project_dir": str(self.root)})
        self.assertIn("not a print-bench project", self.text(result))
        self.assertEqual(self.client.calls, [])

    def test_unknown_folder_is_error_without_rpc(self):
        result = call(self.server, "close_model",
                      {"folder": "lid", "project_dir": str(self.project)})
        self.assertIn("No model folder 'lid'", self.text(result))
        self.assertEqual(self.client.calls, [])


class CheckPrintabilityToolTests(ModelToolTestCase):
    PRINTER = {"name": "Test MK4", "build_volume_mm": [250, 210, 220], "nozzle_mm": 0.4,
               "filaments": ["PLA", "TPU"]}

    def set_meta(self, filament="PLA", printer=PRINTER, project=None):
        path = (project or self.project) / ".printbench" / "project.json"
        meta = json.loads(path.read_text(encoding="utf-8"))
        meta["models"] = [{"name": "Hook", "folder": "wall-hook", "filament": filament}]
        meta["printer"] = printer
        path.write_text(json.dumps(meta), encoding="utf-8")

    def check(self, client=None, project=None):
        server = build(client) if client else self.server
        return call(server, "check_printability",
                    {"folder": "wall-hook", "project_dir": str(project or self.project)})

    def limits(self):
        self.check()
        return self.client.calls[-1][2]

    def test_sends_the_document_and_the_limits(self):
        self.set_meta()
        result = self.check()
        self.assertEqual(self.client.calls, [("check_printability", self.paths()[0], {
            "build_volume_mm": [250, 210, 220], "nozzle_mm": 0.4, "min_wall_mm": 0.8})])
        self.assertEqual(json.loads(self.text(result)), {"status": "pass", "parts": []})

    def test_writes_nothing_to_the_project(self):
        self.set_meta()
        before = sorted(self.project.rglob("*"))
        self.check()
        self.assertEqual(sorted(self.project.rglob("*")), before)

    def test_legacy_project(self):
        old = self.root / "old"
        make_project(old, format=1)
        self.set_meta(project=old)
        self.check(project=old)
        self.assertEqual(self.client.calls[0][1],
                         str(old / "wall-hook" / "wall-hook") + ".FCStd")

    def test_tpu_wall_agrees_with_agents_md(self):
        from printbench.agents_md import _MATERIALS
        self.set_meta("TPU")
        wall = self.limits()["min_wall_mm"]
        self.assertEqual(wall, 1.2)
        self.assertIn(f"walls at least {wall} mm", _MATERIALS["TPU"])
        self.assertEqual([f for f, text in _MATERIALS.items() if "walls at least" in text],
                         ["TPU"])

    def test_tpu_wall_with_a_wide_nozzle(self):
        self.set_meta("TPU", dict(self.PRINTER, nozzle_mm=0.8))
        self.assertEqual(self.limits()["min_wall_mm"], 1.6)

    def test_nozzle_defaults_to_0_4(self):
        self.set_meta(printer={"name": "X", "build_volume_mm": [1, 2, 3]})
        self.assertEqual(self.limits()["nozzle_mm"], 0.4)

    def test_unusable_printer_is_error_without_rpc(self):
        for printer in (None, {}, {"build_volume_mm": [1, 2]},
                        {"build_volume_mm": [1, "2", 3]},
                        {"build_volume_mm": [1, 2, 3], "nozzle_mm": 0}):
            self.set_meta(printer=printer)
            self.assertIn("printer", self.text(self.check()), printer)
        self.assertEqual(self.client.calls, [])

    def test_unknown_folder_is_error_without_rpc(self):
        result = call(self.server, "check_printability",
                      {"folder": "lid", "project_dir": str(self.project)})
        self.assertIn("No model folder 'lid'", self.text(result))
        self.assertEqual(self.client.calls, [])

    def test_bridge_failure_is_reported(self):
        self.set_meta()
        text = self.text(self.check(
            FakeClient(check_printability={"ok": False, "error": "no visible solids"})))
        self.assertIn("Check failed", text)
        self.assertIn("no visible solids", text)


if __name__ == "__main__":
    unittest.main()
