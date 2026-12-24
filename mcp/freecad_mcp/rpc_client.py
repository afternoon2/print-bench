"""XML-RPC client for the FreeCAD addon (stdlib only)."""

import socket
import xmlrpc.client

from .bridge_token import TOKEN_HEADER, load_or_create_token, token_path


class FreeCADConnectionError(Exception):
    pass


def _unreachable(host, port, cause):
    return FreeCADConnectionError(
        f"FreeCAD GUI not reachable on {host}:{port} ({cause}). "
        "Is FreeCAD open with the print-bench bridge addon installed? "
        "Otherwise use the run_headless tool for batch operations."
    )


class _TimeoutTransport(xmlrpc.client.Transport):
    """Transport that sends the bridge token and applies a per-connection timeout
    instead of relying on the process-global socket default timeout."""

    def __init__(self, timeout, token):
        super().__init__(headers=[(TOKEN_HEADER, token)])
        self._timeout = timeout

    def make_connection(self, host):
        conn = super().make_connection(host)
        conn.timeout = self._timeout
        return conn


class FreeCADRPCClient:
    def __init__(self, host="127.0.0.1", port=9876, timeout=60, token=None):
        self.host = host
        self.port = int(port)
        self.timeout = timeout
        self._token = token  # None: read (or create) the token file on each call
        self._uri = f"http://{host}:{self.port}/"

    def _load_token(self):
        if self._token is not None:
            return self._token
        try:
            return load_or_create_token()
        except (OSError, ValueError) as exc:
            raise FreeCADConnectionError(
                f"Cannot read the print-bench bridge token {token_path()}: {exc}") from exc

    def _proxy(self):
        # A fresh proxy per call keeps timeouts simple and avoids stale sockets.
        transport = _TimeoutTransport(self.timeout, self._load_token())
        proxy = xmlrpc.client.ServerProxy(
            self._uri, allow_none=True, transport=transport)
        return proxy

    def _call(self, method, *args):
        proxy = self._proxy()
        try:
            return getattr(proxy, method)(*args)
        except socket.timeout as exc:  # before OSError, its base class
            raise FreeCADConnectionError(
                f"FreeCAD is still busy: no answer from {self.host}:{self.port} within "
                f"{self.timeout} s. The call may still complete in FreeCAD; check the "
                "scene before running it again.") from exc
        except (ConnectionError, OSError) as exc:
            raise _unreachable(self.host, self.port, exc) from exc
        except xmlrpc.client.ProtocolError as exc:
            if exc.errcode == 403:
                raise FreeCADConnectionError(
                    f"The print-bench bridge on {self.host}:{self.port} refused the request "
                    f"(403 Forbidden): its token does not match {token_path()}. "
                    "Restart FreeCAD so the bridge reads the token again.") from exc
            raise _unreachable(self.host, self.port, exc) from exc

    def ping(self):
        return self._call("ping")

    def run_python(self, code):
        return self._call("run_python", code)

    def get_screenshot(self, view, width, height):
        return self._call("get_screenshot", view, width, height)

    def get_objects(self, doc=None):
        return self._call("get_objects", doc)

    def get_document_info(self):
        return self._call("get_document_info")

    def export_model(self, fcstd, stl, threemf):
        return self._call("export_model", fcstd, stl, threemf)

    def check_printability(self, fcstd, limits):
        try:
            return self._call("check_printability", fcstd, limits, self.timeout)
        except xmlrpc.client.Fault as exc:
            if "is not supported" not in exc.faultString:
                raise
            raise FreeCADConnectionError(
                "FreeCAD runs an older print-bench bridge without check_printability. "
                "Restart FreeCAD so it loads the new one.") from exc

    def close_document(self, fcstd):
        return self._call("close_document", fcstd)
