import threading
import unittest
from xmlrpc.server import SimpleXMLRPCServer

from freecad_mcp.rpc_client import FreeCADRPCClient, FreeCADConnectionError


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


def start_server():
    server = SimpleXMLRPCServer(("127.0.0.1", 0), allow_none=True, logRequests=False)
    server.register_instance(_Handlers())
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


class RPCClientTests(unittest.TestCase):
    def test_ping_roundtrip(self):
        server, port = start_server()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        client = FreeCADRPCClient(port=port, timeout=5)
        self.assertEqual(client.ping()["gui"], True)

    def test_run_python_roundtrip(self):
        server, port = start_server()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        client = FreeCADRPCClient(port=port, timeout=5)
        result = client.run_python("1 + 1")
        self.assertTrue(result["ok"])

    def test_export_model_roundtrip(self):
        server, port = start_server()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        client = FreeCADRPCClient(port=port, timeout=5)
        result = client.export_model("/p/a/a.FCStd", "/p/a/a.stl", "/p/a/a.3mf")
        self.assertEqual(result["files"], ["/p/a/a.FCStd", "/p/a/a.stl", "/p/a/a.3mf"])

    def test_close_document_roundtrip(self):
        server, port = start_server()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        client = FreeCADRPCClient(port=port, timeout=5)
        self.assertEqual(client.close_document("/p/a/a.FCStd"), {"ok": True, "closed": True})

    def test_connection_refused_raises_connection_error(self):
        # Port 1 is not listening.
        client = FreeCADRPCClient(port=1, timeout=2)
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

        server = SimpleXMLRPCServer(("127.0.0.1", 0), allow_none=True, logRequests=False)
        server.register_instance(Slow())
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(release.set)
        client = FreeCADRPCClient(port=server.server_address[1], timeout=0.2)
        with self.assertRaises(FreeCADConnectionError) as ctx:
            client.run_python("slow()")
        self.assertIn("still busy", str(ctx.exception))
        self.assertIn("may still complete", str(ctx.exception))
        self.assertNotIn("run_headless", str(ctx.exception))
        self.assertNotIn("not reachable", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
