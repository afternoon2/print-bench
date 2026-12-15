import os
import shutil
import stat
import subprocess
import unittest
from pathlib import Path

from printbench.config import load_config
from printbench.errors import PrintbenchError
from printbench.history import list_projects, list_versions, open_in_slicer
from printbench.project import add_model, create_project
from printbench.versions import Version
from printbench.work import commit_turn, save_version
from tests.helpers import make_legacy, run_cli
from tests.test_work import ProjectTestCase, git


class HistoryTest(ProjectTestCase):
    def write_model(self, name, content):
        if not self.p.model(name):
            add_model(self.p, name, "PLA")
        folder = self.p.model(name).folder
        (self.p.root / "out" / folder / f"{folder}.3mf").write_bytes(content)

    def two_versions(self):
        self.write_model("Vertical", b"v1")
        save_version(self.p, None, "first")
        self.write_model("Horizontal", b"h2")
        save_version(self.p, None, None)

    def test_versions_newest_first_with_added(self):
        self.two_versions()
        infos = list_versions(self.p)
        self.assertEqual([i.version for i in infos], [Version(2, 0, 0), Version(1, 0, 0)])
        self.assertEqual(infos[0].added, ["horizontal"])
        self.assertEqual(infos[1].added, ["vertical"])
        self.assertEqual(infos[0].models, ["vertical", "horizontal"])
        self.assertEqual(infos[1].note, "first")
        self.assertIsNone(infos[0].note)
        self.assertRegex(infos[0].date, r"^\d{4}-\d{2}-\d{2}$")

    def test_non_version_tags_ignored(self):
        self.two_versions()
        git(self.p.root, "tag", "backup-1")
        self.assertEqual(len(list_versions(self.p)), 2)

    def test_open_in_slicer_extracts_old_version(self):
        self.two_versions()
        self.write_model("Vertical", b"changed")
        commit_turn(self.p, "edit")
        out = self.env.root / "copied.3mf"
        script = self.env.root / "opener.sh"
        script.write_text(f'#!/bin/sh\ncp "$1" "{out}"\n')
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        os.environ["PRINTBENCH_OPEN_CMD"] = str(script)
        self.addCleanup(os.environ.pop, "PRINTBENCH_OPEN_CMD", None)
        path = open_in_slicer(self.p, "vertical", Version(1, 0, 0))
        self.assertEqual(out.read_bytes(), b"v1")
        self.assertEqual(path.read_bytes(), b"v1")
        self.assertEqual(git(self.p.root, "status", "--porcelain"), "")
        open_in_slicer(self.p, "vertical", None)
        self.assertEqual(out.read_bytes(), b"changed")

    def test_open_in_slicer_legacy_layout(self):
        make_legacy(self.p)
        add_model(self.p, "Vertical", "PLA")
        mf = self.p.root / "vertical/vertical.3mf"
        mf.write_bytes(b"v1")
        save_version(self.p, None, None)
        os.environ["PRINTBENCH_OPEN_CMD"] = "true"
        self.addCleanup(os.environ.pop, "PRINTBENCH_OPEN_CMD", None)
        self.assertEqual(open_in_slicer(self.p, "vertical", None), mf)
        # The version's own layout counts, not the project's current one.
        self.p.meta.format = 2
        self.assertEqual(open_in_slicer(self.p, "vertical", Version(1, 0, 0)).read_bytes(), b"v1")

    def test_open_in_slicer_missing_file(self):
        self.two_versions()
        os.environ["PRINTBENCH_OPEN_CMD"] = "true"
        self.addCleanup(os.environ.pop, "PRINTBENCH_OPEN_CMD", None)
        with self.assertRaisesRegex(PrintbenchError, "No .3mf for horizontal in 1.0.0"):
            open_in_slicer(self.p, "horizontal", Version(1, 0, 0))
        (self.p.root / "out/horizontal/horizontal.3mf").unlink()
        with self.assertRaisesRegex(PrintbenchError, "No .3mf for horizontal in working copy"):
            open_in_slicer(self.p, "horizontal", None)

    def test_open_in_slicer_failing_opener(self):
        self.two_versions()
        os.environ["PRINTBENCH_OPEN_CMD"] = "false"
        self.addCleanup(os.environ.pop, "PRINTBENCH_OPEN_CMD", None)
        with self.assertRaisesRegex(PrintbenchError, "Could not open"):
            open_in_slicer(self.p, "vertical", None)

    def test_cli_versions_and_open(self):
        self.two_versions()
        out = run_cli("versions", cwd=self.p.root).stdout
        self.assertIn("2.0.0", out)
        self.assertIn("added horizontal", out)
        self.assertIn("— first", out)
        r = run_cli("open-in-slicer", "nope", cwd=self.p.root)
        self.assertEqual(r.returncode, 1)


