"""The bridge's token and request checks (no FreeCAD needed)."""

import http.client
import os
import stat
import threading
import unittest
import xmlrpc.client
from pathlib import Path
from unittest import mock

import printbench_auth as auth  # flat addon module; tests/mcp/__init__.py puts it on sys.path
from freecad_mcp import bridge_token
from freecad_mcp.rpc_client import FreeCADConnectionError, FreeCADRPCClient
from tests.helpers import TempEnv

TOKEN = "ab" * 32
PING = xmlrpc.client.dumps((), "ping")


def _headers(**values):
    msg = http.client.HTTPMessage()
    names = {"token": auth.TOKEN_HEADER, "ctype": "Content-Type", "host": "Host",
             "origin": "Origin"}
    for key, value in values.items():
        if value is not None:
            msg[names[key]] = value
    return msg


def _good(**changes):
    values = {"token": TOKEN, "ctype": "text/xml", "host": "127.0.0.1:9876"}
    values.update(changes)
    return _headers(**values)


class CheckRequestTests(unittest.TestCase):
    def check(self, headers):
        return auth.check_request(headers, TOKEN, 9876)

    def test_good_request_passes(self):
        self.assertIsNone(self.check(_good()))

    def test_allowed_variants(self):
        for changes in ({"ctype": "text/xml; charset=utf-8"}, {"ctype": "TEXT/XML"},
                        {"host": "localhost:9876"}, {"host": "127.0.0.1"},
                        {"host": "localhost"}, {"host": "LOCALHOST:9876"}):
            with self.subTest(changes=changes):
                self.assertIsNone(self.check(_good(**changes)))

    def test_refusals(self):
        for changes in ({"token": None}, {"token": ""}, {"token": "cd" * 32},
                        {"token": TOKEN + "0"}, {"token": "é"},
                        {"origin": "https://evil.example"}, {"origin": "null"},
                        {"ctype": None}, {"ctype": "text/plain"},
                        {"ctype": "application/x-www-form-urlencoded"},
                        {"host": None}, {"host": "evil.example:9876"},
                        {"host": "127.0.0.1:1234"}, {"host": "127.0.0.1.evil.example"}):
            with self.subTest(changes=changes):
                self.assertIsNotNone(self.check(_good(**changes)))


class TokenFileTests(unittest.TestCase):
    """Both copies of the token-file logic (addon and MCP server) behave the same."""

    MODULES = (auth, bridge_token)

    def setUp(self):
        self.env = TempEnv().__enter__()
        self.addCleanup(self.env.__exit__)
        self.path = self.env.root / "config" / "bridge-token"

    def test_path_follows_config_dir(self):
        for module in self.MODULES:
            self.assertEqual(Path(module.token_path()), self.path)
            with mock.patch.dict(os.environ):
                del os.environ["PRINTBENCH_CONFIG_DIR"]
                self.assertEqual(Path(module.token_path()),
                                 Path.home() / ".config" / "printbench" / "bridge-token")

    def test_created_private_and_reused(self):
        for module in self.MODULES:
            with self.subTest(module=module.__name__):
                if self.path.exists():
                    self.path.unlink()
                token = module.load_or_create_token()
                self.assertRegex(token, r"^[0-9a-f]{64}$")
                self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
                self.assertEqual(self.path.read_text().strip(), token)
                self.assertEqual(module.load_or_create_token(), token)

    def test_either_side_reads_the_others_token(self):
        made_by_addon = auth.load_or_create_token()
        self.assertEqual(bridge_token.load_or_create_token(), made_by_addon)
        self.path.unlink()
        made_by_client = bridge_token.load_or_create_token()
        self.assertEqual(auth.load_or_create_token(), made_by_client)

    def test_waits_for_a_token_still_being_written(self):
        for module in self.MODULES:
            with self.subTest(module=module.__name__):
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(TOKEN[:10])
                timer = threading.Timer(0.1, self.path.write_text, (TOKEN + "\n",))
                timer.start()
                self.addCleanup(timer.cancel)
                self.assertEqual(module.load_or_create_token(), TOKEN)

    def test_bad_token_file_is_an_error(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("not a token\n")
        for module in self.MODULES:
            with self.subTest(module=module.__name__):
                with mock.patch.object(module, "_READ_WAIT", 0.1):
                    with self.assertRaises(ValueError) as cm:
                        module.load_or_create_token()
                self.assertIn(str(self.path), str(cm.exception))


class _Dummy:
    def __init__(self):
        self.calls = 0

    def ping(self):
        self.calls += 1
        return {"version": "test", "gui": True}


class BridgeServerTests(unittest.TestCase):
    """The real request handler on an ephemeral port, with a dummy dispatcher."""

    def start(self, token=TOKEN):
        self.dummy = _Dummy()
        server = auth.make_server("127.0.0.1", 0, token, self.dummy)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def post(self, headers, body=PING):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("POST", "/RPC2", body=body, headers=headers)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def good_headers(self, **changes):
        headers = {auth.TOKEN_HEADER: TOKEN, "Content-Type": "text/xml",
                   "Host": f"127.0.0.1:{self.port}"}
        headers.update(changes)
        return {k: v for k, v in headers.items() if v is not None}

    def test_client_with_the_token_gets_through(self):
        self.start()
        client = FreeCADRPCClient(port=self.port, timeout=5, token=TOKEN)
        self.assertEqual(client.ping()["version"], "test")
        self.assertEqual(self.dummy.calls, 1)

    def test_client_with_a_wrong_token_is_refused(self):
        self.start()
        client = FreeCADRPCClient(port=self.port, timeout=5, token="cd" * 32)
        with self.assertRaises(FreeCADConnectionError) as cm:
            client.ping()
        self.assertIn("403", str(cm.exception))
        self.assertIn("token", str(cm.exception))
        self.assertEqual(self.dummy.calls, 0)

    def test_both_sides_use_the_token_file(self):
        with TempEnv():
            self.start(token=auth.load_or_create_token())
            self.assertEqual(FreeCADRPCClient(port=self.port, timeout=5).ping()["gui"], True)

    def test_raw_requests(self):
        self.start()
        self.assertEqual(self.post(self.good_headers())[0], 200)
        self.assertEqual(self.post(self.good_headers(Host="localhost"))[0], 200)
        self.assertEqual(self.dummy.calls, 2)
        refused = (
            {auth.TOKEN_HEADER: None},
            {auth.TOKEN_HEADER: "cd" * 32},
            {"Origin": "https://evil.example"},
            {"Content-Type": "text/plain"},
            {"Content-Type": None},
            {"Host": f"evil.example:{self.port}"},
        )
        for changes in refused:
            with self.subTest(changes=changes):
                status, body = self.post(self.good_headers(**changes))
                self.assertEqual(status, 403)
                self.assertTrue(body.startswith(b"Forbidden"), body)
        self.assertEqual(self.dummy.calls, 2)


if __name__ == "__main__":
    unittest.main()
