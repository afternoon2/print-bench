"""Undo parts of the setup, so that setup can ask for them again. Deletes no files."""
import os

from printbench.config import DEFAULT_FREECAD_APP, DEFAULT_PROJECTS_DIR, load_config, save_config
from printbench.install import forget_freecad


def describe() -> list:
    """The current setup, one line for each part that reset() can change."""
    cfg = load_config()
    names = [f"{p.name} (default)" if p.name == cfg.default_printer else p.name
             for p in cfg.printers]
    return [f"Printers: {', '.join(names) or 'none'}",
            f"FreeCAD location: {cfg.freecad_app}",
            f"Projects folder: {cfg.projects_dir}"]


def reset(printers: bool = False, freecad: bool = False, projects_dir: bool = False) -> list:
    """Put the selected parts back to their defaults. Return the lines to show."""
    cfg = load_config()
    lines = []
    if printers:
        names = ", ".join(p.name for p in cfg.printers)
        lines.append(f"Removed printers: {names}" if names else "No printers to remove")
        cfg.printers, cfg.default_printer = [], None
    if freecad:
        previous = cfg.freecad_app if cfg.freecad_app != DEFAULT_FREECAD_APP else None
        lines.append(f"FreeCAD location: {DEFAULT_FREECAD_APP}"
                     + (f" (was {previous})" if previous else ""))
        forget_freecad(previous)  # before the config loses it
        cfg.freecad_app = DEFAULT_FREECAD_APP
    if projects_dir:
        line = f"Projects folder: {DEFAULT_PROJECTS_DIR}"
        if os.path.expanduser(cfg.projects_dir) != os.path.expanduser(DEFAULT_PROJECTS_DIR):
            line += f" (was {cfg.projects_dir}). Your projects are still in the old folder."
        lines.append(line)
        cfg.projects_dir = DEFAULT_PROJECTS_DIR
    save_config(cfg)
    return lines
