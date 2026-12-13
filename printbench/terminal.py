"""Open a terminal window in a project folder that runs the user's coding agent.

macOS: a self-deleting .command script, opened with `open` (no Automation permission needed)
in the terminal printbench runs in when that is iTerm (over AppleScript, see ITERM_SCRIPT)
or Terminal, else the default app.
Linux: the first terminal emulator found on PATH.

The script deletes itself as soon as it runs, so a script still on disk after START_TIMEOUT
means no terminal ran it (for example .command files open in an editor).
"""
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from printbench.config import config_dir, load_config
from printbench.errors import PrintbenchError


class TerminalUnavailable(PrintbenchError):
    pass


LINUX_TERMINALS = (("x-terminal-emulator", "-e"), ("gnome-terminal", "--"),
                   ("konsole", "-e"), ("xterm", "-e"))

# Seconds to wait for the terminal to run the script (a cold start of Terminal can take a few).
START_TIMEOUT = 20.0


def resolve(folder: str, agent: "str | None") -> "tuple[Path, str]":
    """The project folder and the agent command, from the arguments or the config."""
    path = Path(os.path.expanduser(folder)).resolve()
    if not (path / ".printbench" / "project.json").is_file():
        raise PrintbenchError(f"Not a print-bench project: {path}")
    agent = (agent or "").strip() or (load_config().agent_command or "").strip()
    if not agent:
        raise PrintbenchError("No coding agent set. Run: printbench setup --agent-command "
                              "'<command>' (for example claude, codex or gemini), or pass --agent")
    return path, agent


def manual_line(folder: Path, agent: str) -> str:
    """The shell line that does the same by hand."""
    return f"cd {shlex.quote(str(folder))} && {agent}"


def script_text(folder: Path, agent: str) -> str:
    # The script execs one shell that runs the agent and then a login shell, so nothing is
    # left waiting in the background of the terminal: a background job that touches the tty
    # is stopped ("suspended (tty output)"). The agent runs in the user's interactive login
    # shell, so their PATH from ~/.zshrc and the like applies. csh and tcsh take -l only as
    # their sole flag, so they run the agent without it (-c still reads ~/.cshrc).
    # A terminal without macOS privacy access to the folder (for example Terminal and
    # ~/Documents) can cd into it but not read it: then say so and open a shell at home.
    q = shlex.quote(str(folder))
    run = shlex.quote(f'{agent}; exec "$SHELL" -l')
    explain = "".join(f"echo {shlex.quote(line)}\n" for line in (
        f"print-bench: this terminal cannot read {folder}",
        "On macOS, allow it in System Settings > Privacy & Security > Files and Folders"
        " (or Full Disk Access), then run:",
        f"  {manual_line(folder, agent)}"))
    return ("#!/bin/sh\n"
            'rm -f "$0"\n'
            'SHELL="${SHELL:-/bin/sh}"; export SHELL\n'
            f"if ! cd {q} 2>/dev/null || ! ls . >/dev/null 2>&1; then\n"
            f"{explain}"
            '  cd "$HOME"; exec "$SHELL" -l\n'
            "fi\n"
            'case "${SHELL##*/}" in\n'
            f'  csh|tcsh) exec "$SHELL" -c {run} ;;\n'
            f'  *) exec "$SHELL" -l -i -c {run} ;;\n'
            "esac\n")


# Terminals that run a .command file they are asked to open, by TERM_PROGRAM and bundle id.
ITERM = "com.googlecode.iterm2"
MAC_TERMINALS = {"iTerm.app": ITERM, "Apple_Terminal": "com.apple.Terminal"}

# iTerm asks before it runs a script it is asked to open; asked over AppleScript to type the
# line into a new tab, it does not. From iTerm itself that needs no permission (an app may
# script itself); from another app macOS asks once for Automation access to iTerm.
# It opens a tab in the current window, or a window when iTerm has none.
ITERM_SCRIPT = ("on run argv",
                f'tell application id "{ITERM}"',
                "activate",
                "set w to current window",
                "if w is missing value then",
                "set w to (create window with default profile)",
                "set s to current session of w",
                "else",
                "tell w to set t to (create tab with default profile)",
                "set s to current session of t",
                "end if",
                "tell s to write text (item 1 of argv)",
                "end tell",
                "end run")

# Seconds for osascript, which waits while macOS asks for Automation access.
OSASCRIPT_TIMEOUT = 120


