import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from printbench.config import DEFAULT_FREECAD_APP, config_dir, load_config, save_config
from printbench.errors import PrintbenchError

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


# freecadcmd prints a banner; the marker finds our line among it.
_ASK_MARK = "PRINTBENCH_USER_DIR="
_ASK = f"import FreeCAD;print({_ASK_MARK!r} + FreeCAD.getUserAppDataDir())"
_ASK_TIMEOUT = 20  # seconds; stays below the SessionStart hook's 30 s timeout
_VERSIONED = re.compile(r"v([0-9]+)-([0-9]+)")  # FreeCAD >= 1.1: v1-1, v1-2, ...


def _freecad_data_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "FreeCAD"
    return Path.home() / ".local" / "share" / "FreeCAD"


def _newest_versioned(data: Path):
    """The v<major>-<minor> folder with the highest version in `data`, or None."""
    best = None
    try:
        entries = list(data.iterdir())
    except OSError:
        return None
    for entry in entries:
        m = _VERSIONED.fullmatch(entry.name)
        if m and entry.is_dir():
            key = (int(m[1]), int(m[2]))
            if best is None or key > best[0]:
                best = (key, entry)
    return best[1] if best else None


def _freecadcmd():
    try:
        app = load_config().freecad_app
    except PrintbenchError:
        app = DEFAULT_FREECAD_APP
    bundled = Path(os.path.expanduser(app)) / "Contents" / "Resources" / "bin" / "freecadcmd"
    if bundled.is_file() and os.access(bundled, os.X_OK):
        return str(bundled)
    return shutil.which("freecadcmd") or shutil.which("FreeCADCmd")


def _ask_freecad():
    """FreeCAD's own user Mod folder (getUserAppDataDir()/Mod), or None."""
    exe = _freecadcmd()
    if exe is None:
        return None
    try:
        r = subprocess.run([exe, "-c", _ASK], stdin=subprocess.DEVNULL, capture_output=True,
                           encoding="utf-8", errors="replace", timeout=_ASK_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in r.stdout.splitlines():
        if line.startswith(_ASK_MARK) and line[len(_ASK_MARK):].strip():
            return Path(line[len(_ASK_MARK):].strip()) / "Mod"
    return None


def _outdated(cached: Path) -> bool:
    """A newer versioned FreeCAD folder appeared since FreeCAD was asked (an upgrade)."""
    data = _freecad_data_dir()
    newest = _newest_versioned(data)
    user = cached.parent
    if newest is None or user == newest:
        return False
    if user == data:
        return True
    m = _VERSIONED.fullmatch(user.name)
    newest_key = tuple(int(g) for g in _VERSIONED.fullmatch(newest.name).groups())
    return user.parent == data and m is not None and (int(m[1]), int(m[2])) < newest_key


def mod_dir(refresh: bool = False) -> Path:
    """FreeCAD's user Mod folder, in this order: env PRINTBENCH_FREECAD_MOD; FreeCAD's
    own answer (cached in install.json; `refresh` asks again); the newest v<X>-<Y> data
    folder; the legacy unversioned data folder."""
    env = os.environ.get("PRINTBENCH_FREECAD_MOD")
    if env:
        return Path(env)
    cached = None if refresh else _read_install().get("mod_dir")
    if isinstance(cached, str) and cached and not _outdated(Path(cached)):
        return Path(cached)
    asked = _ask_freecad()
    if asked is not None:
        _write_install({**_read_install(), "mod_dir": str(asked)})
        return asked
    data = _freecad_data_dir()
    return (_newest_versioned(data) or data) / "Mod"


def bin_dir() -> Path:
    env = os.environ.get("PRINTBENCH_BIN_DIR")
    return Path(env) if env else Path.home() / ".local" / "bin"


def _version(folder: Path) -> "str | None":
    try:
        return (folder / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return None


def install_addon(plugin_root: Path, mod: "Path | None" = None) -> bool:
    mod = mod or mod_dir()
    src = Path(plugin_root) / "freecad_addon"
    dest = mod / "printbench_bridge"
    # FreeCAD loads every entry in Mod/, so the temp copy lives beside Mod, not in it.
    tmp = mod.parent / ".printbench_bridge.new"
    for stale in (tmp, mod / ".printbench_bridge.new"):
        if stale.exists():
            shutil.rmtree(stale)
    bundled = _version(src)
    if bundled is not None and _version(dest) == bundled:
        return False
    mod.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    if dest.exists():
        shutil.rmtree(dest)
    tmp.rename(dest)
    return True


def _read_install() -> dict:
    try:
        data = json.loads((config_dir() / "install.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_install(data: dict) -> None:
    config_dir().mkdir(parents=True, exist_ok=True)
    # One key per line and non-ASCII kept literal: the stub reads plugin_root with sed.
    (config_dir() / "install.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _has_good_python(app: str) -> bool:
    """True if lib/find-python.sh would accept this FreeCAD's Python."""
    check = "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)"
    try:
        r = subprocess.run([f"{app}/Contents/Resources/bin/python", "-c", check],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=_ASK_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def forget_freecad(previous: "str | None") -> None:
    """Drop the cached Mod folder, so that mod_dir() asks FreeCAD again.

    `previous` is the location that the config loses. lib/find-python.sh reads it as a last
    resort: that FreeCAD can have the only Python that runs printbench. For the same reason,
    a location without a good Python (a wrong path, for example) does not replace a saved one.
    """
    before = _read_install()
    data = {k: v for k, v in before.items() if k != "mod_dir"}
    if previous and ("previous_freecad_app" not in data or _has_good_python(previous)):
        data["previous_freecad_app"] = previous
    if data != before:
        _write_install(data)


def write_stub(plugin_root: Path) -> Path:
    _write_install({**_read_install(), "plugin_root": str(plugin_root)})
    bin_dir().mkdir(parents=True, exist_ok=True)
    stub = bin_dir() / "printbench"
    stub.write_text(_STUB, encoding="utf-8")
    stub.chmod(0o755)
    return stub


def setup(plugin_root: Path, projects_dir: "str | None", freecad_app: "str | None",
          agent_command: "str | None" = None) -> list:
    cfg = load_config()
    if agent_command is not None:
        cfg.agent_command = agent_command.strip() or None  # an empty value clears it
    if projects_dir:
        cfg.projects_dir = projects_dir
    if freecad_app:
        cfg.freecad_app = os.path.expanduser(freecad_app)
    save_config(cfg)
    lines = []
    mod = mod_dir(refresh=True)
    copied = install_addon(plugin_root, mod)
    stub = write_stub(plugin_root)
    lines.append(f"Installed {stub}")
    if copied:
        lines.append(f"Installed FreeCAD bridge in {mod / 'printbench_bridge'}")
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
