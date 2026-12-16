import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from printbench.config import Config, Printer, save_config

REPO = Path(__file__).resolve().parent.parent
_ENV_KEYS = ("PRINTBENCH_CONFIG_DIR", "PRINTBENCH_FREECAD_MOD", "PRINTBENCH_BIN_DIR")


class TempEnv:
    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.projects_dir = self.root / "projects"
        self._saved = {k: os.environ.get(k) for k in _ENV_KEYS}
        os.environ["PRINTBENCH_CONFIG_DIR"] = str(self.root / "config")
        os.environ["PRINTBENCH_FREECAD_MOD"] = str(self.root / "mod")
        os.environ["PRINTBENCH_BIN_DIR"] = str(self.root / "bin")
        return self

    def __exit__(self, *exc):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._tmp.cleanup()
        return False


def make_printer(**overrides) -> Printer:
    d = dict(name="Test MK4", build_volume_mm=[250, 210, 220], filaments=["PLA", "TPU"])
    d.update(overrides)
    return Printer(**d)


def write_config(env, printers):
    cfg = Config(
        projects_dir=str(env.projects_dir),
        freecad_app="/Applications/FreeCAD.app",
        default_printer=printers[0].name if printers else None,
        printers=list(printers),
    )
    save_config(cfg)
    return cfg


def make_legacy(project):
    """Turn a new project without models into one made before format 2, saved on main."""
    for name in ("in", "src", "out"):
        shutil.rmtree(project.root / name)
    (project.root / "README.md").unlink()
    project.meta.format = 1
    project.save_meta()
    project.git.commit_all("Legacy layout")


def run_cli(*args, cwd=None):
    env = {**os.environ, "PRINTBENCH_PYTHON": sys.executable}
    return subprocess.run(
        [str(REPO / "bin" / "printbench"), *args],
        cwd=cwd, env=env, capture_output=True, text=True,
    )
