import io
import json
import os
import unittest

from freecad_mcp.__main__ import build_server, client_from_env
from freecad_mcp.rpc_client import FreeCADRPCClient


class FakeClient:
    def ping(self):
        return {"version": "1.0", "gui": True}
    def run_python(self, code):
        return {"ok": True, "stdout": "", "result_repr": "None",
                "error": None, "traceback": None}
    def get_screenshot(self, view, width, height):
        return {"ok": True, "image_b64": "eA==", "error": None}
    def get_objects(self, doc=None):
        return []
    def get_document_info(self):
        return {"active_doc": None, "docs": [], "objects_count": 0, "errors": []}


class MainTests(unittest.TestCase):
    def test_end_to_end_initialize_then_list_tools(self):
        server = build_server(client=FakeClient())
        reader = io.StringIO(
            '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n'
            '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
            '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}\n')
        writer = io.StringIO()
        server.run(reader, writer)
        lines = [json.loads(l) for l in writer.getvalue().splitlines()]
        # initialize response + tools/list response (notification produces nothing)
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "printbench-freecad")
        names = {t["name"] for t in lines[1]["result"]["tools"]}
        self.assertIn("run_python", names)


class ClientFromEnvTests(unittest.TestCase):
    def setUp(self):
        for key in ("PRINTBENCH_HOST", "PRINTBENCH_PORT", "PRINTBENCH_TIMEOUT"):
            saved = os.environ.pop(key, None)
            if saved is not None:
                self.addCleanup(os.environ.__setitem__, key, saved)
            else:
                self.addCleanup(os.environ.pop, key, None)

    def test_default_port_is_9876(self):
        client = client_from_env()
        self.assertEqual((client.host, client.port), ("127.0.0.1", 9876))
        self.assertEqual(FreeCADRPCClient().port, 9876)

    def test_env_overrides_host_and_port(self):
        os.environ["PRINTBENCH_HOST"] = "localhost"
        os.environ["PRINTBENCH_PORT"] = "12345"
        client = client_from_env()
        self.assertEqual((client.host, client.port), ("localhost", 12345))


if __name__ == "__main__":
    unittest.main()
