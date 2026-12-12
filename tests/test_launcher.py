import os
import unittest

from tests.helpers import REPO, TempEnv, run_cli


class LauncherTests(unittest.TestCase):
    def test_version(self):
        self.assertEqual(run_cli("--version").stdout.strip(), "0.1.0")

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
            self.assertEqual(r.stdout.strip(), "0.1.0", r.stderr)

    def test_modules_in_cwd_are_not_imported(self):
        with TempEnv() as env:
            (env.root / "json.py").write_text("raise SystemExit('cwd json.py was imported')\n")
            (env.root / "argparse.py").write_text("raise SystemExit('cwd argparse.py was imported')\n")
            r = run_cli("--version", cwd=env.root)
            self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, "0.1.0", ""))


if __name__ == "__main__":
    unittest.main()
