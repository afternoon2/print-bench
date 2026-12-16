"""Entry point: wire env config -> client -> tools -> stdio loop."""

import os
import sys

from .server import MCPServer
from .rpc_client import FreeCADRPCClient
from .tools import register_tools


def client_from_env():
    return FreeCADRPCClient(
        host=os.environ.get("PRINTBENCH_HOST", "127.0.0.1"),
        port=int(os.environ.get("PRINTBENCH_PORT", "9876")),
        timeout=int(os.environ.get("PRINTBENCH_TIMEOUT", "60")),
    )


def build_server(client=None):
    if client is None:
        client = client_from_env()
    server = MCPServer()
    register_tools(server, client)
    return server


def main():
    server = build_server()
    server.run(sys.stdin, sys.stdout)


if __name__ == "__main__":
    main()
