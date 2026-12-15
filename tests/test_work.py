import json
import os
import re
import shutil
import subprocess
import unittest
from unittest import mock
from pathlib import Path

from printbench.config import load_config
from printbench.errors import PrintbenchError
from printbench.project import add_model, create_project, open_project
from printbench.versions import Version
from printbench.work import commit_turn, discard, restore, save_version, status, turn_message
from tests.helpers import TempEnv, make_legacy, make_printer, run_cli, write_config


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True).stdout.strip()


class ProjectTestCase(unittest.TestCase):
    def setUp(self):
        self.env = TempEnv().__enter__()
        self.addCleanup(self.env.__exit__)
        write_config(self.env, [make_printer()])
        self.p = create_project(load_config(), "Stand", None)

    def change(self, content=b"solid"):
        add_model(self.p, "Vertical", "PLA") if not self.p.model("vertical") else None
        (self.p.root / "out/vertical/vertical.stl").write_bytes(content)


class WorkTest(ProjectTestCase):
    def test_first_change_starts_wip(self):
        main_before = git(self.p.root, "rev-parse", "main")
        self.change()
        self.assertTrue(commit_turn(self.p, "make the base 5 mm wider\nmore"))
        self.assertRegex(git(self.p.root, "rev-parse", "--abbrev-ref", "HEAD"), r"^wip/\d+(-\d+)?$")
        self.assertEqual(git(self.p.root, "log", "-1", "--format=%s"), "make the base 5 mm wider")
        self.assertEqual(git(self.p.root, "rev-parse", "main"), main_before)

    def failing_global_post_checkout_hook(self):
        hooks = self.env.root / "global-hooks"
        hooks.mkdir()
        hook = hooks / "post-checkout"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        gitconfig = self.env.root / "gitconfig"
        gitconfig.write_text(f"[core]\n\thooksPath = {hooks}\n")
        saved = os.environ.get("GIT_CONFIG_GLOBAL")
        os.environ["GIT_CONFIG_GLOBAL"] = str(gitconfig)
        self.addCleanup(lambda: os.environ.pop("GIT_CONFIG_GLOBAL", None) if saved is None
                        else os.environ.__setitem__("GIT_CONFIG_GLOBAL", saved))

    def test_failing_post_checkout_hook_does_not_break_turns_or_restore(self):
        self.change(b"A")
        commit_turn(self.p, "one")
        save_version(self.p, None, None)
        self.failing_global_post_checkout_hook()
        self.change(b"B")
        self.assertTrue(commit_turn(self.p, "two"))
        self.assertRegex(git(self.p.root, "rev-parse", "--abbrev-ref", "HEAD"), r"^wip/")
        restore(self.p, "vertical", Version(1, 0, 0))
        self.assertEqual((self.p.root / "out/vertical/vertical.stl").read_bytes(), b"A")
        discard(self.p)
        self.assertEqual(git(self.p.root, "rev-parse", "--abbrev-ref", "HEAD"), "main")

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
        self.assertEqual(msg, "Turn: .printbench/project.json, out/vertical/vertical.stl")
        self.assertEqual(turn_message(None, ["out/vertical/vertical.stl"]), "Turn: out/vertical/vertical.stl")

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

    def test_status_shows_unsaved_changes_without_wip(self):
        self.change()
        (self.p.root / "notes.txt").write_text("x")
        st = status(self.p)
        self.assertIsNone(st.wip)
        self.assertTrue(st.uncommitted)
        self.assertEqual(st.unsaved, [".printbench/project.json", "notes.txt", "vertical"])
        self.assertEqual(st.changed_models, ["vertical"])
        self.assertEqual(st.suggested, Version(1, 0, 0))

    def test_status_unsaved_follows_renames_and_wip(self):
        self.change()
        commit_turn(self.p, "one")
        git(self.p.root, "mv", "out/vertical/vertical.stl", "out/vertical/renamed.stl")
        (self.p.root / "AGENTS.md").write_text("edited")
        st = status(self.p)
        self.assertEqual(st.unsaved, ["AGENTS.md", "vertical"])
        self.assertEqual(st.changed_models, ["vertical"])

    def test_cli_status_unsaved(self):
        self.change()
        out = run_cli("status", cwd=self.p.root).stdout
        self.assertNotIn("No work in progress.", out)
        self.assertIn("Unsaved changes not yet in a turn: .printbench/project.json, vertical", out)
        self.assertIn("Suggested next version: 1.0.0", out)
        commit_turn(self.p, "one")
        self.change(b"solid2")
        out = run_cli("status", cwd=self.p.root).stdout
        self.assertIn("Work in progress: 1 turn, changed: vertical", out)
        self.assertIn("Unsaved changes not yet in a turn: vertical", out)

    def test_cli_status_warns_when_history_is_off(self):
        warning = "Warning: automatic history is off here"
        self.assertNotIn(warning, run_cli("status", cwd=self.p.root).stdout)
        wt = self.env.root / "wt"
        git(self.p.root, "worktree", "add", "-q", "-b", "feature", str(wt))
        out = run_cli("status", cwd=wt).stdout
        self.assertIn(f"{warning}: this folder is a linked git worktree", out)
        self.assertEqual(sum(warning in l for l in out.splitlines()), 1)
        git(self.p.root, "worktree", "remove", str(wt))
        git(self.p.root, "switch", "-q", "feature")
        self.assertIn(f"{warning}: branch feature is not main or a work-in-progress branch",
                      run_cli("status", cwd=self.p.root).stdout)
        git(self.p.root, "switch", "-q", "main")
        self.change()
        commit_turn(self.p, "one")
        self.assertNotIn(warning, run_cli("status", cwd=self.p.root).stdout)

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


