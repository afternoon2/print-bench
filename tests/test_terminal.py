import contextlib
import io
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from printbench import cli, terminal
from printbench.config import config_dir, load_config, save_config
from printbench.errors import PrintbenchError
from printbench.install import setup
from printbench.terminal import TerminalUnavailable, manual_line, open_session, resolve
from tests.helpers import REPO, TempEnv, make_printer, write_config


class OpenSessionTests(unittest.TestCase):
    def setUp(self):
        self.env = TempEnv().__enter__()
        self.addCleanup(self.env.__exit__)
        write_config(self.env, [make_printer()])
        self.project = self.env.root / "it's a project"
        (self.project / ".printbench").mkdir(parents=True)
        (self.project / ".printbench" / "project.json").write_text("{}", encoding="utf-8")
        self.bin = self.env.root / "fakebin"
        self.bin.mkdir()
        env = mock.patch.dict(os.environ, {"PATH": f"{self.bin}:/usr/bin:/bin"})
        env.start()
        self.addCleanup(env.stop)
        for k in ("DISPLAY", "WAYLAND_DISPLAY"):
            os.environ.pop(k, None)

    def _fake(self, name, body):
        f = self.bin / name
        f.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        f.chmod(0o755)
        return f

    def _platform(self, value):
        p = mock.patch.object(terminal.sys, "platform", value)
        p.start()
        self.addCleanup(p.stop)

    def _sessions(self):
        return list((config_dir() / "sessions").iterdir())

    def test_resolve_needs_a_project(self):
        with self.assertRaises(PrintbenchError) as cm:
            resolve(str(self.env.root), "claude")
        self.assertIn("Not a print-bench project", str(cm.exception))

    def test_resolve_needs_an_agent(self):
        with self.assertRaises(PrintbenchError) as cm:
            resolve(str(self.project), None)
        self.assertIn("printbench setup --agent-command", str(cm.exception))

    def test_resolve_agent_from_config_or_argument(self):
        cfg = load_config()
        cfg.agent_command = "codex"
        save_config(cfg)
        self.assertEqual(resolve(str(self.project), None), (self.project.resolve(), "codex"))
        self.assertEqual(resolve(str(self.project), "gemini")[1], "gemini")

    def test_manual_line_quotes_the_folder(self):
        self.assertEqual(manual_line(Path("/a/it's"), "claude"), "cd '/a/it'\"'\"'s' && claude")

    def test_script_runs_agent_in_folder_and_deletes_itself(self):
        log = self.env.root / "log"
        shell = self._fake("fakeshell", f'echo "$(pwd -P)|$*" >> "{log}"')
        script = self.env.root / "s.command"
        script.write_text(terminal.script_text(self.project, "claude --model x"), encoding="utf-8")
        subprocess.run(["/bin/sh", str(script)], env={**os.environ, "SHELL": str(shell)}, check=True)
        lines = log.read_text(encoding="utf-8").splitlines()
        real = str(self.project.resolve())
        self.assertEqual(lines, [f"{real}|-l -i -c claude --model x", f"{real}|-l"])
        self.assertFalse(script.exists())

    def test_macos_opens_the_script(self):
        self._platform("darwin")
        log = self.env.root / "log"
        self._fake("open", f'echo "$1" > "{log}"; case "$1" in *.command) exit 0;; esac; exit 1')
        open_session(self.project, "claude")
        opened = Path(log.read_text(encoding="utf-8").strip())
        self.assertEqual(self._sessions(), [opened])
        self.assertIn("claude", opened.read_text(encoding="utf-8"))

    def test_macos_failure_removes_the_script(self):
        self._platform("darwin")
        self._fake("open", "exit 1")
        with self.assertRaises(TerminalUnavailable):
            open_session(self.project, "claude")
        self.assertEqual(self._sessions(), [])

    def test_linux(self):
        self._platform("linux")
        self._fake("xterm", "exit 0")
        with self.assertRaises(TerminalUnavailable):
            open_session(self.project, "claude")  # no DISPLAY
        self.assertEqual(self._sessions(), [])
        os.environ["DISPLAY"] = ":0"
        with mock.patch.object(terminal.subprocess, "Popen") as popen:
            open_session(self.project, "claude")
        cmd = popen.call_args.args[0]
        self.assertEqual(cmd[:2], [str(self.bin / "xterm"), "-e"])
        self.assertTrue(cmd[2].endswith(".command"))

    def test_cli_falls_back_to_the_manual_line(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "open_session", side_effect=TerminalUnavailable("no terminal available")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(["open-session", str(self.project), "--agent", "claude"])
        self.assertEqual(rc, 2)
        self.assertEqual(err.getvalue(), "error: no terminal available\n")
        self.assertEqual(out.getvalue(), manual_line(self.project.resolve(), "claude") + "\n")

    def test_cli_opens(self):
        out = io.StringIO()
        with mock.patch.object(cli, "open_session") as m, contextlib.redirect_stdout(out):
            rc = cli.main(["open-session", str(self.project), "--agent", "claude"])
        self.assertEqual(rc, 0)
        m.assert_called_once_with(self.project.resolve(), "claude")

    def test_setup_stores_the_agent(self):
        with mock.patch("printbench.install.install_addon", return_value=False), \
                mock.patch("printbench.install.write_stub", return_value=Path("/x")), \
                mock.patch("printbench.install.mod_dir", return_value=Path("/m")):
            setup(REPO, None, None, " codex ")
            self.assertEqual(load_config().agent_command, "codex")
            setup(REPO, None, None)  # not given: kept
        self.assertEqual(load_config().agent_command, "codex")


if __name__ == "__main__":
    unittest.main()
