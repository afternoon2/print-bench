---
name: print-design
description: Use when designing or changing a 3D-printable model in a print-bench project (a folder with .printbench/project.json) using FreeCAD.
---

# Designing 3D prints in a print-bench project

## Before you start
- Read `AGENTS.md` in the project folder. It lists the printer's build volume, nozzle, minimum wall, fit clearance and material rules. Keep every design within them.
- Look in `in/` for the user's input (photos, sketches, `.3mf`, `.stl`, notes). Only read it; never change, move or delete anything in it.
- Each model has two folders: `src/<folder>/` for `<folder>.FCStd` and your other working files, and `out/<folder>/` for the exports. If it is unclear which model the user means, ask.
- Older projects (no `src/` and `out/`; `"format": 1` in `.printbench/project.json`) keep all files of a model in `<folder>/`. Keep that layout there.
- `README.md` holds the project name and a few sentences on what the project is about. Replace the generic line once you know what the user wants. Add nothing else.
- For a new model run `printbench model add "<name>" --filament <FILAMENT>` first. Only change `README.md` and files in the current model's folders.

## Modelling
- Use the `printbench-freecad` MCP tools (`run_python`, `get_screenshot`, `get_scene`, `run_headless`, `connection_status`, `export_model`). Only this server has `export_model`.
- Model parametrically: named sketches and spreadsheet or property values for key dimensions, so they are easy to change later. Prefer one body per printable part.
- Check your work with `get_screenshot` and `get_scene` after each significant step.
- Parts that fit together get the clearance from `AGENTS.md`. Walls are never thinner than the minimum wall.
- Finish every change by calling `export_model` with the model's folder name. It saves the `.FCStd` in `src/<folder>/` and writes the `.stl` and `.3mf` to `out/<folder>/`.

## History and versions
- Never run git commands. print-bench keeps the history.
- Each turn that changes files becomes one commit on a work-in-progress branch. Saved versions are numbered `X.Y.Z`, starting at `1.0.0`.
- Commands for the user: `printbench status`, `printbench save-version`, `printbench discard`, `printbench restore`, `printbench versions`, `printbench list`, `printbench open-in-slicer`.
- Before `discard` or `restore`, close the model's document with `close_model`, so FreeCAD cannot overwrite the files.
- Work in the project folder itself, never in a git worktree (no worktree isolation): history only runs there, on `main` or the work-in-progress branch. If `printbench status` warns that automatic history is off, tell the user why and ask them to reopen the project folder.
- Outside Claude Code, hooks do not run. Run `printbench commit-turn` at the end of each turn.
