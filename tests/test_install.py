import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from printbench import __version__, install
from printbench.config import Config, save_config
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
        self.assertEqual((r.returncode, r.stdout.strip()), (0, __version__))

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
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, __version__, ""))
        self.assertTrue(marker.exists(), "configured FreeCAD's python was not used")
        for name in ("install.json", "config.json"):
            text = (Path(os.environ["PRINTBENCH_CONFIG_DIR"]) / name).read_text(encoding="utf-8")
            self.assertNotIn("\\u", text)

    def test_setup_expands_freecad_app(self):
        setup(REPO, None, "~/Apps/FreeCAD.app")
        from printbench.config import load_config
        self.assertEqual(load_config().freecad_app,
                         os.path.expanduser("~/Apps/FreeCAD.app"))


class ModDirTest(unittest.TestCase):
    """Where the bridge goes when PRINTBENCH_FREECAD_MOD is not set."""

    def setUp(self):
        self.env = TempEnv().__enter__()
        self.addCleanup(self.env.__exit__)
        root = self.env.root
        self.home = root / "home"
        self.home.mkdir()
        self.path_dir = root / "path"
        self.path_dir.mkdir()
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.home),
                                               "PATH": str(self.path_dir)})
        patcher.start()
        self.addCleanup(patcher.stop)
        del os.environ["PRINTBENCH_FREECAD_MOD"]
        self.data = install._freecad_data_dir()
        self.assertTrue(str(self.data).startswith(str(self.home)))
        self.app = root / "FreeCAD.app"
        save_config(Config(freecad_app=str(self.app)))
        self.calls = root / "calls"
        self.user_dir = root / "fc user \u017c" / "v9-9"

    def fake_freecadcmd(self, path, body=None):
        """A freecadcmd that runs python -c with a FreeCAD module answering
        getUserAppDataDir(), and counts its runs."""
        fake_mod = self.env.root / "fakefc"
        fake_mod.mkdir(exist_ok=True)
        (fake_mod / "FreeCAD.py").write_text(
            "print('FreeCAD 9.9 banner')\n"
            f"def getUserAppDataDir():\n    return {str(self.user_dir) + '/'!r}\n",
            encoding="utf-8")
        if body is None:
            body = f'PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="{fake_mod}" exec "{sys.executable}" "$@"'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'#!/bin/sh\necho x >> "{self.calls}"\n{body}\n', encoding="utf-8")
        path.chmod(0o755)

    def runs(self):
        return len(self.calls.read_text().splitlines()) if self.calls.exists() else 0

    def cached(self):
        f = Path(os.environ["PRINTBENCH_CONFIG_DIR"]) / "install.json"
        return json.loads(f.read_text(encoding="utf-8")).get("mod_dir") if f.exists() else None

    def test_env_override_wins(self):
        self.fake_freecadcmd(self.app / "Contents" / "Resources" / "bin" / "freecadcmd")
        os.environ["PRINTBENCH_FREECAD_MOD"] = str(self.env.root / "mine")
        self.assertEqual(mod_dir(), self.env.root / "mine")
        self.assertEqual(self.runs(), 0)

    def test_asks_freecad_in_app_bundle_and_caches(self):
        self.fake_freecadcmd(self.app / "Contents" / "Resources" / "bin" / "freecadcmd")
        (self.data / "v1-1").mkdir(parents=True)
        self.assertEqual(mod_dir(), self.user_dir / "Mod")
        self.assertEqual(self.cached(), str(self.user_dir / "Mod"))
        self.assertEqual(mod_dir(), self.user_dir / "Mod")
        self.assertEqual(self.runs(), 1)
        self.assertEqual(mod_dir(refresh=True), self.user_dir / "Mod")
        self.assertEqual(self.runs(), 2)

    def test_asks_freecadcmd_on_path(self):
        self.fake_freecadcmd(self.path_dir / "freecadcmd")
        self.assertEqual(mod_dir(), self.user_dir / "Mod")

    def test_failing_freecad_falls_back_to_newest_versioned_folder(self):
        self.fake_freecadcmd(self.path_dir / "freecadcmd", body="exit 1")
        for name in ("v0-21", "v1-9", "v1-10", "vlatest"):
            (self.data / name).mkdir(parents=True)
        (self.data / "v2-0").write_text("not a folder")
        self.assertEqual(mod_dir(), self.data / "v1-10" / "Mod")
        self.assertIsNone(self.cached())

    def test_slow_freecad_times_out(self):
        self.fake_freecadcmd(self.path_dir / "freecadcmd", body="exec sleep 5")
        with mock.patch.object(install, "_ASK_TIMEOUT", 0.3):
            self.assertEqual(mod_dir(), self.data / "Mod")

    def test_no_freecad_no_versioned_folder_uses_legacy(self):
        self.assertEqual(mod_dir(), self.data / "Mod")

    def test_newer_versioned_folder_outdates_cache(self):
        self.user_dir = self.data / "v1-1"
        self.user_dir.mkdir(parents=True)
        self.fake_freecadcmd(self.path_dir / "freecadcmd")
        self.assertEqual(mod_dir(), self.data / "v1-1" / "Mod")
        self.assertEqual(mod_dir(), self.data / "v1-1" / "Mod")
        self.assertEqual(self.runs(), 1)
        self.user_dir = self.data / "v1-2"
        self.user_dir.mkdir()
        self.fake_freecadcmd(self.path_dir / "freecadcmd")
        self.assertEqual(mod_dir(), self.data / "v1-2" / "Mod")
        self.assertEqual(self.runs(), 2)

    def test_setup_installs_into_freecads_dir_and_sync_uses_cache(self):
        self.fake_freecadcmd(self.app / "Contents" / "Resources" / "bin" / "freecadcmd")
        self.assertIn(RESTART, setup(REPO, None, None))
        self.assertTrue((self.user_dir / "Mod" / "printbench_bridge" / "InitGui.py").exists())
        self.assertEqual(self.runs(), 1)
        stale = self.user_dir / ".printbench_bridge.new"
        stale.mkdir()
        self.assertEqual(sync(REPO), [])
        self.assertFalse(stale.exists())
        self.assertEqual(self.runs(), 1)
        self.assertEqual(json.loads((Path(os.environ["PRINTBENCH_CONFIG_DIR"]) / "install.json")
                                    .read_text(encoding="utf-8"))["plugin_root"], str(REPO))
        setup(REPO, None, None)
        self.assertEqual(self.runs(), 2)


if __name__ == "__main__":
    unittest.main()
