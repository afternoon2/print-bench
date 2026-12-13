"""Minimal MCP server: tool registry + JSON-RPC dispatch over stdio."""

import traceback

from . import protocol
from . import __version__

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "printbench-freecad", "version": __version__}


class MCPServer:
    def __init__(self):
        self._tools = {}  # name -> {"description", "inputSchema", "handler"}

    def register_tool(self, name, description, input_schema, handler):
        self._tools[name] = {
            "description": description,
            "inputSchema": input_schema,
            "handler": handler,
        }

    # -- dispatch ---------------------------------------------------------
    def handle_message(self, msg):
        if not isinstance(msg, dict):
            # Batches (arrays) and bare values are not supported requests.
            return protocol.make_error(None, protocol.INVALID_REQUEST, "Invalid Request")
        method = msg.get("method")
        msg_id = msg.get("id")
        is_notification = "id" not in msg

        try:
            if method == "initialize":
                result = self._initialize(msg.get("params") or {})
            elif method == "tools/list":
                result = {"tools": self._tool_list()}
            elif method == "tools/call":
                result = self._call_tool(msg.get("params") or {})
            elif method in ("notifications/initialized", "notifications/cancelled"):
                return None
            elif method == "ping":
                result = {}
            else:
                if is_notification:
                    return None
                return protocol.make_error(
                    msg_id, protocol.METHOD_NOT_FOUND, f"Unknown method: {method}")
        except protocol.JSONRPCError as exc:
            return protocol.make_error(msg_id, exc.code, exc.message, exc.data)
        except Exception as exc:  # pragma: no cover - defensive
            return protocol.make_error(
                msg_id, protocol.INTERNAL_ERROR, f"Internal error: {exc}")

        if is_notification:
            return None
        return protocol.make_response(msg_id, result)

    def _initialize(self, params):
        requested = params.get("protocolVersion")
        version = requested if isinstance(requested, str) and requested else PROTOCOL_VERSION
        return {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        }

    def _tool_list(self):
        return [
            {"name": name, "description": t["description"], "inputSchema": t["inputSchema"]}
            for name, t in self._tools.items()
        ]

    def _call_tool(self, params):
        name = params.get("name")
        arguments = params.get("arguments") or {}
        tool = self._tools.get(name)
        if tool is None:
            return {
                "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
                "isError": True,
            }
        try:
            content = tool["handler"](arguments)
        except Exception as exc:
            return {
                "content": [{"type": "text",
                             "text": f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"}],
                "isError": True,
            }
        return {"content": content, "isError": False}

    # -- stdio loop -------------------------------------------------------
    def run(self, reader, writer):
        while True:
            try:
                msg = protocol.read_message(reader)
            except protocol.JSONRPCError as exc:
                protocol.write_message(writer, protocol.make_error(None, exc.code, exc.message))
                continue
            if msg is None:
                break
            response = self.handle_message(msg)
            if response is not None:
                protocol.write_message(writer, response)
