import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from printbench.catalog import add_own
from printbench.config import (DEFAULT_FREECAD_APP, DEFAULT_PROJECTS_DIR, Config, load_config,
                               save_config)
from tests.helpers import REPO, TempEnv, make_printer, run_cli


class ResetTests(unittest.TestCase):
    def setUp(self):
        self.env = TempEnv().__enter__()
        self.addCleanup(self.env.__exit__)
        self.config_dir = Path(os.environ["PRINTBENCH_CONFIG_DIR"])
        self.config = self.config_dir / "config.json"
        self.install = self.config_dir / "install.json"
        self.old_dir = str(self.env.projects_dir)

    def configure(self):
        save_config(Config(projects_dir=self.old_dir, freecad_app="/Apps/FC.app",
                           default_printer="A", agent_command="codex",
                           printers=[make_printer(name="A"), make_printer(name="B")]))
        self.install.write_text(json.dumps({"plugin_root": "/plugin", "mod_dir": "/old/Mod"}))

    def run_ok(self, *args):
        r = run_cli(*args)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout.splitlines()

    def test_no_options_shows_and_changes_nothing(self):
        self.configure()
        before = self.config.read_bytes(), self.install.read_bytes()
        self.assertEqual(self.run_ok("reset"), ["Printer: A (default)",
                                                "Printer: B",
                                                "FreeCAD location: /Apps/FC.app",
                                                f"Projects folder: {self.old_dir}"])
        self.assertEqual((self.config.read_bytes(), self.install.read_bytes()), before)

    def test_no_options_without_config(self):
        lines = self.run_ok("reset")
        self.assertIn("Printers: none", lines)
        self.assertIn(f"Projects folder: {DEFAULT_PROJECTS_DIR}", lines)
        self.assertFalse(self.config.exists())

    def test_each_printer_has_its_own_line(self):
        # A name can contain a comma; /print-bench:reset counts the printers by line.
        save_config(Config(default_printer="Voron 2.4, garage",
                           printers=[make_printer(name="Voron 2.4, garage")]))
        self.assertEqual([l for l in self.run_ok("reset") if l.startswith("Printer")],
                         ["Printer: Voron 2.4, garage (default)"])

    def test_shows_the_default_projects_dir_in_its_short_form(self):
        # The folder dialog saves an absolute path, also for the default folder.
        save_config(Config(projects_dir=os.path.expanduser(DEFAULT_PROJECTS_DIR)))
        self.assertIn(f"Projects folder: {DEFAULT_PROJECTS_DIR}", self.run_ok("reset"))

    def test_printers(self):
        self.configure()
        self.assertEqual(self.run_ok("reset", "--printers"), ["Removed printers: A, B"])
        self.assertEqual(load_config(), Config(projects_dir=self.old_dir, agent_command="codex",
                                               freecad_app="/Apps/FC.app"))
        self.assertIn("mod_dir", json.loads(self.install.read_text()))

    def test_printers_when_none(self):
        self.assertEqual(self.run_ok("reset", "--printers"), ["No printers to remove"])

    def test_freecad(self):
        self.configure()
        self.assertEqual(self.run_ok("reset", "--freecad"),
                         [f"FreeCAD location: {DEFAULT_FREECAD_APP} (was /Apps/FC.app)"])
        cfg = load_config()
        self.assertEqual(cfg.freecad_app, DEFAULT_FREECAD_APP)
        self.assertEqual((cfg.projects_dir, len(cfg.printers)), (self.old_dir, 2))
        # FreeCAD is asked for its Mod folder again; the stub still finds the plugin.
        self.assertEqual(json.loads(self.install.read_text()),
                         {"plugin_root": "/plugin", "previous_freecad_app": "/Apps/FC.app"})
        # A second reset keeps the last known location: it can be the launcher's only Python.
        self.run_ok("reset", "--freecad")
        self.assertEqual(json.loads(self.install.read_text())["previous_freecad_app"],
                         "/Apps/FC.app")

    def fake_freecad(self, folder):
        """A FreeCAD.app in `folder` whose Python runs printbench."""
        app = self.env.root / folder / "FreeCAD.app"
        self.script(app / "Contents" / "Resources" / "bin" / "python",
                    f'exec "{sys.executable}" "$@"')
        return str(app)

    def script(self, path, body):
        path.parent.mkdir(parents=True)
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)

    def run_without_other_python(self, *commands):
        """Run each command with a launcher that finds Python only in a configured FreeCAD."""
        repo = self.env.root / "repo"
        for part in ("bin", "lib", "printbench", "freecad_addon"):
            shutil.copytree(REPO / part, repo / part,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        # This machine can have FreeCAD in the default folder: the copy must not find it.
        for f in (repo / "lib" / "find-python.sh", repo / "printbench" / "config.py"):
            text = f.read_text(encoding="utf-8")
            self.assertEqual(text.count(DEFAULT_FREECAD_APP), 1)
            f.write_text(text.replace(DEFAULT_FREECAD_APP, "/nowhere/FreeCAD.app"),
                         encoding="utf-8")
        old = self.env.root / "oldbin" / "python3"
        self.script(old, "exit 1")
        env = {k: v for k, v in os.environ.items() if k != "PRINTBENCH_PYTHON"}
        env["PATH"] = f"{old.parent}:/usr/bin:/bin"
        for args in commands:
            r = subprocess.run([str(repo / "bin" / "printbench"), *args], env=env,
                               capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stderr), (0, ""), args)

    def test_cli_still_starts_when_the_old_freecad_has_the_only_python(self):
        app = self.fake_freecad("My Apps")
        save_config(Config(freecad_app=app))
        self.run_without_other_python(["reset", "--freecad"], ["reset"],
                                      ["setup", "--freecad-app", app])
        self.assertEqual(load_config().freecad_app, app)

    def test_cli_still_starts_after_a_reset_of_a_wrong_path(self):
        app = self.fake_freecad("My Apps")
        save_config(Config(freecad_app=app))
        self.run_without_other_python(["reset", "--freecad"],
                                      ["setup", "--freecad-app", "/typo/FreeCAD.app"],
                                      ["reset", "--freecad"],
                                      ["setup", "--freecad-app", app])
        self.assertEqual(load_config().freecad_app, app)

    def test_freecad_with_a_good_python_replaces_the_saved_one(self):
        new = self.fake_freecad("New")
        save_config(Config(freecad_app=new))
        self.install.write_text(json.dumps({"previous_freecad_app": "/Apps/FC.app"}))
        self.run_ok("reset", "--freecad")
        self.assertEqual(json.loads(self.install.read_text())["previous_freecad_app"], new)

    def test_projects_dir(self):
        self.configure()
        kept = self.env.projects_dir / "clip" / "a.txt"
        kept.parent.mkdir(parents=True)
        kept.write_text("x")
        self.assertEqual(self.run_ok("reset", "--projects-dir"),
                         [f"Projects folder: {DEFAULT_PROJECTS_DIR} (was {self.old_dir}). "
                          "Your projects are still in the old folder."])
        cfg = load_config()
        self.assertEqual(cfg.projects_dir, DEFAULT_PROJECTS_DIR)
        self.assertEqual((cfg.freecad_app, len(cfg.printers)), ("/Apps/FC.app", 2))
        self.assertTrue(kept.exists())

    def test_default_projects_dir_as_absolute_path_is_not_an_old_folder(self):
        # The folder dialog saves an absolute path, also for the default folder.
        save_config(Config(projects_dir=os.path.expanduser(DEFAULT_PROJECTS_DIR)))
        self.assertEqual(self.run_ok("reset", "--projects-dir"),
                         [f"Projects folder: {DEFAULT_PROJECTS_DIR}"])

    def test_parts_that_are_already_default(self):
        self.assertEqual(self.run_ok("reset", "--freecad", "--projects-dir"),
                         [f"FreeCAD location: {DEFAULT_FREECAD_APP}",
                          f"Projects folder: {DEFAULT_PROJECTS_DIR}"])
        self.assertFalse(self.install.exists())

    def test_all_parts_keep_agent_and_catalog(self):
        self.configure()
        add_own("Voron", "2.4 350", [350, 350, 340])
        catalog = self.config_dir / "catalog.json"
        before = catalog.read_bytes()
        self.run_ok("reset", "--printers", "--freecad", "--projects-dir")
        self.assertEqual(load_config(), Config(agent_command="codex"))
        self.assertEqual(catalog.read_bytes(), before)

    def test_broken_config(self):
        self.configure()
        self.config.write_text("{")
        for args in ((), ("--printers",), ("--freecad",)):
            r = run_cli("reset", *args)
            self.assertEqual(r.returncode, 1, args)
            self.assertTrue(r.stderr.startswith("error: Cannot read config"), r.stderr)
        self.assertEqual(self.config.read_text(), "{")
        self.assertIn("mod_dir", json.loads(self.install.read_text()))

    def test_remove_default_names_new_default(self):
        self.configure()
        self.assertEqual(self.run_ok("printer", "remove", "A"),
                         ["Removed printer A", "The default printer is now B"])
        self.assertEqual(load_config().default_printer, "B")

    def test_remove_other_printer_keeps_default(self):
        self.configure()
        self.assertEqual(self.run_ok("printer", "remove", "B"), ["Removed printer B"])
        # The last printer leaves no default to name.
        self.assertEqual(self.run_ok("printer", "remove", "A"), ["Removed printer A"])


if __name__ == "__main__":
    unittest.main()