class SaveDiscardRestoreTest(ProjectTestCase):
    def head(self):
        return git(self.p.root, "rev-parse", "--abbrev-ref", "HEAD")

    def wips(self):
        return git(self.p.root, "branch", "--list", "wip/*")

    def write(self, rel, content):
        path = self.p.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def save_v1(self):
        self.change(b"A")
        commit_turn(self.p, "one")
        return save_version(self.p, None, None)

    def test_first_save_is_1_0_0(self):
        self.change()
        commit_turn(self.p, "make it")
        turn = git(self.p.root, "rev-parse", "HEAD")
        v = save_version(self.p, None, "first")
        self.assertEqual(v, Version(1, 0, 0))
        self.assertEqual(git(self.p.root, "tag", "--list"), "1.0.0")
        self.assertEqual(git(self.p.root, "cat-file", "-t", "1.0.0"), "tag")
        self.assertEqual(git(self.p.root, "tag", "-l", "--format=%(contents:subject)", "1.0.0"),
                         "first")
        self.assertEqual(self.head(), "main")
        self.assertEqual(self.wips(), "")
        self.assertEqual(len(git(self.p.root, "rev-list", "--parents", "-n1", "main").split()), 3)
        self.assertEqual(git(self.p.root, "rev-parse", "1.0.0^{commit}"),
                         git(self.p.root, "rev-parse", "main"))
        r = subprocess.run(["git", "merge-base", "--is-ancestor", turn, "1.0.0"], cwd=self.p.root)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(git(self.p.root, "log", "-1", "--format=%B", "main"), "Version 1.0.0\n\nfirst")
        self.assertEqual(git(self.p.root, "status", "--porcelain"), "")
        self.assertEqual([m.folder for m in self.p.meta.models], ["vertical"])

    def test_save_without_note_uses_version_message(self):
        self.save_v1()
        self.assertEqual(git(self.p.root, "tag", "-l", "--format=%(contents:subject)", "1.0.0"),
                         "Version 1.0.0")
        self.assertEqual(git(self.p.root, "log", "-1", "--format=%B", "main"), "Version 1.0.0")

    def test_adding_model_suggests_major(self):
        self.save_v1()
        add_model(self.p, "horizontal", "PLA")
        self.write("out/horizontal/horizontal.stl", b"H")
        commit_turn(self.p, "add horizontal")
        self.assertEqual(status(self.p).suggested, Version(2, 0, 0))
        self.assertEqual(save_version(self.p, None, None), Version(2, 0, 0))

    def test_changing_model_suggests_minor(self):
        self.save_v1()
        add_model(self.p, "horizontal", "PLA")
        self.write("out/horizontal/horizontal.stl", b"H")
        save_version(self.p, None, None)
        self.change(b"B")
        commit_turn(self.p, "change")
        self.assertEqual(status(self.p).suggested, Version(2, 1, 0))

    def test_save_rejects_not_newer(self):
        self.save_v1()
        main_before = git(self.p.root, "rev-parse", "main")
        self.change(b"B")
        with self.assertRaisesRegex(PrintbenchError, r"^Version must be newer than 1\.0\.0$"):
            save_version(self.p, Version(1, 0, 0), None)
        self.assertTrue(self.head().startswith("wip/"))
        self.assertEqual(git(self.p.root, "status", "--porcelain"), "")
        self.assertEqual(git(self.p.root, "log", "-1", "--format=%s"), "Final changes")
        self.assertEqual(git(self.p.root, "show", "HEAD:out/vertical/vertical.stl"), "B")
        self.assertEqual(git(self.p.root, "rev-parse", "main"), main_before)
        self.assertEqual(git(self.p.root, "tag", "--list"), "1.0.0")

    def test_save_picks_up_changes_made_on_main(self):
        self.save_v1()
        self.assertEqual(self.head(), "main")
        self.write("notes.txt", b"from another tool")
        self.assertEqual(save_version(self.p, None, None), Version(1, 1, 0))
        self.assertEqual(git(self.p.root, "show", "1.1.0:notes.txt"), "from another tool")
        self.assertEqual(self.head(), "main")
        self.assertEqual(self.wips(), "")

    def test_save_with_nothing_errors(self):
        with self.assertRaisesRegex(PrintbenchError, "^Nothing to save: no work in progress$"):
            save_version(self.p, None, None)

    def test_save_refuses_when_main_moved(self):
        self.change()
        commit_turn(self.p, "one")
        tree = git(self.p.root, "rev-parse", "main^{tree}")
        moved = git(self.p.root, "-c", "user.name=t", "-c", "user.email=t@t",
                    "commit-tree", tree, "-p", "main", "-m", "elsewhere")
        git(self.p.root, "update-ref", "refs/heads/main", moved)
        wip = self.head()
        wip_sha = git(self.p.root, "rev-parse", wip)
        with self.assertRaisesRegex(PrintbenchError, "^main moved since work started; cannot save safely$"):
            save_version(self.p, None, None)
        self.assertEqual(git(self.p.root, "rev-parse", "main"), moved)
        self.assertEqual(git(self.p.root, "rev-parse", wip), wip_sha)
        self.assertEqual(self.head(), wip)
        self.assertEqual(git(self.p.root, "tag", "--list"), "")

    def test_save_is_atomic_when_tag_cannot_be_created(self):
        self.save_v1()
        self.change(b"B")
        commit_turn(self.p, "change")
        # A ref below refs/tags/1.1.0/ makes creating refs/tags/1.1.0 fail inside the transaction.
        git(self.p.root, "update-ref", "refs/tags/1.1.0/blocker", "main")
        main_before = git(self.p.root, "rev-parse", "main")
        wip = self.head()
        wip_sha = git(self.p.root, "rev-parse", wip)
        with self.assertRaises(PrintbenchError):
            save_version(self.p, None, None)
        self.assertEqual(git(self.p.root, "rev-parse", "main"), main_before)
        self.assertEqual(git(self.p.root, "rev-parse", "-q", "--verify", "refs/tags/1.1.0"), "")
        self.assertEqual(self.head(), wip)
        self.assertEqual(git(self.p.root, "rev-parse", wip), wip_sha)

    def test_save_tag_uses_fallback_identity(self):
        empty = self.env.root / "empty-gitconfig"
        empty.write_text("")
        env = {"GIT_CONFIG_GLOBAL": str(empty), "GIT_CONFIG_NOSYSTEM": "1"}
        cleared = [k for k in os.environ if k.startswith(("GIT_COMMITTER_", "GIT_AUTHOR_"))]
        with mock.patch.dict(os.environ, env):
            for k in cleared:
                del os.environ[k]
            self.change()
            save_version(self.p, None, "first")
            self.assertEqual(git(self.p.root, "cat-file", "-t", "1.0.0"), "tag")
            self.assertEqual(git(self.p.root, "tag", "-l", "--format=%(taggername) %(taggeremail)",
                                 "1.0.0"), "printbench <printbench@localhost>")
            self.assertEqual(git(self.p.root, "tag", "-l", "--format=%(contents:subject)", "1.0.0"),
                             "first")

    def test_user_hooks_and_signing_do_not_block_commits(self):
        hooks = self.env.root / "hooks"
        hooks.mkdir()
        for name in ("pre-commit", "commit-msg"):
            (hooks / name).write_text("#!/bin/sh\nexit 1\n")
            (hooks / name).chmod(0o755)
        gpg = self.env.root / "fake-gpg"
        gpg.write_text("#!/bin/sh\nexit 1\n")
        gpg.chmod(0o755)
        config = {"core.hooksPath": str(hooks), "commit.gpgsign": "true",
                  "tag.gpgsign": "true", "gpg.program": str(gpg)}
        env = {"GIT_CONFIG_COUNT": str(len(config))}
        for i, (k, v) in enumerate(config.items()):
            env[f"GIT_CONFIG_KEY_{i}"] = k
            env[f"GIT_CONFIG_VALUE_{i}"] = v
        with mock.patch.dict(os.environ, env):
            self.change()
            self.assertTrue(commit_turn(self.p, "one"))
            self.assertEqual(save_version(self.p, None, "first"), Version(1, 0, 0))
        self.assertEqual(git(self.p.root, "log", "-1", "--format=%s", "main"), "Version 1.0.0")
        self.assertEqual(git(self.p.root, "cat-file", "-t", "1.0.0"), "tag")

    def test_discard_restores_main(self):
        self.save_v1()
        self.write("x.FCBak", b"backup")
        add_model(self.p, "horizontal", "PLA")
        self.write("out/horizontal/horizontal.stl", b"H")
        commit_turn(self.p, "add horizontal")
        self.write("src/horizontal/extra.txt", b"untracked")
        self.write("stray.txt", b"untracked")
        discard(self.p)
        self.assertFalse((self.p.root / "src/horizontal").exists())
        self.assertFalse((self.p.root / "out/horizontal").exists())
        self.assertFalse((self.p.root / "stray.txt").exists())
        self.assertNotIn("horizontal", (self.p.root / ".printbench/project.json").read_text())
        self.assertIsNone(self.p.model("horizontal"))
        self.assertEqual(self.head(), "main")
        self.assertEqual(self.wips(), "")
        self.assertEqual((self.p.root / "x.FCBak").read_bytes(), b"backup")
        self.assertEqual(git(self.p.root, "status", "--porcelain"), "")

    def test_discard_uncommitted_changes_on_main(self):
        self.save_v1()
        self.write("out/vertical/vertical.stl", b"changed")
        discard(self.p)
        self.assertEqual((self.p.root / "out/vertical/vertical.stl").read_bytes(), b"A")
        self.assertEqual(self.wips(), "")

    def test_discard_nothing_errors(self):
        with self.assertRaisesRegex(PrintbenchError, "^Nothing to discard$"):
            discard(self.p)

    def test_restore_replaces_only_that_model(self):
        self.save_v1()
        self.change(b"B")
        self.write("src/vertical/extra.txt", b"extra")
        add_model(self.p, "horizontal", "PLA")
        self.write("out/horizontal/horizontal.stl", b"H")
        self.assertEqual(save_version(self.p, None, None), Version(2, 0, 0))
        restore(self.p, "vertical", Version(1, 0, 0))
        self.assertEqual((self.p.root / "out/vertical/vertical.stl").read_bytes(), b"A")
        self.assertFalse((self.p.root / "src/vertical/extra.txt").exists())
        self.assertEqual((self.p.root / "out/horizontal/horizontal.stl").read_bytes(), b"H")
        self.assertEqual(git(self.p.root, "log", "-1", "--format=%s"), "Restore Vertical from 1.0.0")
        self.assertTrue(self.head().startswith("wip/"))
        self.assertEqual(git(self.p.root, "status", "--porcelain"), "")
        self.assertEqual(status(self.p).suggested, Version(2, 1, 0))
        self.assertIsNotNone(self.p.model("horizontal"))

    def test_restore_brings_back_a_removed_models_metadata(self):
        self.save_v1()
        meta_path = self.p.root / ".printbench/project.json"
        meta = json.loads(meta_path.read_text())
        meta["models"] = []
        meta_path.write_text(json.dumps(meta))
        shutil.rmtree(self.p.root / "src/vertical")
        shutil.rmtree(self.p.root / "out/vertical")
        self.p = open_project(self.p.root)
        add_model(self.p, "horizontal", "TPU")
        self.write("out/horizontal/horizontal.stl", b"H")
        self.assertEqual(save_version(self.p, None, None), Version(2, 0, 0))
        restore(self.p, "vertical", Version(1, 0, 0))
        self.assertEqual((self.p.root / "out/vertical/vertical.stl").read_bytes(), b"A")
        self.assertEqual(git(self.p.root, "log", "-1", "--format=%s"), "Restore Vertical from 1.0.0")
        self.assertEqual(git(self.p.root, "status", "--porcelain"), "")
        committed = json.loads(git(self.p.root, "show", "HEAD:.printbench/project.json"))
        self.assertEqual(committed["models"], [
            {"name": "horizontal", "folder": "horizontal", "filament": "TPU"},
            {"name": "Vertical", "folder": "vertical", "filament": "PLA"}])
        self.assertEqual(self.p.model("vertical").filament, "PLA")

    def test_restore_commits_pending_changes_first(self):
        self.save_v1()
        self.write("notes.txt", b"pending")
        restore(self.p, "Vertical", Version(1, 0, 0))
        self.assertEqual(git(self.p.root, "log", "-1", "--format=%s"), "Before restore")
        self.assertEqual(git(self.p.root, "show", "HEAD:notes.txt"), "pending")

    def test_restore_identical_content_makes_no_commit(self):
        self.save_v1()
        main_before = git(self.p.root, "rev-parse", "main")
        restore(self.p, "vertical", Version(1, 0, 0))
        self.assertEqual(self.head(), "main")
        self.assertEqual(self.wips(), "")
        self.assertEqual(git(self.p.root, "rev-parse", "main"), main_before)
        self.change(b"B")
        commit_turn(self.p, "change")
        wip_sha = git(self.p.root, "rev-parse", "HEAD")
        restore(self.p, "vertical", Version(1, 0, 0))
        restore(self.p, "vertical", Version(1, 0, 0))
        self.assertEqual(git(self.p.root, "rev-list", "--count", f"{wip_sha}..HEAD"), "1")

    def test_restore_rejects_unsafe_folders(self):
        self.change(b"A")
        meta_path = self.p.root / ".printbench/project.json"
        meta = json.loads(meta_path.read_text())
        meta["models"] += [{"name": "star", "folder": "*", "filament": "PLA"},
                           {"name": "magic", "folder": ":!x", "filament": "PLA"},
                           {"name": "upper", "folder": "Vertical", "filament": "PLA"}]
        meta_path.write_text(json.dumps(meta))
        save_version(self.p, None, None)
        main_before = git(self.p.root, "rev-parse", "main")
        files_before = git(self.p.root, "ls-files")
        for name in ("star", "magic", "upper", "*", ":!x"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(PrintbenchError, rf"^Model {re.escape(name)} not in 1\.0\.0$"):
                    restore(self.p, name, Version(1, 0, 0))
                self.assertEqual(self.head(), "main")
                self.assertEqual(self.wips(), "")
                self.assertEqual(git(self.p.root, "rev-parse", "main"), main_before)
                self.assertEqual(git(self.p.root, "ls-files"), files_before)
                self.assertEqual(git(self.p.root, "status", "--porcelain"), "")

    def test_restore_unknown_version_errors(self):
        self.save_v1()
        with self.assertRaisesRegex(PrintbenchError, r"^Version 9\.0\.0 not found$"):
            restore(self.p, "vertical", Version(9, 0, 0))
        self.assertEqual(self.head(), "main")

    def test_restore_unknown_model_errors(self):
        self.save_v1()
        add_model(self.p, "horizontal", "PLA")
        self.write("out/horizontal/horizontal.stl", b"H")
        save_version(self.p, None, None)
        with self.assertRaisesRegex(PrintbenchError, r"^Model horizontal not in 1\.0\.0$"):
            restore(self.p, "horizontal", Version(1, 0, 0))
        self.assertEqual(self.head(), "main")

    def test_cli_save_restore_discard(self):
        self.change(b"A")
        r = run_cli("save-version", "--note", "first", cwd=self.p.root)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "Saved version 1.0.0\n", ""))
        self.change(b"B")
        r = run_cli("save-version", "3.0.0", cwd=self.p.root)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "Saved version 3.0.0\n", ""))
        r = run_cli("restore", "vertical", "1.0.0", cwd=self.p.root)
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (0, "Restored vertical from 1.0.0 (work in progress).\n", ""))
        r = run_cli("discard", cwd=self.p.root)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "Discarded work in progress.\n", ""))
        self.assertEqual((self.p.root / "out/vertical/vertical.stl").read_bytes(), b"B")
        r = run_cli("save-version", "1.2", cwd=self.p.root)
        self.assertEqual((r.returncode, r.stderr), (1, "error: Version must look like 1.2.0\n"))

    def test_cli_outside_project_errors(self):
        for args in (["save-version"], ["discard"], ["restore", "vertical", "1.0.0"]):
            r = run_cli(*args, cwd=self.env.root)
            self.assertEqual((r.returncode, r.stderr), (1, "error: Not inside a print-bench project\n"))


