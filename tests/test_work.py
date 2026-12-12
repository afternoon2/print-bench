import re
import subprocess
import unittest
from pathlib import Path

from printbench.config import load_config
from printbench.project import add_model, create_project
from printbench.work import commit_turn, status, turn_message
from tests.helpers import TempEnv, make_printer, run_cli, write_config


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True).stdout.strip()


class WorkTest(unittest.TestCase):
    def setUp(self):
        self.env = TempEnv().__enter__()
        self.addCleanup(self.env.__exit__)
        write_config(self.env, [make_printer()])
        self.p = create_project(load_config(), "Stand", None)

    def change(self, content=b"solid"):
        add_model(self.p, "Vertical", "PLA") if not self.p.model("vertical") else None
        (self.p.root / "vertical").mkdir(exist_ok=True)
        (self.p.root / "vertical" / "vertical.stl").write_bytes(content)

    def test_first_change_starts_wip(self):
        main_before = git(self.p.root, "rev-parse", "main")
        self.change()
        self.assertTrue(commit_turn(self.p, "make the base 5 mm wider\nmore"))
        self.assertRegex(git(self.p.root, "rev-parse", "--abbrev-ref", "HEAD"), r"^wip/\d+(-\d+)?$")
        self.assertEqual(git(self.p.root, "log", "-1", "--format=%s"), "make the base 5 mm wider")
        self.assertEqual(git(self.p.root, "rev-parse", "main"), main_before)

    def test_no_change_no_commit_no_branch(self):
        self.assertFalse(commit_turn(self.p, "x"))
        self.assertEqual(git(self.p.root, "rev-parse", "--abbrev-ref", "HEAD"), "main")
        self.assertEqual(git(self.p.root, "branch", "--list", "wip/*"), "")

    def test_message_truncated_on_char_boundary(self):
        self.assertLessEqual(len(turn_message("ś" * 100, [])), 72)

    def test_fallback_message_lists_files(self):
        self.change()
        commit_turn(self.p, None)
        msg = git(self.p.root, "log", "-1", "--format=%s")
        self.assertEqual(msg, "Turn: .printbench/project.json, vertical/vertical.stl")
        self.assertEqual(turn_message(None, ["vertical/vertical.stl"]), "Turn: vertical/vertical.stl")

    def test_second_turn_stays_on_same_wip(self):
        self.change()
        commit_turn(self.p, "one")
        branch = git(self.p.root, "rev-parse", "--abbrev-ref", "HEAD")
        self.change(b"solid2")
        self.assertTrue(commit_turn(self.p, "two"))
        self.assertEqual(git(self.p.root, "rev-parse", "--abbrev-ref", "HEAD"), branch)
        self.assertEqual(git(self.p.root, "branch", "--list", "wip/*").count("wip/"), 1)

    def test_status_counts_turns_and_models(self):
        self.assertIsNone(status(self.p).wip)
        self.change()
        commit_turn(self.p, "one")
        self.change(b"solid2")
        commit_turn(self.p, "two")
        st = status(self.p)
        self.assertEqual(st.turns, 2)
        self.assertEqual(st.changed_models, ["vertical"])
        self.assertEqual(str(st.suggested), "1.0.0")
        self.assertFalse(st.uncommitted)

    def test_cli_commit_turn_uses_prompt_file_and_deletes_it(self):
        self.change()
        f = self.env.root / "prompt.txt"
        f.write_text("\n  first line  \nsecond\n")
        r = run_cli("commit-turn", "--prompt-file", str(f), cwd=self.p.root)
        self.assertEqual(r.returncode, 0)
        self.assertEqual((r.stdout, r.stderr), ("", ""))
        self.assertEqual(git(self.p.root, "log", "-1", "--format=%s"), "first line")
        self.assertFalse(f.exists())

    def test_cli_no_changes_still_deletes_file(self):
        f = self.env.root / "prompt.txt"
        f.write_text("hello\n")
        r = run_cli("commit-turn", "--prompt-file", str(f), cwd=self.p.root)
        self.assertEqual(r.returncode, 0)
        self.assertFalse(f.exists())

    def test_cli_outside_project_is_silent(self):
        r = run_cli("commit-turn", cwd=self.env.root)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_cli_status(self):
        r = run_cli("status", cwd=self.p.root)
        self.assertEqual(r.stdout.strip(), "No work in progress.")
        self.change()
        commit_turn(self.p, "one")
        out = run_cli("status", cwd=self.p.root).stdout
        self.assertIn("Work in progress: 1 turn, changed: vertical", out)
        self.assertIn("Suggested next version: 1.0.0", out)
