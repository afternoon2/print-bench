import os
import queue
import unittest
from unittest import mock

import printbench_core as core  # flat addon module; tests/mcp/__init__.py puts freecad_addon on sys.path


class PythonRunnerTests(unittest.TestCase):
    def test_captures_stdout(self):
        result = core.PythonRunner().run("print('hi there')")
        self.assertTrue(result["ok"])
        self.assertIn("hi there", result["stdout"])

    def test_returns_repr_of_last_expression(self):
        result = core.PythonRunner().run("x = 20\nx + 22")
        self.assertTrue(result["ok"])
        self.assertEqual(result["result_repr"], "42")

    def test_statement_only_has_empty_result_repr(self):
        result = core.PythonRunner().run("y = 5")
        self.assertTrue(result["ok"])
        self.assertEqual(result["result_repr"], "")

    def test_namespace_persists_between_runs(self):
        runner = core.PythonRunner()
        runner.run("counter = 1")
        result = runner.run("counter + 1")
        self.assertEqual(result["result_repr"], "2")

    def test_seeded_namespace_is_available(self):
        runner = core.PythonRunner(namespace={"MAGIC": 99})
        self.assertEqual(runner.run("MAGIC")["result_repr"], "99")

    def test_error_is_captured_not_raised(self):
        result = core.PythonRunner().run("undefined_name")
        self.assertFalse(result["ok"])
        self.assertIn("NameError", result["error"])
        self.assertIn("Traceback", result["traceback"])

    def test_system_exit_and_keyboard_interrupt_are_captured(self):
        runner = core.PythonRunner()
        for code, name in (("raise SystemExit(3)", "SystemExit"),
                           ("import sys; sys.exit('bye')", "SystemExit"),
                           ("raise KeyboardInterrupt", "KeyboardInterrupt")):
            with self.subTest(code=code):
                result = runner.run(code)
                self.assertFalse(result["ok"])
                self.assertTrue(result["error"].startswith(name), result["error"])
        self.assertEqual(runner.run("1 + 1")["result_repr"], "2")


class MainThreadCallTests(unittest.TestCase):
    """capture runs on the GUI thread; wait_for runs on the RPC server thread."""

    def test_value_is_returned(self):
        box = queue.Queue(maxsize=1)
        core.capture(lambda: 42, box)
        self.assertEqual(core.wait_for(box, 1), 42)

    def test_exception_is_reraised(self):
        box = queue.Queue(maxsize=1)
        core.capture(lambda: {}["missing"], box)
        with self.assertRaises(KeyError):
            core.wait_for(box, 1)

    def test_base_exceptions_become_runtime_errors(self):
        def leave():
            raise SystemExit(3)

        def interrupt():
            raise KeyboardInterrupt

        for func, name in ((leave, "SystemExit"), (interrupt, "KeyboardInterrupt")):
            with self.subTest(name=name):
                box = queue.Queue(maxsize=1)
                core.capture(func, box)  # must not raise out of the GUI-thread callback
                with self.assertRaises(RuntimeError) as cm:
                    core.wait_for(box, 1)
                self.assertIn(name, str(cm.exception))

    def test_no_result_times_out(self):
        with self.assertRaises(TimeoutError) as cm:
            core.wait_for(queue.Queue(maxsize=1), 0.05)
        self.assertIn("still be busy", str(cm.exception))

    def test_result_timeout_follows_printbench_timeout(self):
        for value, expected in ((None, 65.0), ("10", 15.0), ("2.5", 7.5), ("junk", 65.0),
                                ("0", 65.0), ("inf", 65.0), ("nan", 65.0)):
            with self.subTest(value=value):
                env = {} if value is None else {"PRINTBENCH_TIMEOUT": value}
                with mock.patch.dict(os.environ, env, clear=False):
                    if value is None:
                        os.environ.pop("PRINTBENCH_TIMEOUT", None)
                    self.assertEqual(core.result_timeout(), expected)


if __name__ == "__main__":
    unittest.main()
