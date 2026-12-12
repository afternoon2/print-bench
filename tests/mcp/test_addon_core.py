import unittest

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


if __name__ == "__main__":
    unittest.main()
