import os
import subprocess
import sys
import unittest

from printbench.config import load_config
from printbench.project import add_model, create_project
from tests.helpers import REPO, TempEnv, make_printer, write_config

HOOK = str(REPO / "hooks" / "run-hook")


def run_hook(event, cwd, stdin="", shell="sh", **env):
    e = {**os.environ, "PRINTBENCH_PYTHON": sys.executable, "CLAUDE_PROJECT_DIR": str(cwd), **env}
    return subprocess.run([shell, HOOK, event], cwd=cwd, env=e, input=stdin,
                          capture_output=True, text=True)


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True).stdout.strip()


class HookTest(unittest.TestCase):
    def setUp(self):
        self.env = TempEnv().__enter__()
        self.addCleanup(self.env.__exit__)
        write_config(self.env, [make_printer()])

    def project(self):
        p = create_project(load_config(), "Stand", None)
        add_model(p, "Vertical", "PLA")
        (p.root / "out/vertical/vertical.stl").write_bytes(b"solid")
        return p

    def test_outside_project_silent(self):
        d = self.env.root / "plain"
        d.mkdir()
        for ev in ("stop", "prompt"):
            r = run_hook(ev, d, '{"prompt":"x"}')
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertEqual(list(d.iterdir()), [])

    def test_unknown_event(self):
        r = run_hook("bogus", self.env.root)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_prompt_then_stop_commits(self):
        p = self.project()
        r = run_hook("prompt", p.root, '{"prompt":"add a lip"}')
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertTrue((p.root / ".git" / "printbench-prompt").exists())
        r = run_hook("stop", p.root)
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertEqual(git(p.root, "log", "-1", "--format=%s"), "add a lip")
        self.assertRegex(git(p.root, "rev-parse", "--abbrev-ref", "HEAD"), r"^wip/")
        self.assertFalse((p.root / ".git" / "printbench-prompt").exists())

    def test_linked_worktree_prompt_and_stop(self):
        p = self.project()
        wt = self.env.root / "wt"
        git(p.root, "worktree", "add", "-q", "-b", "feature", str(wt))
        r = run_hook("prompt", wt, '{"prompt":"add a lip"}')
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        prompt = wt / git(wt, "rev-parse", "--git-path", "printbench-prompt")
        self.assertEqual(prompt.read_text(), "add a lip")
        self.assertFalse((p.root / ".git" / "printbench-prompt").exists())
        log = wt / git(wt, "rev-parse", "--git-path", "printbench-hook.log")
        self.assertFalse(log.exists() and log.read_text().strip(), "prompt hook logged an error")
        r = run_hook("stop", wt)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertFalse(prompt.exists())

    def test_unwritable_log_is_silent_and_still_commits(self):
        p = self.project()
        (p.root / ".git" / "printbench-hook.log").mkdir()
        run_hook("prompt", p.root, '{"prompt":"add a lip"}')
        r = run_hook("stop", p.root)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertEqual(git(p.root, "log", "-1", "--format=%s"), "add a lip")

    @unittest.skipUnless(os.path.exists("/bin/dash"), "needs /bin/dash")
    def test_unwritable_log_under_dash(self):
        # dash exits 2 when a redirection on a special builtin like ':' fails.
        p = self.project()
        (p.root / ".git" / "printbench-hook.log").mkdir()
        r = run_hook("prompt", p.root, '{"prompt":"add a lip"}', shell="/bin/dash")
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        r = run_hook("stop", p.root, shell="/bin/dash")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertEqual(git(p.root, "log", "-1", "--format=%s"), "add a lip")

    def test_bad_prompt_json_ignored(self):
        p = self.project()
        for body in ("not json", '{"prompt": 5}', "{}"):
            r = run_hook("prompt", p.root, body)
            self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertFalse((p.root / ".git" / "printbench-prompt").exists())

    def test_python_failure_logged(self):
        p = self.project()
        # Passes the launcher's version probe (-c), then fails like a broken install.
        broken = self.env.root / "broken-python"
        broken.write_text('#!/bin/sh\n[ "$1" = -c ] && exit 0\necho "broken python" >&2\nexit 1\n')
        broken.chmod(0o755)
        r = run_hook("stop", p.root, PRINTBENCH_PYTHON=str(broken))
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        log = p.root / ".git" / "printbench-hook.log"
        self.assertTrue(log.exists() and log.read_text().strip())

    def test_session_start_silent_when_unchanged(self):
        r = run_hook("session-start", self.env.root)
        self.assertEqual(r.returncode, 0)
        self.assertIn("Restart FreeCAD", r.stdout)
        r = run_hook("session-start", self.env.root)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_session_start_failure_exits_zero(self):
        r = run_hook("session-start", self.env.root, PRINTBENCH_PYTHON="/nonexistent")
        self.assertEqual((r.returncode, r.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
