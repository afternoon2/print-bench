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
        for k in ("DISPLAY", "WAYLAND_DISPLAY", "TERM_PROGRAM", "__CFBundleIdentifier"):
            os.environ.pop(k, None)
        # Never drive the real iTerm from a test.
        self._fake("osascript", 'echo "not in tests" >&2; exit 1')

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

    def _run_script(self, shell_name, agent="claude --model x", capture=None):
        log = self.env.root / "log"
        log.unlink(missing_ok=True)
        shell = self._fake(shell_name, f'echo "$(pwd -P)|$*" >> "{log}"')
        script = self.env.root / "s.command"
        script.write_text(terminal.script_text(self.project, agent), encoding="utf-8")
        r = subprocess.run(["/bin/sh", str(script)], env={**os.environ, "SHELL": str(shell)},
                           check=True, capture_output=True, text=True)
        if capture is not None:
            capture.write(r.stdout)
        self.assertFalse(script.exists())
        return log.read_text(encoding="utf-8").splitlines()

    def test_script_runs_agent_in_folder_and_deletes_itself(self):
        # One exec'd shell runs the agent, then a login shell: the script never waits in the
        # background of the terminal (it would be stopped with "suspended (tty output)").
        real = str(self.project.resolve())
        self.assertEqual("\n".join(self._run_script("zsh")),
                         f'{real}|-l -i -c claude --model x\nexec "$SHELL" -l')

    def test_script_csh_takes_no_login_flag_with_c(self):
        real = str(self.project.resolve())
        for name in ("csh", "tcsh"):
            self.assertEqual("\n".join(self._run_script(name)),
                             f'{real}|-c claude --model x\nexec "$SHELL" -l')

    def test_script_agent_ending_in_separator_or_comment_still_runs(self):
        # The agent and the login shell after it are separate lines: "claude;" is not ";;"
        # and a "# comment" does not hide the login shell.
        log = self.env.root / "log"
        self._fake("agent", f'echo "agent $*" >> "{log}"')
        shell = self._fake("zsh", f'echo "shell $*" | head -1 >> "{log}"\n'
                                  'while [ $# -gt 0 ]; do\n'
                                  '  if [ "$1" = -c ]; then exec /bin/sh -c "$2"; fi; shift\n'
                                  'done')
        for agent in ("agent;", "agent x # mine", "agent y &"):
            log.unlink(missing_ok=True)
            script = self.env.root / "s.command"
            script.write_text(terminal.script_text(self.project, agent), encoding="utf-8")
            subprocess.run(["/bin/sh", str(script)], env={**os.environ, "SHELL": str(shell)},
                           check=True, capture_output=True)
            lines = log.read_text(encoding="utf-8").splitlines()
            self.assertTrue(any(line.startswith("agent") for line in lines), (agent, lines))
            self.assertIn("shell -l", lines, agent)

    def test_script_sets_shell_when_the_terminal_does_not(self):
        with mock.patch.dict(os.environ, {"SHELL": "/bin/my shell"}):
            text = terminal.script_text(self.project, "claude")
        self.assertIn("""[ -n "$SHELL" ] || SHELL='/bin/my shell'; export SHELL""", text)

    def test_script_unreadable_folder_explains_and_opens_a_shell_at_home(self):
        # macOS privacy: a terminal without access to ~/Documents can cd but not list.
        self.project.chmod(0o300)
        self.addCleanup(self.project.chmod, 0o755)
        if os.access(self.project, os.R_OK):
            self.skipTest("running as root")
        home = self.env.root / "home"
        home.mkdir()
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                lines = self._run_script("zsh", capture=out)
        self.assertEqual(lines, [f"{home.resolve()}|-l"])
        text = out.getvalue()
        self.assertIn("cannot read", text)
        self.assertIn("Privacy & Security", text)
        self.assertIn(manual_line(self.project, "claude --model x"), text)

    def test_macos_uses_the_terminal_the_user_is_in(self):
        self._platform("darwin")
        self._fake("open", "")
        script = Path("/s.command")
        open_ = str(self.bin / "open")
        osa = str(self.bin / "osascript")
        for env, want in (({"TERM_PROGRAM": "iTerm.app"}, [open_, "-b", "com.googlecode.iterm2"]),
                          ({"TERM_PROGRAM": "Apple_Terminal"}, [open_, "-b", "com.apple.Terminal"]),
                          ({"__CFBundleIdentifier": "com.googlecode.iterm2"},
                           [open_, "-b", "com.googlecode.iterm2"]),
                          # Not a terminal that runs .command files: the system default.
                          ({"TERM_PROGRAM": "vscode", "__CFBundleIdentifier": "com.microsoft.VSCode"},
                           [open_]),
                          ({"__CFBundleIdentifier": "com.anthropic.claudefordesktop"}, [open_]),
                          ({}, [open_])):
            with mock.patch.dict(os.environ, env):
                cmds = terminal._commands(script)
            self.assertEqual(cmds[-1], [*want, str(script)], env)
            if "com.googlecode.iterm2" in want:
                # First over AppleScript (no confirmation dialog), then with open.
                self.assertEqual(len(cmds), 2)
                self.assertEqual(cmds[0][0], osa)
                self.assertEqual(cmds[0][-1], "/bin/sh /s.command")
                self.assertIn("tell w to create tab with default profile command c", cmds[0])
                self.assertFalse(any("write text" in a for a in cmds[0]))
            else:
                self.assertEqual(len(cmds), 1, env)

    def test_macos_iterm_over_applescript(self):
        self._platform("darwin")
        os.environ["TERM_PROGRAM"] = "iTerm.app"
        log, copy = self.env.root / "log", self.env.root / "copy"
        # Like iTerm: run the command of the new tab, which runs the script.
        self._fake("osascript", f'for a; do :; done; echo "$a" > "{log}"; '
                                f'eval "set -- $a"; cp "$2" "{copy}"; rm -f "$2"')
        self._fake("open", 'echo "open must not run" >&2; exit 1')
        self.assertEqual(open_session(self.project, "claude"), "a new iTerm tab")
        self.assertTrue(log.read_text(encoding="utf-8").startswith("/bin/sh "))
        self.assertIn("claude", copy.read_text(encoding="utf-8"))
        self.assertEqual(self._sessions(), [])

    def test_macos_iterm_falls_back_to_open(self):
        # Automation access denied: open the script, and iTerm asks before running it.
        self._platform("darwin")
        os.environ["TERM_PROGRAM"] = "iTerm.app"
        log = self.env.root / "log"
        self._fake("osascript", 'echo "Not authorized to send Apple events (-1743)" >&2; exit 1')
        self._fake("open", f'echo "$*" > "{log}"; for f; do :; done; rm -f "$f"')
        self.assertIn("answer its question", open_session(self.project, "claude"))
        self.assertEqual(log.read_text(encoding="utf-8").split()[:2], ["-b", "com.googlecode.iterm2"])

    def test_macos_iterm_question_gets_more_time(self):
        # iTerm asks before it runs a script it is asked to open: wait past START_TIMEOUT.
        self._platform("darwin")
        self._fast_timeout()
        os.environ["TERM_PROGRAM"] = "iTerm.app"
        self._fake("osascript", 'echo "-1743" >&2; exit 1')
        self._fake("open", 'for f; do :; done; (sleep 1; rm -f "$f") >/dev/null 2>&1 &')
        self.assertIn("answer its question", open_session(self.project, "claude"))
        self.assertEqual(self._sessions(), [])

    def test_macos_iterm_question_not_answered(self):
        self._platform("darwin")
        os.environ["TERM_PROGRAM"] = "iTerm.app"
        self._fake("osascript", 'echo "-1743" >&2; exit 1')
        self._fake("open", "exit 0")
        with mock.patch.object(terminal, "SESSION_TIMEOUT", 1.5), \
                self.assertRaises(TerminalUnavailable) as cm:
            open_session(self.project, "claude")
        self.assertIn("question to run the script was not answered", str(cm.exception))
        self.assertEqual(self._sessions(), [])

    def test_whole_run_fits_the_agents_shell_timeout(self):
        # Claude Code's Bash stops a command after 120 s: open-session must end before that,
        # whatever each step takes.
        self.assertLess(terminal.SESSION_TIMEOUT, 120)
        self.assertLessEqual(terminal.OSASCRIPT_TIMEOUT + terminal.OPEN_TIMEOUT
                             + terminal.START_TIMEOUT, terminal.SESSION_TIMEOUT)

    def test_macos_launch_stops_at_the_deadline(self):
        self._platform("darwin")
        os.environ["TERM_PROGRAM"] = "iTerm.app"
        self._fake("osascript", "sleep 5")
        self._fake("open", 'echo "open must not run" >&2; exit 1')
        with mock.patch.object(terminal, "SESSION_TIMEOUT", 1.5), \
                self.assertRaises(TerminalUnavailable) as cm:
            open_session(self.project, "claude")
        self.assertIn("osascript timed out", str(cm.exception))
        self.assertIn("no time left for open", str(cm.exception))
        self.assertEqual(self._sessions(), [])

    def test_macos_all_launchers_fail(self):
        self._platform("darwin")
        os.environ["TERM_PROGRAM"] = "iTerm.app"
        self._fake("osascript", 'echo "-1743" >&2; exit 1')
        self._fake("open", 'echo "LSOpen failed" >&2; exit 1')
        with self.assertRaises(TerminalUnavailable) as cm:
            open_session(self.project, "claude")
        self.assertIn("osascript failed: -1743", str(cm.exception))
        self.assertIn("open failed: LSOpen failed", str(cm.exception))
        self.assertEqual(self._sessions(), [])

    def _fast_timeout(self):
        p = mock.patch.object(terminal, "START_TIMEOUT", 0.3)
        p.start()
        self.addCleanup(p.stop)

    def test_macos_opens_the_script(self):
        self._platform("darwin")
        log, copy = self.env.root / "log", self.env.root / "copy"
        # Like Terminal: run the script, which deletes itself first.
        os.environ["TERM_PROGRAM"] = "Apple_Terminal"
        self._fake("open", f'echo "$*" > "{log}"; for f; do :; done; cp "$f" "{copy}"; rm -f "$f"')
        self.assertEqual(open_session(self.project, "claude"), "a new Terminal window")
        args = log.read_text(encoding="utf-8").split()
        self.assertEqual(args[:2], ["-b", "com.apple.Terminal"])
        self.assertEqual(Path(args[2]).suffix, ".command")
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
            self.assertEqual(open_session(self.project, "claude"), "a new xterm window")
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
        with mock.patch.object(cli, "open_session", return_value="a new iTerm window") as m, \
                contextlib.redirect_stdout(out):
            rc = cli.main(["open-session", str(self.project), "--agent", "claude"])
        self.assertEqual(rc, 0)
        self.assertTrue(out.getvalue().startswith("Opened a new iTerm window in "))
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
