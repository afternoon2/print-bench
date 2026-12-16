import json
import os
import subprocess
import sys
import unittest

from printbench import __version__
from tests.helpers import REPO, TempEnv, run_cli

_DEFAULT_APP = "/Applications/FreeCAD.app"
_OLD_PYTHON = """#!/bin/sh
# Stands in for Python 3.10: too old for the version probe, and has no -P.
case "$1" in
    -c) exit 1 ;;
    -P) echo "Unknown option: -P" >&2; exit 2 ;;
esac
exit 2
"""


class LauncherTests(unittest.TestCase):
    def test_version(self):
        self.assertEqual(run_cli("--version").stdout.strip(), __version__)

    def test_printer_add_list(self):
        with TempEnv():
            r = run_cli("printer", "add", "MK4", "--volume", "250", "210", "220",
                        "--filaments", "PLA,PETG")
            self.assertEqual(r.returncode, 0, r.stderr)
            out = run_cli("printer", "list").stdout
            self.assertIn("MK4", out)
            self.assertIn("PLA, PETG", out)
            self.assertIn("(default)", out)

    def test_bad_filament(self):
        with TempEnv():
            r = run_cli("printer", "add", "MK4", "--volume", "1", "1", "1",
                        "--filaments", "WOOD")
            self.assertEqual(r.returncode, 1)
            self.assertEqual(len(r.stderr.strip().splitlines()), 1)

    def test_remove(self):
        with TempEnv():
            run_cli("printer", "add", "MK4", "--volume", "1", "1", "1")
            self.assertEqual(run_cli("printer", "remove", "MK4").returncode, 0)
            self.assertNotIn("MK4", run_cli("printer", "list").stdout)

    def test_symlink_launch(self):
        with TempEnv() as env:
            env.root.mkdir(exist_ok=True)
            link = env.root / "pb"
            os.symlink(REPO / "bin" / "printbench", link)
            import subprocess, sys
            r = subprocess.run([str(link), "--version"], capture_output=True, text=True,
                               env={**os.environ, "PRINTBENCH_PYTHON": sys.executable})
            self.assertEqual(r.stdout.strip(), __version__, r.stderr)

    def test_modules_in_cwd_are_not_imported(self):
        with TempEnv() as env:
            (env.root / "json.py").write_text("raise SystemExit('cwd json.py was imported')\n")
            (env.root / "argparse.py").write_text("raise SystemExit('cwd argparse.py was imported')\n")
            r = run_cli("--version", cwd=env.root)
            self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, __version__, ""))


class FindPythonTests(unittest.TestCase):
    """Every candidate must pass the Python 3.11 probe (the launchers use -P)."""

    def setUp(self):
        self.env = TempEnv().__enter__()
        self.addCleanup(self.env.__exit__)
        self.root = self.env.root
        self.fakebin = self.root / "fakebin"
        self.fakebin.mkdir(parents=True)

    def fake(self, path, new):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n' if new else _OLD_PYTHON)
        path.chmod(0o755)
        return str(path)

    def app(self, name, new):
        app = self.root / name
        self.fake(app / "Contents" / "Resources" / "bin" / "python", new)
        return app

    def configure(self, app):
        cfg = self.root / "config"
        cfg.mkdir(exist_ok=True)
        (cfg / "config.json").write_text(json.dumps({"freecad_app": str(app)}))

    def find(self, pb_python=None, default_app=None):
        """Run find_python from a copy whose default FreeCAD path points at default_app."""
        text = (REPO / "lib" / "find-python.sh").read_text(encoding="utf-8")
        self.assertEqual(text.count(_DEFAULT_APP), 1)
        script = self.root / "find-python.sh"
        script.write_text(text.replace(_DEFAULT_APP, str(default_app or self.root / "none")))
        env = {k: v for k, v in os.environ.items() if k != "PRINTBENCH_PYTHON"}
        env["PATH"] = f"{self.fakebin}:/usr/bin:/bin"
        if pb_python:
            env["PRINTBENCH_PYTHON"] = pb_python
        return subprocess.run(["sh", "-c", '. "$1" && find_python', "sh", str(script)],
                              env=env, capture_output=True, text=True)

    def test_good_override_wins(self):
        good = self.fake(self.root / "good-python", True)
        self.configure(self.app("Configured.app", True))
        r = self.find(pb_python=good)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, good))

    def test_old_override_is_skipped(self):
        old = self.fake(self.root / "old-python", False)
        app = self.app("Configured.app", True)
        self.configure(app)
        r = self.find(pb_python=old)
        self.assertEqual((r.returncode, r.stdout.strip()),
                         (0, str(app / "Contents" / "Resources" / "bin" / "python")))

    def test_old_freecad_pythons_are_skipped(self):
        self.configure(self.app("Configured.app", False))
        python3 = self.fake(self.fakebin / "python3", True)
        r = self.find(default_app=self.app("Default.app", False))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, python3))

    def test_old_configured_freecad_falls_back_to_default_app(self):
        self.configure(self.app("Configured.app", False))
        default = self.app("Default.app", True)
        r = self.find(default_app=default)
        self.assertEqual((r.returncode, r.stdout.strip()),
                         (0, str(default / "Contents" / "Resources" / "bin" / "python")))

    def test_nothing_new_enough(self):
        self.configure(self.app("Configured.app", False))
        self.fake(self.fakebin / "python3", False)
        r = self.find(pb_python=self.fake(self.root / "old-python", False),
                      default_app=self.app("Default.app", False))
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("Python 3.11", r.stderr)

    def test_launchers_skip_an_old_override(self):
        self.configure(self.app("Configured.app", True))
        env = {**os.environ, "PRINTBENCH_PYTHON": self.fake(self.root / "old-python", False)}
        r = subprocess.run([str(REPO / "bin" / "printbench"), "--version"],
                           env=env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, __version__, ""))
        r = subprocess.run([str(REPO / "mcp" / "run")], env=env, capture_output=True, text=True,
                           input='{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["result"]["serverInfo"]["name"], "printbench-freecad")


if __name__ == "__main__":
    unittest.main()
