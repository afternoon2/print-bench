import glob
import os
import re
import shutil
from pathlib import Path

from printbench.config import load_config
from printbench.errors import PrintbenchError

# Glob patterns; a renamed app ("FreeCAD 1.0.app") counts. Exact names come first.
STANDARD_APPS = ["/Applications/FreeCAD.app", "~/Applications/FreeCAD.app",
                 "/Applications/FreeCAD*.app", "~/Applications/FreeCAD*.app"]
_COMMANDS = ("freecad", "FreeCAD", "freecadcmd", "FreeCADCmd")
_VERSION = re.compile(r"\d+(?:\.\d+)*")


def _expand(p) -> Path:
    return Path(os.path.expanduser(str(p)))


def _glob_pattern(pattern) -> str:
    """The pattern with a leading ~ expanded; the home folder's own [, *, ? match literally."""
    text = str(pattern)
    if not text.startswith("~"):
        return text
    head, sep, tail = text.partition("/")
    return glob.escape(os.path.expanduser(head)) + sep + tail


def _version_key(path: str) -> tuple:
    """Sort key: the first version number in the app's name, compared as numbers, then the name."""
    name = os.path.basename(path)
    m = _VERSION.search(name)
    version = tuple(int(n) for n in m.group().split(".")) if m else ()
    return version, name


def find_freecad(standard: "list | None" = None) -> "Path | None":
    """FreeCAD's location: the configured app, a standard app folder, or a command on PATH."""
    try:
        configured = [load_config().freecad_app]
    except PrintbenchError:
        configured = []
    for app in configured:
        path = _expand(app)
        if path.is_dir():
            return path
    for pattern in STANDARD_APPS if standard is None else standard:
        # The newest version wins: "FreeCAD 1.10.app" over "FreeCAD 1.9.app".
        matches = [p for p in glob.glob(_glob_pattern(pattern)) if os.path.isdir(p)]
        if matches:
            return Path(max(matches, key=_version_key))
    for name in _COMMANDS:
        found = shutil.which(name)
        if found:
            return Path(found)
    return None