class ProjectListTest(ProjectTestCase):
    def test_list_projects_shows_wip_and_versions(self):
        cfg = load_config()
        other = create_project(cfg, "Alpha", None)
        add_model(other, "Box", "PLA")
        (other.root / "out/box/box.3mf").write_bytes(b"x")
        save_version(other, None, None)
        add_model(self.p, "Vertical", "PLA")
        commit_turn(self.p, "start")
        (self.env.projects_dir / "plain").mkdir()
        got = list_projects(cfg)
        self.assertEqual([s.name for s in got], ["Alpha", "Stand"])
        self.assertEqual(got[0].latest, Version(1, 0, 0))
        self.assertEqual(got[0].models, ["box"])
        self.assertFalse(got[0].wip)
        self.assertIsNone(got[1].latest)
        self.assertTrue(got[1].wip)

    def broken_projects(self):
        bad_json = self.env.projects_dir / "bad-json" / ".printbench"
        bad_json.mkdir(parents=True)
        (bad_json / "project.json").write_text("{not json")
        wrong_shape = self.env.projects_dir / "wrong-shape" / ".printbench"
        wrong_shape.mkdir(parents=True)
        (wrong_shape / "project.json").write_text("[]")
        no_git = create_project(load_config(), "No Git", None)
        shutil.rmtree(no_git.root / ".git")

    def test_list_projects_reports_broken_projects(self):
        self.broken_projects()
        got = list_projects(load_config())
        by_name = {s.name: s for s in got}
        self.assertEqual(set(by_name), {"Stand", "bad-json", "wrong-shape", "no-git"})
        self.assertIsNone(by_name["Stand"].error)
        self.assertIn("Cannot read project", by_name["bad-json"].error)
        self.assertIn("Cannot read project", by_name["wrong-shape"].error)
        self.assertTrue(by_name["no-git"].error.startswith("git "), by_name["no-git"].error)

    def test_cli_list_shows_broken_projects(self):
        self.broken_projects()
        r = run_cli("list", cwd=self.env.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertTrue(any(line.startswith("Stand") for line in lines), r.stdout)
        for folder in ("bad-json", "wrong-shape", "no-git"):
            self.assertTrue(any(line.startswith(f"{folder}  (unreadable: ") for line in lines),
                            r.stdout)

    def test_missing_projects_dir(self):
        cfg = load_config()
        cfg.projects_dir = str(self.env.root / "nowhere")
        self.assertEqual(list_projects(cfg), [])

    def test_cli_list(self):
        commit_turn(self.p, "x")
        add_model(self.p, "Vertical", "PLA")
        commit_turn(self.p, "start")
        r = run_cli("list", cwd=self.env.root)
        self.assertIn("Stand", r.stdout)
        self.assertIn("● work in progress", r.stdout)
        self.assertIn("—", r.stdout)

    def test_cli_list_empty(self):
        shutil.rmtree(self.p.root)
        r = run_cli("list", cwd=self.env.root)
        self.assertIn("No projects yet in", r.stdout)


if __name__ == "__main__":
    unittest.main()
