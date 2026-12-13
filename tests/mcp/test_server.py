import io
import json
import unittest

from freecad_mcp.server import MCPServer, PROTOCOL_VERSION


def make_server():
    server = MCPServer()
    server.register_tool(
        "echo",
        "Echo text back",
        {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
        lambda args: [{"type": "text", "text": args["text"]}],
    )
    return server


class InitializeTests(unittest.TestCase):
    def test_initialize_echoes_client_protocol_version(self):
        server = make_server()
        resp = server.handle_message({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "test", "version": "1"}},
        })
        self.assertEqual(resp["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", resp["result"]["capabilities"])
        self.assertEqual(resp["result"]["serverInfo"]["name"], "printbench-freecad")

    def test_initialize_falls_back_when_no_version(self):
        server = make_server()
        resp = server.handle_message({
            "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {},
        })
        self.assertEqual(resp["result"]["protocolVersion"], PROTOCOL_VERSION)

    def test_initialized_notification_returns_none(self):
        server = make_server()
        self.assertIsNone(server.handle_message(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}))


class ToolsListTests(unittest.TestCase):
    def test_lists_registered_tools(self):
        resp = make_server().handle_message(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools = resp["result"]["tools"]
        self.assertEqual(len(tools), 1)
        self.assertEqual(tools[0]["name"], "echo")
        self.assertIn("inputSchema", tools[0])


class ToolsCallTests(unittest.TestCase):
    def test_calls_tool_and_returns_content(self):
        resp = make_server().handle_message({
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "echo", "arguments": {"text": "hi"}},
        })
        self.assertEqual(resp["result"]["content"], [{"type": "text", "text": "hi"}])
        self.assertFalse(resp["result"].get("isError", False))

    def test_unknown_tool_is_error_result(self):
        resp = make_server().handle_message({
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {"name": "nope", "arguments": {}},
        })
        self.assertTrue(resp["result"]["isError"])

    def test_handler_exception_becomes_error_result(self):
        server = make_server()
        server.register_tool("boom", "raises", {"type": "object"},
                             lambda args: (_ for _ in ()).throw(RuntimeError("kaboom")))
        resp = server.handle_message({
            "jsonrpc": "2.0", "id": 5, "method": "tools/call",
            "params": {"name": "boom", "arguments": {}},
        })
        self.assertTrue(resp["result"]["isError"])
        self.assertIn("kaboom", resp["result"]["content"][0]["text"])


class UnknownMethodTests(unittest.TestCase):
    def test_unknown_method_returns_method_not_found(self):
        resp = make_server().handle_message(
            {"jsonrpc": "2.0", "id": 6, "method": "does/not/exist", "params": {}})
        self.assertEqual(resp["error"]["code"], -32601)


class InvalidRequestTests(unittest.TestCase):
    def test_non_object_messages_get_invalid_request(self):
        for msg in ([{"jsonrpc": "2.0", "id": 1, "method": "ping"}], "ping", 42, None, True):
            with self.subTest(msg=msg):
                resp = make_server().handle_message(msg)
                self.assertEqual(resp["error"]["code"], -32600)
                self.assertIsNone(resp["id"])


class RunLoopTests(unittest.TestCase):
    def test_batch_line_does_not_stop_the_loop(self):
        server = make_server()
        reader = io.StringIO(
            '[{"jsonrpc":"2.0","id":1,"method":"ping"}]\n'
            'null\n'
            '{"jsonrpc":"2.0","id":2,"method":"ping"}\n')
        writer = io.StringIO()
        server.run(reader, writer)
        replies = [json.loads(line) for line in writer.getvalue().splitlines()]
        self.assertEqual([r["error"]["code"] for r in replies[:2]], [-32600, -32600])
        self.assertEqual(replies[2], {"jsonrpc": "2.0", "id": 2, "result": {}})

    def test_run_processes_stream_until_eof(self):
        server = make_server()
        reader = io.StringIO(
            '{"jsonrpc":"2.0","id":1,"method":"tools/call",'
            '"params":{"name":"echo","arguments":{"text":"yo"}}}\n')
        writer = io.StringIO()
        server.run(reader, writer)
        self.assertIn('"yo"', writer.getvalue())


if __name__ == "__main__":
    unittest.main()
