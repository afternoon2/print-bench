"""Auto-loaded by FreeCAD at GUI startup; starts the MCP RPC server."""

import os

# FreeCAD adds each Mod/<addon> directory to sys.path at startup, so sibling
# modules (core.py, rpc_server.py) are already importable. Note: FreeCAD execs
# this file without defining __file__, so it can't be used here.

try:
    import rpc_server
    rpc_server.start_server(
        host=os.environ.get("PRINTBENCH_HOST", "127.0.0.1"),
        port=int(os.environ.get("PRINTBENCH_PORT", "9876")),
    )
except Exception as exc:  # pragma: no cover - GUI-only
    import FreeCAD
    FreeCAD.Console.PrintError(f"[print-bench] failed to start RPC server: {exc}\n")
