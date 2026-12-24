_MATERIALS = {
    "PLA": "- PLA: default rules above.",
    "PETG": "- PETG: add 0.1 mm to the fit clearance.",
    "ABS": "- ABS: expect ~0.6% shrinkage; avoid large flat areas that warp.",
    "ASA": "- ASA: expect ~0.6% shrinkage; avoid large flat areas that warp.",
    "TPU": "- TPU: walls at least 1.2 mm; avoid fine details and bridges.",
    "PA": "- PA: add 0.1 mm to the fit clearance; prone to warping.",
    "PC": "- PC: add 0.1 mm to the fit clearance; prone to warping.",
}


def _num(v) -> str:
    return f"{round(v, 2):.2f}".rstrip("0").rstrip(".")


def render_readme(meta) -> str:
    return f"# {meta.name}\n\n3D-printable models designed in FreeCAD.\n"


def render_agents_md(meta) -> str:
    p = meta.printer
    x, y, z = (_num(d) for d in p.build_volume_mm)
    materials = "\n".join(_MATERIALS[f] for f in p.filaments)
    return f"""# {meta.name}

3D-printable models designed in FreeCAD. This project is managed by print-bench.

## Printer: {p.name}
- Build volume: {x} × {y} × {z} mm. Every part must fit, or be split into parts that do.
- Nozzle: {_num(p.nozzle_mm)} mm. Minimum wall thickness: {_num(p.min_wall_mm())} mm.
- Fit clearance: {_num(p.clearance_mm)} mm between parts that slot or press together.
- Multi-material: {"yes" if p.multi_material else "no"}.

## Materials
{materials}

## Folders
- `in/`: the user's input (photos, sketches, `.3mf`, `.stl`, notes). Look here before you design. Only read it; never change, move or delete anything in it.
- `src/<model>/`: the model's `.FCStd` and your other working files (scripts, notes).
- `out/<model>/`: the model's exports (`.stl`, `.3mf`).
- `README.md`: the project name and a few sentences on what the project is about. Replace the generic line once you know what the user wants. Add nothing else.

## Rules
- Each model has its own folder in `src/` and in `out/`. If it's unclear which model to work on, ask.
- For a new model, first run `printbench model add "<name>" --filament <FILAMENT>`.
- Only change `README.md` and files in the current model's `src/<model>/` and `out/<model>/`. Create no other folders in the project folder.
- Model each part in the orientation it prints in: Z up, a flat side down.
- Use the `printbench-freecad` MCP tools. Before you export, call `check_printability`: fix every `fail`; fix each `warn` or tell the user about it. Finish every change by calling `export_model`.
- Never run git commands; use `printbench` (`status`, `save-version`, `discard`, `restore`, `versions`).
- If your tool does not run print-bench hooks automatically, run `printbench commit-turn` at the end of each turn.
"""
