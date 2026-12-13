import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from printbench import cli, freecad_find
from printbench.config import load_config, save_config
from printbench.freecad_find import find_freecad
from tests.helpers import TempEnv


class FindFreecadTests(unittest.TestCase):
    def setUp(self):
        self.env = TempEnv().__enter__()
        self.addCleanup(self.env.__exit__, None, None, None)
        self.empty_path = self.env.root / "path"
        self.empty_path.mkdir()
        patcher = mock.patch.dict(os.environ, {"PATH": str(self.empty_path)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self._configure(str(self.env.root / "missing.app"))

    def _configure(self, app):
        cfg = load_config()
        cfg.freecad_app = app
        save_config(cfg)

    def _app(self, name="FreeCAD.app", parent=None):
        p = (parent or self.env.root) / name
        p.mkdir()
        return p

    def test_configured_app(self):
        app = self._app()
        self._configure(str(app))
        self.assertEqual(find_freecad(standard=[]), app)

    def test_configured_path_with_tilde(self):
        home = self.env.root / "home"
        home.mkdir()
        app = self._app("X.app", home)
        self._configure("~/X.app")
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            self.assertEqual(find_freecad(standard=[]), app)

    def test_standard_location(self):
        app = self._app()
        self.assertEqual(find_freecad(standard=[self.env.root / "nope.app", app]), app)

    def test_renamed_app(self):
        self._app("FreeCAD 1.0.app")
        newest = self._app("FreeCAD 1.1.app")
        pattern = str(self.env.root / "FreeCAD*.app")
        self.assertEqual(find_freecad(standard=[pattern]), newest)

    def test_newest_version_by_number(self):
        self._app("FreeCAD 1.9.app")
        self._app("FreeCAD_1.0.app")
        newest = self._app("FreeCAD 1.10.app")
        pattern = str(self.env.root / "FreeCAD*.app")
        self.assertEqual(find_freecad(standard=[pattern]), newest)

    def test_home_with_glob_characters(self):
        home = self.env.root / "a[1]"
        home.mkdir()
        apps = home / "Applications"
        apps.mkdir()
        app = self._app("FreeCAD.app", apps)
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            self.assertEqual(find_freecad(standard=["~/Applications/FreeCAD.app"]), app)
            self.assertEqual(find_freecad(standard=["~/Applications/FreeCAD*.app"]), app)

    def test_on_path(self):
        exe = self.empty_path / "freecadcmd"
        exe.write_text("#!/bin/sh\n")
        exe.chmod(0o755)
        self.assertEqual(find_freecad(standard=[]), exe)

    def test_not_found(self):
        self.assertIsNone(find_freecad(standard=[]))

    def _cli(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main(["find-freecad"])
        return rc, out.getvalue()

    def test_cli_lines(self):
        app = self._app()
        with mock.patch.object(freecad_find, "STANDARD_APPS", [app]):
            self.assertEqual(self._cli(), (0, f"FreeCAD found in {app}\n"))
        with mock.patch.object(freecad_find, "STANDARD_APPS", []):
            self.assertEqual(self._cli(), (1, "FreeCAD not found, please install it\n"))


if __name__ == "__main__":
    unittest.main()
