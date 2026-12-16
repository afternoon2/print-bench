"""GUI-independent Python execution for the FreeCAD addon.

Deliberately imports no FreeCAD modules so it is unit-testable off-GUI.
The production namespace (FreeCAD, Gui, Doc, ...) is injected by printbench_rpc.py.
"""

import ast
import contextlib
import io
import math
import os
import queue
import traceback

_DEFAULT_TIMEOUT = 60.0  # seconds; same default as the MCP client's PRINTBENCH_TIMEOUT
_TIMEOUT_MARGIN = 5.0


class PythonRunner:
    def __init__(self, namespace=None):
        self.namespace = {"__name__": "__printbench__"}
        if namespace:
            self.namespace.update(namespace)

    def run(self, code):
        stdout = io.StringIO()
        result_repr = ""
        try:
            tree = ast.parse(code, mode="exec")
            last_expr = None
            if tree.body and isinstance(tree.body[-1], ast.Expr):
                last_expr = ast.Expression(tree.body.pop().value)
            exec_code = compile(tree, "<print-bench>", "exec")
            with contextlib.redirect_stdout(stdout):
                exec(exec_code, self.namespace)
                if last_expr is not None:
                    value = eval(compile(last_expr, "<print-bench>", "eval"),
                                 self.namespace)
                    if value is not None:
                        result_repr = repr(value)
        except BaseException as exc:  # agent code may call sys.exit() or raise KeyboardInterrupt
            return {
                "ok": False,
                "stdout": stdout.getvalue(),
                "result_repr": "",
                "error": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc(),
            }
        return {
            "ok": True,
            "stdout": stdout.getvalue(),
            "result_repr": result_repr,
            "error": None,
            "traceback": None,
        }


def result_timeout():
    """How long the RPC thread waits for the GUI thread: PRINTBENCH_TIMEOUT plus a margin."""
    try:
        timeout = float(os.environ.get("PRINTBENCH_TIMEOUT", _DEFAULT_TIMEOUT))
    except ValueError:
        timeout = _DEFAULT_TIMEOUT
    if not (timeout > 0 and math.isfinite(timeout)):
        timeout = _DEFAULT_TIMEOUT
    return timeout + _TIMEOUT_MARGIN


def capture(func, box):
    """Run func and put ("ok", value) or ("err", exc) in box. Never raises, so nothing
    escapes into the Qt event loop."""
    try:
        box.put(("ok", func()))
    except BaseException as exc:
        box.put(("err", exc))


def wait_for(box, timeout):
    """Return the value capture() put in box, or raise its exception. Raise TimeoutError
    when nothing arrives within timeout seconds, so the RPC server never hangs."""
    try:
        status, value = box.get(timeout=timeout)
    except queue.Empty:
        raise TimeoutError(
            f"FreeCAD did not finish within {timeout:g} s; it may still be busy") from None
    if status == "ok":
        return value
    if isinstance(value, Exception):
        raise value
    # SystemExit, KeyboardInterrupt, ...: report them without stopping the server thread.
    raise RuntimeError(f"{type(value).__name__}: {value}")
