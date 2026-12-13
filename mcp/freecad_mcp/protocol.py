"""JSON-RPC 2.0 framing over newline-delimited streams (stdlib only)."""

import json

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class JSONRPCError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def read_message(reader):
    """Read one newline-delimited JSON object. Return None at EOF."""
    while True:
        line = reader.readline()
        if line == "":
            return None
        line = line.strip()
        if line == "":
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            raise JSONRPCError(PARSE_ERROR, f"Parse error: {exc}") from exc
        if msg is None:
            # A JSON null line must not look like end of input.
            raise JSONRPCError(INVALID_REQUEST, "Invalid Request")
        return msg


def write_message(writer, obj):
    writer.write(json.dumps(obj) + "\n")
    writer.flush()


def make_response(msg_id, result):
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def make_error(msg_id, code, message, data=None):
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": msg_id, "error": error}
