"""GUI-independent Python execution for the FreeCAD addon.

Deliberately imports no FreeCAD modules so it is unit-testable off-GUI.
The production namespace (FreeCAD, Gui, Doc, ...) is injected by printbench_rpc.py.
"""

import ast
import contextlib
import io
import traceback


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
        except Exception as exc:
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
