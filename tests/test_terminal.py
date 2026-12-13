import contextlib
import io
import json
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

    def test_resolve_blank_agent_falls_back_to_config(self):
        cfg = load_config()
        cfg.agent_command = "codex"
        save_config(cfg)
        self.assertEqual(resolve(str(self.project), "  ")[1], "codex")

    def test_non_string_agent_in_config_is_ignored(self):
        path = config_dir() / "config.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["agent_command"] = ["claude"]
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertIsNone(load_config().agent_command)
        with self.assertRaises(PrintbenchError) as cm:
            resolve(str(self.project), None)
        self.assertIn("No coding agent set", str(cm.exception))

    def test_resolve_agent_from_config_or_argument(self):
        cfg = load_config()
        cfg.agent_command = "codex"
        save_config(cfg)
        self.assertEqual(resolve(str(self.project), None), (self.project.resolve(), "codex"))
        self.assertEqual(resolve(str(self.project), "gemini")[1], "gemini")

    def test_manual_line_quotes_the_folder(self):
        self.assertEqual(manual_line(Path("/a/it's"), "claude"), "cd '/a/it'\"'\"'s' && claude")

    def _run_script(self, shell_name, agent="claude --model x"):
        log = self.env.root / "log"
        log.unlink(missing_ok=True)
        shell = self._fake(shell_name, f'echo "$(pwd -P)|$*" >> "{log}"')
        script = self.env.root / "s.command"
        script.write_text(terminal.script_text(self.project, agent), encoding="utf-8")
        subprocess.run(["/bin/sh", str(script)], env={**os.environ, "SHELL": str(shell)}, check=True)
        self.assertFalse(script.exists())
        return log.read_text(encoding="utf-8").splitlines()

    def test_script_runs_agent_in_folder_and_deletes_itself(self):
        real = str(self.project.resolve())
        self.assertEqual(self._run_script("zsh"),
                         [f"{real}|-l -i -c claude --model x", f"{real}|-l"])

    def test_script_csh_takes_no_login_flag_with_c(self):
        real = str(self.project.resolve())
        for name in ("csh", "tcsh"):
            self.assertEqual(self._run_script(name),
                             [f"{real}|-c claude --model x", f"{real}|-l"])

    def _fast_timeout(self):
        p = mock.patch.object(terminal, "START_TIMEOUT", 0.3)
        p.start()
        self.addCleanup(p.stop)

    def test_macos_opens_the_script(self):
        self._platform("darwin")
        log, copy = self.env.root / "log", self.env.root / "copy"
        # Like Terminal: run the script, which deletes itself first.
        self._fake("open", f'echo "$1" > "{log}"; cp "$1" "{copy}"; rm -f "$1"')
        open_session(self.project, "claude")
        opened = Path(log.read_text(encoding="utf-8").strip())
        self.assertEqual(opened.suffix, ".command")
        self.assertIn("claude", copy.read_text(encoding="utf-8"))
        self.assertEqual(self._sessions(), [])

    def test_macos_failure_removes_the_script(self):
        self._platform("darwin")
        self._fake("open", 'echo "LSOpenURLsWithRole() failed" >&2; exit 1')
        with self.assertRaises(TerminalUnavailable) as cm:
            open_session(self.project, "claude")
        self.assertIn("LSOpenURLsWithRole() failed", str(cm.exception))
        self.assertEqual(self._sessions(), [])

    def test_macos_script_never_run(self):
        # open succeeds, but .command files go to an editor: nothing runs the script.
        self._platform("darwin")
        self._fast_timeout()
        self._fake("open", "exit 0")
        with self.assertRaises(TerminalUnavailable) as cm:
            open_session(self.project, "claude")
        self.assertIn("no terminal ran the session", str(cm.exception))
        self.assertEqual(self._sessions(), [])

    def test_linux(self):
        self._platform("linux")
        self._fake("xterm", "exit 0")
        with self.assertRaises(TerminalUnavailable) as cm:
            open_session(self.project, "claude")  # no DISPLAY
        self.assertIn("no display", str(cm.exception))
        self.assertEqual(self._sessions(), [])
        os.environ["DISPLAY"] = ":0"

        def runs(cmd, **kw):
            Path(cmd[2]).unlink()
            return mock.Mock(poll=mock.Mock(return_value=None))

        with mock.patch.object(terminal.subprocess, "Popen", side_effect=runs) as popen:
            open_session(self.project, "claude")
        cmd = popen.call_args.args[0]
        self.assertEqual(cmd[:2], [str(self.bin / "xterm"), "-e"])
        self.assertTrue(cmd[2].endswith(".command"))
        self.assertEqual(self._sessions(), [])

    def test_linux_terminal_fails(self):
        self._platform("linux")
        self._fast_timeout()
        os.environ["DISPLAY"] = ":0"
        self._fake("xterm", "exit 0")
        with mock.patch.object(terminal.subprocess, "Popen",
                               return_value=mock.Mock(poll=mock.Mock(return_value=1))):
            with self.assertRaises(TerminalUnavailable) as cm:
                open_session(self.project, "claude")
        self.assertIn("xterm exited with code 1", str(cm.exception))
        self.assertEqual(self._sessions(), [])

    def test_linux_no_terminal_installed(self):
        self._platform("linux")
        os.environ["DISPLAY"] = ":0"
        with mock.patch.object(terminal.shutil, "which", return_value=None):
            with self.assertRaises(TerminalUnavailable) as cm:
                open_session(self.project, "claude")
        self.assertIn("none of x-terminal-emulator", str(cm.exception))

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
            setup(REPO, None, None, "")  # empty: cleared
        self.assertIsNone(load_config().agent_command)


if __name__ == "__main__":
    unittest.main()
