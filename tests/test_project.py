import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from printbench.config import load_config
from printbench.errors import PrintbenchError
from printbench.gitops import Git
from printbench.project import add_model, create_project, find_project, open_project
from tests.helpers import TempEnv, make_legacy, make_printer, run_cli, write_config

_ENV_CLEAR = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
              "GIT_COMMITTER_EMAIL", "EMAIL")


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)


class ProjectTest(unittest.TestCase):
    def setUp(self):
        self.env = TempEnv().__enter__()
        self.addCleanup(self.env.__exit__)
        self.cfg = write_config(self.env, [make_printer()])
        self.cfg = load_config()

    def make(self, name="Paper Towel Stand"):
        return create_project(self.cfg, name, None)

    def test_create_writes_scaffold_and_commits_on_main(self):
        p = self.make()
        self.assertEqual(p.root, self.env.projects_dir / "paper-towel-stand")
        for f in ("AGENTS.md", "CLAUDE.md", "README.md", ".gitattributes", ".gitignore",
                  ".printbench/project.json", "in/.gitkeep", "src/.gitkeep", "out/.gitkeep"):
            self.assertTrue((p.root / f).exists(), f)
        self.assertEqual((p.root / "CLAUDE.md").read_text(), "@AGENTS.md\n")
        self.assertEqual(git(p.root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "main")
        self.assertEqual(git(p.root, "log", "-1", "--format=%s").stdout.strip(),
                         "Create project Paper Towel Stand")
        self.assertEqual(git(p.root, "tag").stdout.strip(), "")
        self.assertEqual(git(p.root, "status", "--porcelain").stdout.strip(), "")
        self.assertEqual(open_project(p.root).meta.name, "Paper Towel Stand")
        self.assertEqual(open_project(p.root).meta.format, 2)

    def test_readme_only_says_what_the_project_is(self):
        self.assertEqual((self.make().root / "README.md").read_text(),
                         "# Paper Towel Stand\n\n3D-printable models designed in FreeCAD.\n")

    def test_create_refuses_existing_folder(self):
        target = self.env.projects_dir / "paper-towel-stand"
        target.mkdir(parents=True)
        (target / "keep.txt").write_text("x")
        with self.assertRaises(PrintbenchError) as cm:
            self.make()
        self.assertIn("Project folder already exists", str(cm.exception))
        self.assertEqual([c.name for c in target.iterdir()], ["keep.txt"])

    def test_create_keeps_folder_made_by_a_racing_process(self):
        target = self.env.projects_dir / "paper-towel-stand"
        real_mkdir = Path.mkdir

        def racing_mkdir(path, *args, **kwargs):
            if path == target:  # another process wins between the check and our mkdir
                real_mkdir(path)
                (path / "theirs.txt").write_text("x")
            return real_mkdir(path, *args, **kwargs)

        with mock.patch.object(Path, "mkdir", racing_mkdir):
            with self.assertRaises(PrintbenchError) as cm:
                self.make()
        self.assertIn("Project folder already exists", str(cm.exception))
        self.assertEqual([c.name for c in target.iterdir()], ["theirs.txt"])

    def test_create_without_git_identity(self):
        keys = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM", "HOME") + _ENV_CLEAR
        saved = {k: os.environ.get(k) for k in keys}
        try:
            with tempfile.TemporaryDirectory() as home:
                for k in _ENV_CLEAR:
                    os.environ.pop(k, None)
                os.environ.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
                                  GIT_CONFIG_NOSYSTEM="1", HOME=home)
                p = self.make()
                out = git(p.root, "log", "-1", "--format=%an <%ae>").stdout.strip()
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertEqual(out, "printbench <printbench@localhost>")

    def test_gitignore_ignores_backups(self):
        p = self.make()
        for f in ("m/m.FCBak", "m/m.FCStd1", ".DS_Store", ".claude/settings.local.json"):
            # -v names the rule's source: the project's own .gitignore, not a global one.
            r = git(p.root, "check-ignore", "-v", f)
            self.assertEqual(r.returncode, 0, f)
            self.assertTrue(r.stdout.startswith(".gitignore:"), r.stdout)

    def test_add_model_creates_folder_and_meta(self):
        p = self.make()
        m = add_model(p, "Vertical Holder", "TPU")
        self.assertEqual((m.name, m.folder, m.filament), ("Vertical Holder", "vertical-holder", "TPU"))
        self.assertTrue((p.root / "src/vertical-holder").is_dir())
        self.assertTrue((p.root / "out/vertical-holder").is_dir())
        self.assertFalse((p.root / "vertical-holder").exists())
        again = open_project(p.root)
        self.assertEqual(again.model("Vertical Holder").folder, "vertical-holder")
        self.assertEqual(again.model("vertical-holder").filament, "TPU")
        self.assertIsNone(again.model("nope"))

    def test_add_model_in_a_legacy_project_makes_one_folder(self):
        p = self.make()
        make_legacy(p)
        add_model(open_project(p.root), "Base", "PLA")
        self.assertTrue((p.root / "base").is_dir())
        self.assertFalse((p.root / "src").exists())
        self.assertFalse((p.root / "out").exists())

    def test_add_model_rejects_duplicate(self):
        p = self.make()
        add_model(p, "Base", "PLA")
        with self.assertRaises(PrintbenchError) as cm:
            add_model(p, "base", "PLA")
        self.assertIn("Model already exists", str(cm.exception))

    def test_add_model_rejects_unsupported_filament(self):
        p = self.make()
        with self.assertRaises(PrintbenchError) as cm:
            add_model(p, "Base", "PETG")
        self.assertEqual(str(cm.exception), "Filament PETG not supported by Test MK4")

    def test_find_project_walks_up(self):
        p = self.make()
        add_model(p, "Vertical", "PLA")
        found = find_project(p.root / "src/vertical")
        self.assertEqual(found.root.resolve(), p.root.resolve())
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(find_project(Path(d)))

    def test_cli_new_and_model_add(self):
        r = run_cli("new", "Cable Clip")
        self.assertEqual(r.returncode, 0, r.stderr)
        path = self.env.projects_dir / "cable-clip"
        self.assertEqual(r.stdout.strip(), str(path))
        r = run_cli("model", "add", "Clip", cwd=path)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((path / "src/clip").is_dir())
        self.assertEqual(r.stdout.strip(), f"Added model Clip in {(path / 'src/clip').resolve()}")

    def test_cli_model_add_outside_project(self):
        with tempfile.TemporaryDirectory() as d:
            r = run_cli("model", "add", "x", cwd=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Not inside a print-bench project", r.stderr)

    def test_cli_new_without_printers(self):
        write_config(self.env, [])
        r = run_cli("new", "Thing")
        self.assertEqual(r.returncode, 1)
        self.assertIn("No printers configured. Run: printbench printer add", r.stderr)


class GitTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.g = Git(self.root)
        self.g.init_main()

    def test_commit_branches_tags_show(self):
        self.assertFalse(self.g.commit_all("nothing"))
        (self.root / "a.txt").write_bytes(b"one\x00two")
        self.assertTrue(self.g.has_changes())
        self.assertTrue(self.g.commit_all("first"))
        self.assertFalse(self.g.has_changes())
        self.assertEqual(self.g.current_branch(), "main")
        self.assertIsNone(self.g.wip_branch())
        self.g.run("checkout", "-b", "wip/123")
        self.assertEqual(self.g.wip_branch(), "wip/123")
        self.assertEqual(self.g.tags(), [])
        self.g.run("tag", "-a", "1.0.0", "-m", "v")
        self.assertEqual(self.g.tags(), ["1.0.0"])
        self.assertEqual(self.g.show("HEAD:a.txt"), b"one\x00two")

    def test_failure_raises(self):
        with self.assertRaises(PrintbenchError) as cm:
            self.g.run("rev-parse", "nope-ref")
        self.assertTrue(str(cm.exception).startswith("git rev-parse nope-ref: "))
        self.assertEqual(self.g.run("cat-file", "-p", "nope-ref", check=False), "")


if __name__ == "__main__":
    unittest.main()
