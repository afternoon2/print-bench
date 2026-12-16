"""Undo parts of the setup, so that setup can ask for them again. Deletes no files."""
from printbench.config import DEFAULT_FREECAD_APP, DEFAULT_PROJECTS_DIR, load_config, save_config
from printbench.install import forget_mod_dir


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
        line = f"FreeCAD location: {DEFAULT_FREECAD_APP}"
        if cfg.freecad_app != DEFAULT_FREECAD_APP:
            line += f" (was {cfg.freecad_app})"
        lines.append(line)
        cfg.freecad_app = DEFAULT_FREECAD_APP
    if projects_dir:
        line = f"Projects folder: {DEFAULT_PROJECTS_DIR}"
        if cfg.projects_dir != DEFAULT_PROJECTS_DIR:
            line += f" (was {cfg.projects_dir}). Your projects are still in the old folder."
        lines.append(line)
        cfg.projects_dir = DEFAULT_PROJECTS_DIR
    save_config(cfg)
    if freecad:
        forget_mod_dir()
    return lines
