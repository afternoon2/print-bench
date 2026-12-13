import os
import shutil
from pathlib import Path

from printbench.config import load_config
from printbench.errors import PrintbenchError

STANDARD_APPS = ["/Applications/FreeCAD.app", "~/Applications/FreeCAD.app"]
_COMMANDS = ("freecad", "FreeCAD", "freecadcmd", "FreeCADCmd")


def _expand(p) -> Path:
    return Path(os.path.expanduser(str(p)))


def find_freecad(standard: "list | None" = None) -> "Path | None":
    """FreeCAD's location: the configured app, a standard app folder, or a command on PATH."""
    try:
        configured = [load_config().freecad_app]
    except PrintbenchError:
        configured = []
    apps = configured + list(STANDARD_APPS if standard is None else standard)
    for app in apps:
        path = _expand(app)
        if path.is_dir():
            return path
    for name in _COMMANDS:
        found = shutil.which(name)
        if found:
            return Path(found)
    return None
