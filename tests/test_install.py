import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from printbench.install import bin_dir, install_addon, mod_dir, setup, sync, write_stub
from tests.helpers import REPO, TempEnv

RESTART = "Restart FreeCAD to load the print-bench bridge."


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.env = TempEnv().__enter__()
        self.addCleanup(self.env.__exit__)

    def test_setup_then_sync(self):
        other = mod_dir() / "freecad_mcp"
        other.mkdir(parents=True)
        (other / "keep.txt").write_text("x")
        lines = setup(REPO, None, None)
        self.assertIn(RESTART, lines)
        bridge = mod_dir() / "printbench_bridge"
        self.assertEqual((bridge / "VERSION").read_text().strip(),
                         (REPO / "freecad_addon" / "VERSION").read_text().strip())
        self.assertTrue((bridge / "InitGui.py").exists())
        self.assertFalse((bridge / "__pycache__").exists())
        self.assertTrue((other / "keep.txt").exists())
        stub = bin_dir() / "printbench"
        self.assertTrue(os.access(stub, os.X_OK))
        cfg = Path(os.environ["PRINTBENCH_CONFIG_DIR"]) / "install.json"
        self.assertEqual(json.loads(cfg.read_text())["plugin_root"], str(REPO))
        self.assertEqual(sync(REPO), [])

    def test_stale_temp_removed_and_mod_clean(self):
        (mod_dir() / "freecad_mcp").mkdir(parents=True)
        setup(REPO, None, None)
        stale = [mod_dir() / ".printbench_bridge.new", mod_dir().parent / ".printbench_bridge.new"]
        for d in stale:
            d.mkdir()
            (d / "junk").write_text("x")
        self.assertEqual(sync(REPO), [])
        self.assertFalse(any(d.exists() for d in stale))
        (REPO_COPY := self.env.root / "repo2")
        shutil.copytree(REPO / "freecad_addon", REPO_COPY / "freecad_addon",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (REPO_COPY / "freecad_addon" / "VERSION").write_text("42\n")
        stale[0].mkdir()
        self.assertEqual(sync(REPO_COPY), [RESTART])
        self.assertFalse(any(d.exists() for d in stale))
        self.assertEqual(sorted(p.name for p in mod_dir().iterdir()),
                         ["freecad_mcp", "printbench_bridge"])

    def test_setup_updates_config(self):
        setup(REPO, "/tmp/pp", "/Apps/FC.app")
        from printbench.config import load_config
        cfg = load_config()
        self.assertEqual((cfg.projects_dir, cfg.freecad_app), ("/tmp/pp", "/Apps/FC.app"))

    def test_version_bump_recopies(self):
        root = self.env.root / "repo"
        shutil.copytree(REPO / "freecad_addon", root / "freecad_addon",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        setup(root, None, None)
        self.assertEqual(sync(root), [])
        (root / "freecad_addon" / "VERSION").write_text("99\n")
        self.assertEqual(sync(root), [RESTART])
        self.assertEqual((mod_dir() / "printbench_bridge" / "VERSION").read_text().strip(), "99")
        self.assertFalse(install_addon(root))

    def test_path_hint(self):
        saved = os.environ["PATH"]
        self.addCleanup(os.environ.__setitem__, "PATH", saved)
        os.environ["PATH"] = "/usr/bin"
        self.assertTrue(any("not on your PATH" in l for l in setup(REPO, None, None)))
        os.environ["PATH"] = str(bin_dir()) + os.pathsep + "/usr/bin"
        self.assertFalse(any("not on your PATH" in l for l in setup(REPO, None, None)))

    def test_stub_runs_version(self):
        write_stub(REPO)
        env = {**os.environ, "PRINTBENCH_PYTHON": __import__("sys").executable}
        r = subprocess.run([str(bin_dir() / "printbench"), "--version"],
                           env=env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "0.1.0"))

    def test_stub_missing_root(self):
        write_stub(self.env.root / "gone")
        r = subprocess.run([str(bin_dir() / "printbench"), "--version"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("print-bench moved; run /print-bench:setup or 'printbench setup' again",
                      r.stderr + r.stdout)

    def test_stub_and_launcher_with_non_ascii_paths(self):
        root = self.env.root / "\u017c\u00f3\u0142w plugin"
        for part in ("bin", "lib", "printbench", "freecad_addon"):
            shutil.copytree(REPO / part, root / part,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        app = self.env.root / "Aplikacje \u017c" / "FreeCAD.app"
        fake = app / "Contents" / "Resources" / "bin" / "python"
        fake.parent.mkdir(parents=True)
        marker = self.env.root / "fake-python-used"
        fake.write_text(f'#!/bin/sh\n: > "{marker}"\nexec "{sys.executable}" "$@"\n',
                        encoding="utf-8")
        fake.chmod(0o755)
        setup(root, None, str(app))
        env = {k: v for k, v in os.environ.items() if k != "PRINTBENCH_PYTHON"}
        r = subprocess.run([str(bin_dir() / "printbench"), "--version"],
                           env=env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, "0.1.0", ""))
        self.assertTrue(marker.exists(), "configured FreeCAD's python was not used")
        for name in ("install.json", "config.json"):
            text = (Path(os.environ["PRINTBENCH_CONFIG_DIR"]) / name).read_text(encoding="utf-8")
            self.assertNotIn("\\u", text)

    def test_setup_expands_freecad_app(self):
        setup(REPO, None, "~/Apps/FreeCAD.app")
        from printbench.config import load_config
        self.assertEqual(load_config().freecad_app,
                         os.path.expanduser("~/Apps/FreeCAD.app"))


if __name__ == "__main__":
    unittest.main()
