import os
import sys
import unittest

from freecad_mcp import headless


class FindTests(unittest.TestCase):
    def test_env_var_takes_precedence(self):
        os.environ["PRINTBENCH_FREECADCMD"] = "/custom/freecadcmd"
        self.addCleanup(os.environ.pop, "PRINTBENCH_FREECADCMD", None)
        self.assertEqual(headless.find_freecadcmd(), "/custom/freecadcmd")


class RunTests(unittest.TestCase):
    def test_missing_binary_returns_error_dict(self):
        result = headless.run_headless("print('hi')", freecadcmd="/nonexistent/freecadcmd")
        self.assertFalse(result["ok"])
        self.assertIn("freecadcmd", result["stderr"])

    def test_runs_script_and_captures_stdout(self):
        # Use the current Python as a stand-in for freecadcmd: it also takes a
        # script path and runs it, which is all run_headless needs to exercise.
        result = headless.run_headless("print('from-script')", freecadcmd=sys.executable)
        self.assertTrue(result["ok"])
        self.assertEqual(result["returncode"], 0)
        self.assertIn("from-script", result["stdout"])


if __name__ == "__main__":
    unittest.main()
