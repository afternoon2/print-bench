"""Request checks for the bridge's XML-RPC server (no FreeCAD imports, unit-testable).

Only print-bench's MCP server may call the bridge: it sends the shared token from
<config dir>/bridge-token. Browsers are refused (any Origin header, non-XML bodies,
a Host other than 127.0.0.1/localhost), so a web page cannot run code in FreeCAD.
mcp/freecad_mcp/bridge_token.py holds the client's copy of the token-file logic.
"""

import hmac
import os
import re
import secrets
import time
from xmlrpc.server import SimpleXMLRPCRequestHandler, SimpleXMLRPCServer

TOKEN_HEADER = "X-Printbench-Token"
_TOKEN_RE = re.compile(r"[0-9a-f]{64,}")
_READ_WAIT = 2.0  # seconds to wait for a token file the other side is still writing
_MAX_DISCARD = 16 * 1024 * 1024


def token_path():
    base = os.environ.get("PRINTBENCH_CONFIG_DIR") or os.path.join(
        os.path.expanduser("~"), ".config", "printbench")
    return os.path.join(base, "bridge-token")


def load_or_create_token(path=None):
    """Return the shared token, creating the file (mode 0600) if it does not exist yet."""
    path = path or token_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return _read_token(path)
    token = secrets.token_hex(32)
    with os.fdopen(fd, "w", encoding="ascii") as fh:
        fh.write(token + "\n")
    return token


def _read_token(path):
    deadline = time.monotonic() + _READ_WAIT
    while True:
        with open(path, encoding="ascii", errors="replace") as fh:
            token = fh.read().strip()
        if _TOKEN_RE.fullmatch(token):
            return token
        if time.monotonic() >= deadline:
            raise ValueError(f"Bad print-bench bridge token in {path}; "
                             "delete the file and restart FreeCAD")
        time.sleep(0.05)


def check_request(headers, token, port):
    """Why the request must be refused, or None when it may be dispatched.

    headers: the request's http.client.HTTPMessage (case-insensitive get)."""
    sent = headers.get(TOKEN_HEADER) or ""
    if not hmac.compare_digest(sent.encode("utf-8"), token.encode("utf-8")):
        return "missing or wrong token"
    if headers.get("Origin") is not None:
        return "requests from web pages are not allowed"
    ctype = (headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
    if ctype != "text/xml":
        return "Content-Type must be text/xml"
    host = (headers.get("Host") or "").strip().lower()
    if host not in {f"127.0.0.1:{port}", f"localhost:{port}", "127.0.0.1", "localhost"}:
        return "unexpected Host"
    return None


class AuthRequestHandler(SimpleXMLRPCRequestHandler):
    """Refuses with 403 before dispatch unless check_request passes."""

    def do_POST(self):
        reason = check_request(self.headers, self.server.printbench_token,
                               self.server.server_address[1])
        if reason is None:
            super().do_POST()
            return
        self._discard_body()
        body = f"Forbidden: {reason}\n".encode("utf-8")
        self.send_response(403)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _discard_body(self):
        # Read the unused body so closing the socket does not reset the connection
        # before the client reads the 403.
        try:
            left = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return
        if left > _MAX_DISCARD:
            return
        while left > 0:
            chunk = self.rfile.read(min(left, 65536))
            if not chunk:
                return
            left -= len(chunk)


def make_server(host, port, token, instance):
    """An XML-RPC server for instance's methods that requires token on every request."""
    server = SimpleXMLRPCServer((host, int(port)), requestHandler=AuthRequestHandler,
                                allow_none=True, logRequests=False)
    server.printbench_token = token
    server.register_instance(instance)
    return server
