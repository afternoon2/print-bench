"""Auto-loaded by FreeCAD at GUI startup; starts the MCP RPC server."""

import os

# FreeCAD adds each Mod/<addon> directory to sys.path at startup, so sibling
# modules (printbench_rpc.py, printbench_core.py, printbench_export_logic.py)
# are already importable. Their names are unique so they cannot collide with
# another addon's flat modules (e.g. Mod/freecad_mcp's core.py, rpc_server.py).
# Note: FreeCAD execs this file without defining __file__, so it can't be used.

try:
    import printbench_rpc
    printbench_rpc.start_server(
        host=os.environ.get("PRINTBENCH_HOST", "127.0.0.1"),
        port=int(os.environ.get("PRINTBENCH_PORT", "9876")),
    )
except Exception as exc:  # pragma: no cover - GUI-only
    import FreeCAD
    FreeCAD.Console.PrintError(f"[print-bench] failed to start RPC server: {exc}\n")
