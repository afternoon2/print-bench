import glob
import os
import shutil
from pathlib import Path

from printbench.config import load_config
from printbench.errors import PrintbenchError

# Glob patterns; a renamed app ("FreeCAD 1.0.app") counts. Exact names come first.
STANDARD_APPS = ["/Applications/FreeCAD.app", "~/Applications/FreeCAD.app",
                 "/Applications/FreeCAD*.app", "~/Applications/FreeCAD*.app"]
_COMMANDS = ("freecad", "FreeCAD", "freecadcmd", "FreeCADCmd")


def _expand(p) -> Path:
    return Path(os.path.expanduser(str(p)))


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
        # The last match in sorted order is the newest: "FreeCAD 1.1.app" after "FreeCAD 1.0.app".
        matches = [p for p in sorted(glob.glob(str(_expand(pattern)))) if os.path.isdir(p)]
        if matches:
            return Path(matches[-1])
    for name in _COMMANDS:
        found = shutil.which(name)
        if found:
            return Path(found)
    return None
