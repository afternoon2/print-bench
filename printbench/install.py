import json
import os
import shutil
import sys
from pathlib import Path

from printbench.config import config_dir, load_config, save_config

RESTART_LINE = "Restart FreeCAD to load the print-bench bridge."

_STUB = """#!/bin/sh
# Written by 'printbench setup'. Finds the print-bench plugin and runs it.
cfg="${PRINTBENCH_CONFIG_DIR:-$HOME/.config/printbench}"
root=$(sed -n 's/.*"plugin_root": *"\\(.*\\)".*/\\1/p' "$cfg/install.json" 2>/dev/null)
if [ -z "$root" ] || [ ! -x "$root/bin/printbench" ]; then
    echo "print-bench moved; run /print-bench:setup or 'printbench setup' again" >&2
    exit 1
fi
exec "$root/bin/printbench" "$@"
"""


def mod_dir() -> Path:
    env = os.environ.get("PRINTBENCH_FREECAD_MOD")
    if env:
        return Path(env)
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "FreeCAD" / "Mod"
    return Path.home() / ".local" / "share" / "FreeCAD" / "Mod"


def bin_dir() -> Path:
    env = os.environ.get("PRINTBENCH_BIN_DIR")
    return Path(env) if env else Path.home() / ".local" / "bin"


def _version(folder: Path) -> "str | None":
    try:
        return (folder / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return None


def install_addon(plugin_root: Path) -> bool:
    src = Path(plugin_root) / "freecad_addon"
    dest = mod_dir() / "printbench_bridge"
    # FreeCAD loads every entry in Mod/, so the temp copy lives beside Mod, not in it.
    tmp = mod_dir().parent / ".printbench_bridge.new"
    for stale in (tmp, mod_dir() / ".printbench_bridge.new"):
        if stale.exists():
            shutil.rmtree(stale)
    bundled = _version(src)
    if bundled is not None and _version(dest) == bundled:
        return False
    mod_dir().mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    if dest.exists():
        shutil.rmtree(dest)
    tmp.rename(dest)
    return True


def write_stub(plugin_root: Path) -> Path:
    config_dir().mkdir(parents=True, exist_ok=True)
    # One key per line and non-ASCII kept literal: the stub reads plugin_root with sed.
    (config_dir() / "install.json").write_text(
        json.dumps({"plugin_root": str(plugin_root)}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    bin_dir().mkdir(parents=True, exist_ok=True)
    stub = bin_dir() / "printbench"
    stub.write_text(_STUB, encoding="utf-8")
    stub.chmod(0o755)
    return stub


def setup(plugin_root: Path, projects_dir: "str | None", freecad_app: "str | None") -> list:
    cfg = load_config()
    if projects_dir:
        cfg.projects_dir = projects_dir
    if freecad_app:
        cfg.freecad_app = os.path.expanduser(freecad_app)
    save_config(cfg)
    lines = []
    copied = install_addon(plugin_root)
    stub = write_stub(plugin_root)
    lines.append(f"Installed {stub}")
    if copied:
        lines.append(f"Installed FreeCAD bridge in {mod_dir() / 'printbench_bridge'}")
        lines.append(RESTART_LINE)
    else:
        lines.append("FreeCAD bridge is up to date.")
    on_path = str(bin_dir()) in os.environ.get("PATH", "").split(os.pathsep)
    if not on_path:
        lines.append(f"{bin_dir()} is not on your PATH; add it to use 'printbench' directly.")
    return lines


def sync(plugin_root: Path) -> list:
    write_stub(plugin_root)
    return [RESTART_LINE] if install_addon(plugin_root) else []
