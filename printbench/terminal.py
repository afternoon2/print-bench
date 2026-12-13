"""Open a terminal window in a project folder that runs the user's coding agent.

macOS: a self-deleting .command script, opened with `open` (no Automation permission needed).
Linux: the first terminal emulator found on PATH.
"""
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from printbench.config import config_dir, load_config
from printbench.errors import PrintbenchError


class TerminalUnavailable(PrintbenchError):
    pass


LINUX_TERMINALS = (("x-terminal-emulator", "-e"), ("gnome-terminal", "--"),
                   ("konsole", "-e"), ("xterm", "-e"))


def resolve(folder: str, agent: "str | None") -> "tuple[Path, str]":
    """The project folder and the agent command, from the arguments or the config."""
    path = Path(os.path.expanduser(folder)).resolve()
    if not (path / ".printbench" / "project.json").is_file():
        raise PrintbenchError(f"Not a print-bench project: {path}")
    agent = (agent or load_config().agent_command or "").strip()
    if not agent:
        raise PrintbenchError("No coding agent set. Run: printbench setup --agent-command "
                              "'<command>' (for example claude, codex or gemini), or pass --agent")
    return path, agent


def manual_line(folder: Path, agent: str) -> str:
    """The shell line that does the same by hand."""
    return f"cd {shlex.quote(str(folder))} && {agent}"


def script_text(folder: Path, agent: str) -> str:
    # The agent runs in the user's interactive login shell, so their PATH from ~/.zshrc and
    # the like applies; the window then stays open in that shell.
    shell = '"${SHELL:-/bin/sh}"'
    return ("#!/bin/sh\n"
            'rm -f "$0"\n'
            f"cd {shlex.quote(str(folder))} || exit 1\n"
            f"{shell} -l -i -c {shlex.quote(agent)}\n"
            f"exec {shell} -l\n")


def _command(script: Path) -> list:
    if sys.platform == "darwin":
        exe = shutil.which("open")
        if exe is None:
            raise TerminalUnavailable("no terminal available")
        return [exe, str(script)]
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        for name, flag in LINUX_TERMINALS:
            exe = shutil.which(name)
            if exe:
                return [exe, flag, str(script)]
    raise TerminalUnavailable("no terminal available")


def open_session(folder: Path, agent: str) -> None:
    """Open a new terminal window in `folder` that runs `agent`."""
    sessions = config_dir() / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".command", dir=sessions)
    script = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(script_text(folder, agent))
        script.chmod(0o700)
        cmd = _command(script)
        if sys.platform == "darwin":
            r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
            if r.returncode != 0:
                raise TerminalUnavailable("no terminal available")
        else:
            # A terminal emulator runs until its window closes: do not wait for it.
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    except (OSError, subprocess.TimeoutExpired):
        script.unlink(missing_ok=True)
        raise TerminalUnavailable("no terminal available")
    except PrintbenchError:
        script.unlink(missing_ok=True)
        raise