def _mac_terminal() -> "str | None":
    """The bundle id of the terminal printbench runs in, when it is one that runs scripts."""
    bundle = MAC_TERMINALS.get(os.environ.get("TERM_PROGRAM", ""))
    if bundle is None and os.environ.get("__CFBundleIdentifier") in MAC_TERMINALS.values():
        bundle = os.environ["__CFBundleIdentifier"]
    return bundle


def _commands(script: Path) -> list:
    """The commands that can start the script, to try in order (macOS) or the one (Linux)."""
    if sys.platform == "darwin":
        exe = shutil.which("open")
        if exe is None:
            raise TerminalUnavailable("cannot open a terminal: the open command is missing")
        # Open it in the terminal the user is in (it has their folder permissions);
        # otherwise in the default app for .command files.
        bundle = _mac_terminal()
        cmds = [[exe, *(["-b", bundle] if bundle else []), str(script)]]
        osascript = shutil.which("osascript")
        if bundle == ITERM and osascript:
            lines = [a for line in ITERM_SCRIPT for a in ("-e", line)]
            cmds.insert(0, [osascript, *lines, f"exec {shlex.quote(str(script))}"])
        return cmds
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise TerminalUnavailable("cannot open a terminal: no display "
                                  "(DISPLAY and WAYLAND_DISPLAY are not set)")
    for name, flag in LINUX_TERMINALS:
        exe = shutil.which(name)
        if exe:
            return [[exe, flag, str(script)]]
    names = ", ".join(name for name, _ in LINUX_TERMINALS)
    raise TerminalUnavailable(f"cannot open a terminal: none of {names} is installed")


def _label(cmd: list) -> str:
    """What the user should look for, for the command that started the script."""
    name = Path(cmd[0]).name
    if name == "osascript":
        return "a new iTerm tab"
    if name != "open":
        return f"a new {name} window"
    if ITERM in cmd:
        return "iTerm (answer its question to run the script)"
    if "com.apple.Terminal" in cmd:
        return "a new Terminal window"
    return "the default app for .command files"


def _launch(cmds: list) -> "tuple[subprocess.Popen | None, list]":
    """Start the first command that works; returns its process (Linux) and the command."""
    if sys.platform == "darwin":
        failures = []
        for cmd in cmds:
            name = Path(cmd[0]).name
            timeout = OSASCRIPT_TIMEOUT if name == "osascript" else 30
            try:
                r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True,
                                   timeout=timeout)
            except subprocess.TimeoutExpired:
                failures.append(f"{name} timed out")
                continue
            if r.returncode == 0:
                return None, cmd
            detail = r.stderr.decode("utf-8", "replace").strip() or f"exit code {r.returncode}"
            failures.append(f"{name} failed: {detail}")
        raise TerminalUnavailable("cannot open a terminal: " + "; ".join(failures))
    # A terminal emulator runs until its window closes: do not wait for it.
    proc = subprocess.Popen(cmds[0], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    return proc, cmds[0]


def _wait_started(script: Path, proc: "subprocess.Popen | None", name: str) -> None:
    deadline = time.monotonic() + START_TIMEOUT
    while script.exists():
        code = proc.poll() if proc is not None else None
        if code:
            raise TerminalUnavailable(f"cannot open a terminal: {name} exited with code {code}")
        if time.monotonic() >= deadline:
            hint = ("; check the terminal for a question, or which app opens .command files"
                    if sys.platform == "darwin" else "")
            raise TerminalUnavailable(
                f"no terminal ran the session within {START_TIMEOUT:g} s{hint}")
        time.sleep(0.1)


def open_session(folder: Path, agent: str) -> str:
    """Open a new terminal window in `folder` that runs `agent`.

    Returns, once the terminal has run the script, where it runs (for example "a new iTerm
    window"); raises TerminalUnavailable otherwise.
    """
    sessions = config_dir() / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".command", dir=sessions)
    script = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(script_text(folder, agent))
        script.chmod(0o700)
        proc, cmd = _launch(_commands(script))
        _wait_started(script, proc, Path(cmd[0]).name)
        return _label(cmd)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise TerminalUnavailable(f"cannot open a terminal: {e}") from e
    finally:
        # Already gone when the terminal ran it; otherwise nothing will run it now.
        script.unlink(missing_ok=True)
