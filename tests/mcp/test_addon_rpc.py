"""printbench_rpc.py with fake FreeCAD and Qt modules (no FreeCAD needed)."""

import importlib
import sys
import types
import unittest
import xmlrpc.client
from unittest import mock

from freecad_mcp.rpc_client import FreeCADConnectionError, FreeCADRPCClient
from tests.helpers import TempEnv


class _FakeQObject:
    def __init__(self):
        pass

    def moveToThread(self, thread):
        pass


class _FakeQTimer:
    run_callbacks = True  # False: the GUI thread never gets to the callback

    @classmethod
    def singleShot(cls, msec, context, func):
        if cls.run_callbacks:
            func()


def _fake_modules():
    app = types.SimpleNamespace(thread=lambda: None)
    qtcore = types.SimpleNamespace(
        QObject=_FakeQObject, QTimer=_FakeQTimer,
        QCoreApplication=types.SimpleNamespace(instance=lambda: app))
    pyside = types.ModuleType("PySide6")
    pyside.QtCore = qtcore
    freecad = types.ModuleType("FreeCAD")
    freecad.ActiveDocument = None
    freecad.Version = lambda: ["1", "0", "2", "dev"]
    freecad.Console = types.SimpleNamespace(PrintMessage=lambda text: None)
    gui = types.ModuleType("FreeCADGui")
    gui.updateGui = lambda: None
    return {"FreeCAD": freecad, "FreeCADGui": gui, "PySide6": pyside,
            "PySide6.QtCore": qtcore}


class AddonRPCTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(sys.modules, _fake_modules())
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("printbench_rpc", None)
        self.rpc = importlib.import_module("printbench_rpc")
        self.addCleanup(sys.modules.pop, "printbench_rpc", None)
        _FakeQTimer.run_callbacks = True
        self.addCleanup(setattr, _FakeQTimer, "run_callbacks", True)
        self.invoker = self.rpc._MainThreadInvoker()
        self.handlers = self.rpc._Handlers(self.invoker)

    def test_run_python_returns_the_result(self):
        result = self.handlers.run_python("6 * 7")
        self.assertEqual((result["ok"], result["result_repr"]), (True, "42"))

    def test_run_python_survives_sys_exit(self):
        result = self.handlers.run_python("import sys; sys.exit(2)")
        self.assertFalse(result["ok"])
        self.assertIn("SystemExit", result["error"])

    def test_gui_thread_that_never_answers_gives_an_error_result(self):
        _FakeQTimer.run_callbacks = False
        self.invoker._timeout = 0.05
        result = self.handlers.run_python("1")
        self.assertFalse(result["ok"])
        self.assertIn("TimeoutError", result["error"])
        with self.assertRaises(TimeoutError):
            self.handlers.ping()

    def test_base_exception_in_gui_call_does_not_escape(self):
        def interrupted():
            raise KeyboardInterrupt

        with self.assertRaises(RuntimeError) as cm:
            self.invoker.invoke(interrupted)
        self.assertIn("KeyboardInterrupt", str(cm.exception))

    def test_start_server_requires_the_token_file(self):
        with TempEnv():
            server = self.rpc.start_server(port=0)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            port = server.server_address[1]
            self.assertEqual(FreeCADRPCClient(port=port, timeout=5).ping()["version"], "1.0.2")
            with self.assertRaises(FreeCADConnectionError):
                FreeCADRPCClient(port=port, timeout=5, token="00" * 32).ping()
            with xmlrpc.client.ServerProxy(f"http://127.0.0.1:{port}/") as plain:
                with self.assertRaises(xmlrpc.client.ProtocolError):
                    plain.ping()


if __name__ == "__main__":
    unittest.main()
