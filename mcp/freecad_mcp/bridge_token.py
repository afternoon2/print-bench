"""The shared token the FreeCAD bridge requires on every request.

Same file and rules as the addon's freecad_addon/printbench_auth.py (the two folders
cannot import each other): <config dir>/bridge-token, mode 0600, 64 hex characters;
whichever side runs first creates it.
"""

import os
import re
import secrets
import time

TOKEN_HEADER = "X-Printbench-Token"
_TOKEN_RE = re.compile(r"[0-9a-f]{64,}")
_READ_WAIT = 2.0  # seconds to wait for a token file the other side is still writing


def token_path():
    base = os.environ.get("PRINTBENCH_CONFIG_DIR") or os.path.join(
        os.path.expanduser("~"), ".config", "printbench")
    return os.path.join(base, "bridge-token")


def load_or_create_token(path=None):
    """Return the shared token, creating the file (mode 0600) if it does not exist yet."""
    path = path or token_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return _read_token(path)
    token = secrets.token_hex(32)
    with os.fdopen(fd, "w", encoding="ascii") as fh:
        fh.write(token + "\n")
    return token


def _read_token(path):
    deadline = time.monotonic() + _READ_WAIT
    while True:
        with open(path, encoding="ascii", errors="replace") as fh:
            token = fh.read().strip()
        if _TOKEN_RE.fullmatch(token):
            return token
        if time.monotonic() >= deadline:
            raise ValueError(f"Bad print-bench bridge token in {path}; "
                             "delete the file and restart FreeCAD")
        time.sleep(0.05)
