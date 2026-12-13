"""Open a terminal window in a project folder that runs the user's coding agent.

macOS: a self-deleting .command script, opened with `open` (no Automation permission needed).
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
    # The agent runs in the user's interactive login shell, so their PATH from ~/.zshrc and
    # the like applies; the window then stays open in that shell. csh and tcsh take -l only
    # as their sole flag, so they run the agent without it (-c still reads ~/.cshrc).
    q = shlex.quote(agent)
    return ("#!/bin/sh\n"
            'rm -f "$0"\n'
            f"cd {shlex.quote(str(folder))} || exit 1\n"
            'shell="${SHELL:-/bin/sh}"\n'
            'case "${shell##*/}" in\n'
            f'  csh|tcsh) "$shell" -c {q} ;;\n'
            f'  *) "$shell" -l -i -c {q} ;;\n'
            "esac\n"
            'exec "$shell" -l\n')


def _command(script: Path) -> list:
    if sys.platform == "darwin":
        exe = shutil.which("open")
        if exe is None:
            raise TerminalUnavailable("cannot open a terminal: the open command is missing")
        return [exe, str(script)]
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise TerminalUnavailable("cannot open a terminal: no display "
                                  "(DISPLAY and WAYLAND_DISPLAY are not set)")
    for name, flag in LINUX_TERMINALS:
        exe = shutil.which(name)
        if exe:
            return [exe, flag, str(script)]
    names = ", ".join(name for name, _ in LINUX_TERMINALS)
    raise TerminalUnavailable(f"cannot open a terminal: none of {names} is installed")


def _launch(cmd: list) -> "subprocess.Popen | None":
    if sys.platform == "darwin":
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        if r.returncode != 0:
            detail = r.stderr.decode("utf-8", "replace").strip() or f"exit code {r.returncode}"
            raise TerminalUnavailable(f"cannot open a terminal: open failed: {detail}")
        return None
    # A terminal emulator runs until its window closes: do not wait for it.
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def _wait_started(script: Path, proc: "subprocess.Popen | None", name: str) -> None:
    deadline = time.monotonic() + START_TIMEOUT
    while script.exists():
        code = proc.poll() if proc is not None else None
        if code:
            raise TerminalUnavailable(f"cannot open a terminal: {name} exited with code {code}")
        if time.monotonic() >= deadline:
            hint = "; check that .command files open in Terminal" if sys.platform == "darwin" else ""
            raise TerminalUnavailable(
                f"no terminal ran the session within {START_TIMEOUT:g} s{hint}")
        time.sleep(0.1)


def open_session(folder: Path, agent: str) -> None:
    """Open a new terminal window in `folder` that runs `agent`.

    Returns once the terminal has run the script; raises TerminalUnavailable otherwise.
    """
    sessions = config_dir() / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".command", dir=sessions)
    script = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(script_text(folder, agent))
        script.chmod(0o700)
        cmd = _command(script)
        _wait_started(script, _launch(cmd), Path(cmd[0]).name)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise TerminalUnavailable(f"cannot open a terminal: {e}") from e
    finally:
        # Already gone when the terminal ran it; otherwise nothing will run it now.
        script.unlink(missing_ok=True)
