"""Tests for the copied FreeCAD MCP server and bridge addon.

The server package lives in <repo>/mcp and the addon is a flat folder of
modules (FreeCAD puts the addon folder itself on sys.path), so put both
folders on sys.path before any test module imports them.
"""

import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent.parent

for _dir in (_REPO / "freecad_addon", _REPO / "mcp"):
    if str(_dir) not in sys.path:
        sys.path.insert(0, str(_dir))