class InputFolderTest(ProjectTestCase):
    """The user's files in in/ are history like any other, but discard never touches them."""

    def put(self, name, content=b"photo"):
        (self.p.root / "in" / name).write_bytes(content)

    def inputs(self):
        return {f.name: f.read_bytes() for f in (self.p.root / "in").iterdir()}

    def test_status_shows_inputs_as_one_entry(self):
        self.put("a.png")
        self.put("b.png")
        st = status(self.p)
        self.assertEqual(st.unsaved, ["in/"])
        self.assertEqual(st.changed_models, [])

    def test_discard_keeps_inputs(self):
        self.put("old.png", b"v1")
        self.put("removed.png")
        self.change(b"A")
        save_version(self.p, None, None)
        self.put("committed.png")
        self.put("old.png", b"v2")
        (self.p.root / "in/removed.png").unlink()
        self.change(b"B")
        commit_turn(self.p, "one")
        self.put("new.png")
        before = self.inputs()
        discard(self.p)
        self.assertEqual(self.inputs(), before)
        self.assertEqual(set(before), {".gitkeep", "old.png", "committed.png", "new.png"})
        self.assertEqual((self.p.root / "out/vertical/vertical.stl").read_bytes(), b"A")
        self.assertIsNone(self.p.git.wip_branch())
        self.assertEqual(self.p.git.current_branch(), "main")
        self.assertEqual(status(self.p).unsaved, ["in/"])

    def test_discard_with_only_input_changes_has_nothing_to_discard(self):
        self.put("new.png")
        with self.assertRaisesRegex(PrintbenchError, "^Nothing to discard$"):
            discard(self.p)
        self.assertIn("new.png", self.inputs())

    def test_discard_brings_back_a_deleted_input_folder(self):
        shutil.rmtree(self.p.root / "in")
        self.change()
        discard(self.p)
        self.assertEqual(set(self.inputs()), {".gitkeep"})

    def test_discard_without_any_input_file(self):
        (self.p.root / "in/.gitkeep").unlink()
        self.change()
        discard(self.p)
        self.assertIsNone(self.p.model("vertical"))

    def test_discard_keeps_inputs_when_cleaning_up_fails(self):
        self.put("new.png")
        locked = self.p.root / "src/locked"
        locked.mkdir()
        (locked / "f").write_text("x")
        locked.chmod(0o555)
        self.addCleanup(lambda: locked.exists() and locked.chmod(0o755))
        with self.assertRaisesRegex(PrintbenchError, "git clean"):
            discard(self.p)
        self.assertEqual(set(self.inputs()), {".gitkeep", "new.png"})
        locked.chmod(0o755)
        discard(self.p)
        self.assertFalse(locked.exists())
        self.assertEqual(set(self.inputs()), {".gitkeep", "new.png"})

    def test_discard_keeps_inputs_that_only_the_work_in_progress_ignores(self):
        ignore = self.p.root / ".gitignore"
        before = ignore.read_text()
        ignore.write_text(before + "in/*.heic\n")
        self.put("big.heic")
        commit_turn(self.p, "ignore big photos")
        discard(self.p)
        self.assertEqual(ignore.read_text(), before)
        self.assertEqual(set(self.inputs()), {".gitkeep", "big.heic"})

    def test_discard_keeps_an_emptied_input_folder_empty(self):
        self.put("old.png")
        commit_turn(self.p, "one")
        save_version(self.p, None, None)
        for f in (self.p.root / "in").iterdir():
            f.unlink()
        self.change()
        discard(self.p)
        self.assertEqual(self.inputs(), {})

    def test_discard_keeps_line_endings_of_inputs(self):
        git(self.p.root, "config", "core.autocrlf", "input")
        self.put("notes.txt", b"a\r\nb\r\n")
        self.change()
        discard(self.p)
        self.assertEqual(self.inputs()["notes.txt"], b"a\r\nb\r\n")

    def test_discard_with_only_inputs_in_a_turn_has_nothing_to_discard(self):
        self.put("new.png")
        commit_turn(self.p, "one")
        wip = self.p.git.wip_branch()
        with self.assertRaisesRegex(PrintbenchError, "^Nothing to discard$"):
            discard(self.p)
        self.assertEqual(self.p.git.wip_branch(), wip)
        self.assertIn("new.png", self.inputs())

    def test_discard_drops_a_work_in_progress_without_any_change(self):
        self.change()
        commit_turn(self.p, "one")
        git(self.p.root, "rm", "-r", "-q", "out/vertical")
        git(self.p.root, "checkout", "main", "--", ".printbench/project.json")
        commit_turn(self.p, "undo")
        discard(self.p)
        self.assertIsNone(self.p.git.wip_branch())
        self.assertEqual(self.p.git.current_branch(), "main")

    def test_discard_refuses_when_main_is_checked_out_elsewhere(self):
        self.change(b"A")
        commit_turn(self.p, "one")
        git(self.p.root, "worktree", "add", "-q", str(self.env.root / "other"), "main")
        with self.assertRaises(PrintbenchError):
            discard(self.p)
        self.assertEqual((self.p.root / "out/vertical/vertical.stl").read_bytes(), b"A")
        self.assertIsNotNone(self.p.git.wip_branch())

    def test_status_names_the_model_when_src_has_no_tracked_files(self):
        add_model(self.p, "Vertical", "PLA")
        for name in ("src", "out"):
            (self.p.root / name / ".gitkeep").unlink()
        commit_turn(self.p, "one")
        save_version(self.p, None, None)
        (self.p.root / "src/vertical").mkdir(parents=True, exist_ok=True)
        (self.p.root / "src/vertical/vertical.FCStd").write_bytes(b"x")
        st = status(self.p)
        self.assertEqual(st.unsaved, ["vertical"])
        self.assertEqual(st.changed_models, ["vertical"])


