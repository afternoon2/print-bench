import threading
import unittest

import printbench_auth  # flat addon module; tests/mcp/__init__.py puts it on sys.path
from freecad_mcp.rpc_client import FreeCADRPCClient, FreeCADConnectionError

TOKEN = "0f" * 32


class _Handlers:
    def ping(self):
        return {"version": "1.0", "gui": True}

    def run_python(self, code):
        return {"ok": True, "stdout": "", "result_repr": repr(code),
                "error": None, "traceback": None}

    def export_model(self, fcstd, stl, threemf):
        return {"ok": True, "files": [fcstd, stl, threemf]}

    def close_document(self, fcstd):
        return {"ok": True, "closed": fcstd == "/p/a/a.FCStd"}


def start_server(instance=None):
    # The bridge's own server, so every round trip also passes the token checks.
    server = printbench_auth.make_server("127.0.0.1", 0, TOKEN, instance or _Handlers())
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


class RPCClientTests(unittest.TestCase):
    def test_ping_roundtrip(self):
        server, port = start_server()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        client = FreeCADRPCClient(port=port, timeout=5, token=TOKEN)
        self.assertEqual(client.ping()["gui"], True)

    def test_run_python_roundtrip(self):
        server, port = start_server()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        client = FreeCADRPCClient(port=port, timeout=5, token=TOKEN)
        result = client.run_python("1 + 1")
        self.assertTrue(result["ok"])

    def test_export_model_roundtrip(self):
        server, port = start_server()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        client = FreeCADRPCClient(port=port, timeout=5, token=TOKEN)
        result = client.export_model("/p/a/a.FCStd", "/p/a/a.stl", "/p/a/a.3mf")
        self.assertEqual(result["files"], ["/p/a/a.FCStd", "/p/a/a.stl", "/p/a/a.3mf"])

    def test_close_document_roundtrip(self):
        server, port = start_server()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        client = FreeCADRPCClient(port=port, timeout=5, token=TOKEN)
        self.assertEqual(client.close_document("/p/a/a.FCStd"), {"ok": True, "closed": True})

    def test_check_printability_roundtrip(self):
        class Checks:
            def check_printability(self, fcstd, limits, timeout):
                return {"ok": True, "report": {
                    "file": fcstd, "limits": limits, "timeout": timeout}}
        server, port = start_server(Checks())
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        client = FreeCADRPCClient(port=port, timeout=5, token=TOKEN)
        self.assertEqual(client.check_printability("/p/a.FCStd", {"nozzle_mm": 0.4})["report"],
                         {"file": "/p/a.FCStd", "limits": {"nozzle_mm": 0.4}, "timeout": 5})

    def test_check_printability_with_an_old_addon_says_restart(self):
        server, port = start_server()  # its handlers have no check_printability
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        client = FreeCADRPCClient(port=port, timeout=5, token=TOKEN)
        with self.assertRaises(FreeCADConnectionError) as ctx:
            client.check_printability("/p/a.FCStd", {})
        self.assertIn("Restart FreeCAD", str(ctx.exception))

    def test_connection_refused_raises_connection_error(self):
        # Port 1 is not listening.
        client = FreeCADRPCClient(port=1, timeout=2, token=TOKEN)
        with self.assertRaises(FreeCADConnectionError) as ctx:
            client.ping()
        self.assertIn("FreeCAD", str(ctx.exception))
        self.assertIn("run_headless", str(ctx.exception))

    def test_timeout_says_freecad_is_busy(self):
        release = threading.Event()

        class Slow:
            def run_python(self, code):
                release.wait(10)
                return {"ok": True}

        server, port = start_server(Slow())
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(release.set)
        client = FreeCADRPCClient(port=port, timeout=0.2, token=TOKEN)
        with self.assertRaises(FreeCADConnectionError) as ctx:
            client.run_python("slow()")
        self.assertIn("still busy", str(ctx.exception))
        self.assertIn("may still complete", str(ctx.exception))
        self.assertNotIn("run_headless", str(ctx.exception))
        self.assertNotIn("not reachable", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
