import io
import unittest

from freecad_mcp import protocol


class ReadMessageTests(unittest.TestCase):
    def test_reads_one_json_object_per_line(self):
        reader = io.StringIO('{"jsonrpc": "2.0", "id": 1, "method": "ping"}\n')
        msg = protocol.read_message(reader)
        self.assertEqual(msg["method"], "ping")
        self.assertEqual(msg["id"], 1)

    def test_returns_none_at_eof(self):
        reader = io.StringIO("")
        self.assertIsNone(protocol.read_message(reader))

    def test_malformed_json_raises_parse_error(self):
        reader = io.StringIO("{not json}\n")
        with self.assertRaises(protocol.JSONRPCError) as ctx:
            protocol.read_message(reader)
        self.assertEqual(ctx.exception.code, protocol.PARSE_ERROR)

    def test_many_blank_lines_do_not_cause_recursion_error(self):
        reader = io.StringIO(
            "\n\n\n" * 5000 + '{"jsonrpc":"2.0","id":1,"method":"ping"}\n')
        msg = protocol.read_message(reader)
        self.assertEqual(msg["method"], "ping")
        self.assertEqual(msg["id"], 1)


class WriteMessageTests(unittest.TestCase):
    def test_writes_json_with_trailing_newline(self):
        writer = io.StringIO()
        protocol.write_message(writer, {"jsonrpc": "2.0", "id": 1, "result": {}})
        self.assertEqual(
            writer.getvalue(),
            '{"jsonrpc": "2.0", "id": 1, "result": {}}\n',
        )


class HelperTests(unittest.TestCase):
    def test_make_response_shape(self):
        self.assertEqual(
            protocol.make_response(7, {"ok": True}),
            {"jsonrpc": "2.0", "id": 7, "result": {"ok": True}},
        )

    def test_make_error_shape(self):
        err = protocol.make_error(7, protocol.METHOD_NOT_FOUND, "nope")
        self.assertEqual(err["error"]["code"], protocol.METHOD_NOT_FOUND)
        self.assertEqual(err["error"]["message"], "nope")
        self.assertEqual(err["id"], 7)


if __name__ == "__main__":
    unittest.main()
