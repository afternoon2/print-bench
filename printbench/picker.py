"""The operating system's folder dialog: osascript on macOS, zenity on Linux."""
import os
import shutil
import subprocess
import sys

from printbench.errors import PrintbenchError


class PickerCancelled(PrintbenchError):
    pass


class PickerUnavailable(PrintbenchError):
    pass


# Less than setup's 10-minute Bash timeout, so the dialog closes before the caller gives up.
TIMEOUT_S = 540


def _applescript_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _command(prompt: str) -> list:
    if sys.platform == "darwin":
        exe = shutil.which("osascript")
        if exe is None:
            raise PickerUnavailable("no folder picker available")
        script = (f"POSIX path of (choose folder with prompt {_applescript_string(prompt)} "
                  "default location (path to documents folder))")
        return [exe, "-e", script]
    exe = shutil.which("zenity")
    if exe is None or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise PickerUnavailable("no folder picker available")
    return [exe, "--file-selection", "--directory", f"--title={prompt}"]


def pick_folder(prompt: str, timeout: float = TIMEOUT_S) -> str:
    """Show the folder dialog and return the chosen folder's path."""
    cmd = _command(prompt)
    try:
        # On timeout, run() kills the dialog's process, which closes the dialog.
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise PickerUnavailable("the folder dialog timed out")
    except OSError:
        raise PickerUnavailable("no folder picker available")
    stderr = r.stderr.decode("utf-8", errors="replace")
    if r.returncode != 0:
        cancelled = "-128" in stderr if sys.platform == "darwin" else r.returncode == 1
        if cancelled:
            raise PickerCancelled("cancelled")
        raise PickerUnavailable("no folder picker available")
    try:
        path = r.stdout.decode("utf-8")
    except UnicodeDecodeError:
        raise PickerUnavailable("the chosen folder's name is not UTF-8; type its path instead")
    path = path.strip("\r\n")
    if len(path) > 1:
        path = path.rstrip("/")
    if not path:
        raise PickerCancelled("cancelled")
    return path
