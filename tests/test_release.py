import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO

RELEASE = REPO / ".github" / "release"
VERSION_FILES = {
    ".claude-plugin/plugin.json": '{\n  "name": "x",\n  "version": "0.0.0"\n}\n',
    "printbench/__init__.py": '__version__ = "0.0.0"\n',
    "mcp/freecad_mcp/__init__.py": '"""Doc."""\n\n__version__ = "0.0.0"\n',
}


@unittest.skipUnless(RELEASE.is_dir(), "the release branch leaves out .github")
class StampTests(unittest.TestCase):
    """stamp.py in a repo whose `origin` is a bare repo on disk."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_TERMINAL_PROMPT="0")
        self.origin = self.root / "origin.git"
        self.repo = self.root / "repo"
        self.git("init", "-q", "--bare", "-b", "main", str(self.origin), cwd=self.root)
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.root)
        self.git("remote", "add", "origin", str(self.origin))
        for name, text in VERSION_FILES.items():
            self.write(name, text)
        self.write(".github/workflows/release.yml", "on: push\n")
        self.write("bin/printbench", "#!/bin/sh\n")
        (self.repo / "bin" / "printbench").chmod(0o755)
        self.commit("feat: start")

    def git(self, *args, cwd=None, check=True):
        r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args],
                           cwd=cwd or self.repo, env=self.env, capture_output=True, text=True)
        if check and r.returncode:
            raise AssertionError(f"git {args}: {r.stderr}")
        return r.stdout.strip()

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def stamp(self, *args):
        return subprocess.run([sys.executable, str(RELEASE / "stamp.py"), *args],
                              cwd=self.repo, env=self.env, capture_output=True, text=True)

    def stamp_ok(self, version):
        r = self.stamp(version)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return self.released("rev-parse", "release")

    def assert_refused(self, *args):
        r = self.stamp(*args)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)

    def released(self, *args):
        return self.git(*args, cwd=self.origin)

    def branches(self):
        return self.released("for-each-ref", "--format=%(refname)").splitlines()

    def test_stamps_all_version_fields(self):
        self.stamp_ok("0.2.0")
        for name, text in VERSION_FILES.items():
            self.assertEqual(self.released("show", f"release:{name}"),
                             text.replace("0.0.0", "0.2.0").strip())

    def test_leaves_out_github_folder(self):
        self.stamp_ok("0.2.0")
        self.assertEqual(set(self.released("ls-tree", "-r", "--name-only", "release").split()),
                         {*VERSION_FILES, "bin/printbench"})

    def test_keeps_file_modes(self):
        self.stamp_ok("0.2.0")
        self.assertTrue(self.released("ls-tree", "release", "bin/printbench").startswith("100755"))

    def test_first_release_creates_the_branch(self):
        self.stamp_ok("0.2.0")
        self.assertEqual(self.branches(), ["refs/heads/release"])
        self.assertEqual(self.released("log", "--format=%s", "release"), "release: 0.2.0")
        self.assertIn(self.git("rev-parse", "HEAD"),
                      self.released("log", "-1", "--format=%b", "release"))

    def test_next_release_is_a_child_of_the_remote_tip(self):
        self.stamp_ok("0.2.0")
        other = self.root / "other"
        self.git("clone", "-q", "-b", "release", str(self.origin), str(other), cwd=self.root)
        self.git("commit", "-q", "--allow-empty", "-m", "elsewhere", cwd=other)
        self.git("push", "-q", "origin", "release", cwd=other)
        tip = self.released("rev-parse", "release")
        self.write("new.txt", "new\n")
        self.commit("feat: more")
        self.stamp_ok("0.3.0")
        self.assertEqual(self.released("rev-parse", "release^"), tip)
        self.assertEqual(self.released("show", "release:new.txt"), "new")

    def test_removed_files_leave_the_release(self):
        self.stamp_ok("0.2.0")
        (self.repo / "bin" / "printbench").unlink()
        self.commit("feat!: no launcher")
        self.stamp_ok("1.0.0")
        self.assertNotIn("bin/printbench",
                         self.released("ls-tree", "-r", "--name-only", "release"))

    def test_same_version_twice_changes_nothing(self):
        first = self.stamp_ok("0.2.0")
        self.assertEqual(self.stamp_ok("0.2.0"), first)

    def test_main_and_working_tree_do_not_change(self):
        self.write("printbench/__init__.py", "not committed\n")
        self.write("staged.txt", "staged\n")
        self.git("add", "staged.txt")
        before = [self.git("rev-parse", "HEAD"), self.git("symbolic-ref", "HEAD"),
                  self.git("status", "--porcelain")]
        self.stamp_ok("0.2.0")
        self.assertEqual([self.git("rev-parse", "HEAD"), self.git("symbolic-ref", "HEAD"),
                          self.git("status", "--porcelain")], before)
        self.assertEqual(self.released("show", "release:printbench/__init__.py"),
                         '__version__ = "0.2.0"')  # what is committed, not what is on disk

    def test_missing_or_repeated_version_field_pushes_nothing(self):
        for text in ('__version__ = "0.1.0"\n', '__version__ = "0.0.0"\n' * 2):
            with self.subTest(text=text):
                self.write("printbench/__init__.py", text)
                self.commit("fix: break it")
                self.assert_refused("0.2.0")
                self.assertEqual(self.branches(), [])
        self.git("rm", "-q", "printbench/__init__.py")
        self.git("commit", "-q", "-m", "fix: remove it")
        self.assert_refused("0.2.0")
        self.assertEqual(self.branches(), [])

    def test_refuses_a_bad_version(self):
        for args in (["v1.0.0"], ["1.0"], ["1.0.0-beta.1"], ["01.0.0"], ["1.0.0\n"], [""], [],
                     ["1.0.0", "2.0.0"]):
            with self.subTest(args=args):
                self.assert_refused(*args)
        self.assertEqual(self.branches(), [])

    def test_failed_push_exits_1(self):
        hook = self.origin / "hooks" / "pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        self.assert_refused("0.2.0")
        self.assertEqual(self.branches(), [])

    def test_unreachable_remote_exits_1(self):
        # Not the same as a remote without a release branch.
        self.git("remote", "set-url", "origin", str(self.root / "gone.git"))
        self.assert_refused("0.2.0")


@unittest.skipUnless(RELEASE.is_dir(), "the release branch leaves out .github")
class TitleTests(unittest.TestCase):
    def check(self, title):
        env = {k: v for k, v in os.environ.items() if k != "PR_TITLE"}
        if title is not None:
            env["PR_TITLE"] = title
        return subprocess.run([sys.executable, str(RELEASE / "check_title.py")],
                              env=env, capture_output=True, text=True)

    def test_accepts_conventional_titles(self):
        for title in ("feat: a", "fix(setup): a", "feat!: a", "feat(cli)!: a", "docs: a",
                      "revert: feat: a", 'fix: $(exit 3) `exit 3` "x"', "fix: żółw"):
            with self.subTest(title=title):
                r = self.check(title)
                self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_rejects_titles_that_would_release_nothing(self):
        for title in ("Add a logo", "Feat: a", "feat:a", "feat: ", "feature: a", "feat : a",
                      "feat()!: a", "feat!(cli): a", " feat: a", 'Revert "feat: a"',
                      "feat: a\nb", "", None):
            with self.subTest(title=title):
                r = self.check(title)
                self.assertEqual(r.returncode, 1)
                self.assertIn("feat: ", r.stderr)  # shows what a good title looks like


@unittest.skipUnless(RELEASE.is_dir(), "the release branch leaves out .github")
class WorkflowTests(unittest.TestCase):
    def test_actions_are_pinned_by_sha(self):
        uses = [u for f in (REPO / ".github" / "workflows").glob("*.yml")
                for u in re.findall(r"uses:\s*(\S+)", f.read_text(encoding="utf-8"))]
        self.assertTrue(uses)
        for u in uses:
            self.assertRegex(u, r"^(\./.+|[^@]+@[0-9a-f]{40})$")

    def test_release_packages_are_exact(self):
        wanted = json.loads((RELEASE / "package.json").read_text(encoding="utf-8"))
        lock = json.loads((RELEASE / "package-lock.json").read_text(encoding="utf-8"))
        self.assertIn("semantic-release", wanted["devDependencies"])
        for name, version in wanted["devDependencies"].items():
            self.assertRegex(version, r"^[0-9]+\.[0-9]+\.[0-9]+$", name)
            self.assertEqual(lock["packages"][f"node_modules/{name}"]["version"], version)


if __name__ == "__main__":
    unittest.main()