class LegacyLayoutTest(ProjectTestCase):
    """Projects made before format 2 keep one folder per model."""

    def setUp(self):
        super().setUp()
        make_legacy(self.p)
        self.p = open_project(self.p.root)
        add_model(self.p, "Vertical", "PLA")
        self.stl = self.p.root / "vertical/vertical.stl"

    def test_status_names_the_model(self):
        self.stl.write_bytes(b"A")
        self.assertEqual(status(self.p).unsaved, [".printbench/project.json", "vertical"])
        commit_turn(self.p, "one")
        self.assertEqual(status(self.p).changed_models, ["vertical"])

    def test_restore(self):
        self.stl.write_bytes(b"A")
        save_version(self.p, None, None)
        self.stl.write_bytes(b"B")
        (self.p.root / "vertical/extra.txt").write_text("x")
        restore(self.p, "vertical", Version(1, 0, 0))
        self.assertEqual(self.stl.read_bytes(), b"A")
        self.assertFalse((self.p.root / "vertical/extra.txt").exists())

    def test_discard_treats_in_as_any_folder(self):
        (self.p.root / "in").mkdir()
        (self.p.root / "in/a.txt").write_text("x")
        discard(self.p)
        self.assertFalse((self.p.root / "in").exists())

    def test_restore_refuses_a_version_with_another_layout(self):
        self.stl.write_bytes(b"A")
        save_version(self.p, None, None)
        self.p.meta.format = 2
        self.p.save_meta()
        commit_turn(self.p, "moved by hand")
        with self.assertRaisesRegex(PrintbenchError, r"^Version 1\.0\.0 uses another project layout"):
            restore(self.p, "vertical", Version(1, 0, 0))
        self.assertEqual(self.stl.read_bytes(), b"A")
