"""Headless FreeCAD execution via the freecadcmd console binary."""

import os
import shutil
import subprocess
import tempfile

_MACOS_DEFAULT = "/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd"


def find_freecadcmd():
    from_env = os.environ.get("PRINTBENCH_FREECADCMD")
    if from_env:
        return from_env
    on_path = shutil.which("freecadcmd")
    if on_path:
        return on_path
    if os.path.exists(_MACOS_DEFAULT):
        return _MACOS_DEFAULT
    return None


def _text(output):
    """TimeoutExpired keeps the partial output as bytes, even with text=True."""
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return output or ""


def run_headless(script, freecadcmd=None, timeout=60):
    binary = freecadcmd or find_freecadcmd()
    if not binary:
        return {
            "ok": False,
            "returncode": -1,
            "stdout": "",
            "stderr": ("freecadcmd not found. Set PRINTBENCH_FREECADCMD to its "
                       "path or install FreeCAD."),
        }

    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False, encoding="utf-8")
    try:
        tmp.write(script)
        tmp.close()
        try:
            proc = subprocess.run(
                [binary, tmp.name],
                capture_output=True, text=True, timeout=timeout,
            )
        except FileNotFoundError:
            return {"ok": False, "returncode": -1, "stdout": "",
                    "stderr": f"freecadcmd not found: {binary}"}
        except subprocess.TimeoutExpired as exc:
            return {"ok": False, "returncode": -1, "stdout": _text(exc.stdout),
                    "stderr": f"Timed out after {timeout}s"}
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    finally:
        os.unlink(tmp.name)
