---
name: print-design
description: Use when designing or changing a 3D-printable model in a print-bench project (a folder with .printbench/project.json) using FreeCAD.
---

# Designing 3D prints in a print-bench project

## Before you start
- Read `AGENTS.md` in the project folder. It lists the build volume, nozzle, minimum wall, fit clearance and material rules of the printer. Keep every design within these limits.
- Look in `in/` for the user's input (photos, sketches, `.3mf`, `.stl`, notes). Only read these files. Never change, move or delete anything in `in/`.
- Each model has two folders. `src/<folder>/` contains `<folder>.FCStd` and your other working files. `out/<folder>/` contains the exports.
- If it is not clear which model the user means, ask the user.
- Older projects keep all files of a model in `<folder>/`. These projects have no `src/` and `out/`, and have `"format": 1` in `.printbench/project.json`. Keep that layout in these projects.
- `README.md` contains the project name and a few sentences about the project. When you know what the user wants, replace the generic line. Add nothing else.
- For a new model, run `printbench model add '<name>' --filament <FILAMENT>` before you do other work on it. Write each `'` in the name as `'\''`.
- Change only `README.md` and the files in the folders of the current model.

## Modelling
- Use the `printbench-freecad` MCP tools: `run_python`, `get_screenshot`, `get_scene`, `run_headless`, `connection_status`, `check_printability`, `export_model`, `close_model`. Only this server has `export_model`.
- Make parametric models. Use named sketches. Use spreadsheet or property values for key dimensions. Then the dimensions are easy to change later.
- Prefer one body for each printable part.
- Model each part in the orientation in which it prints. Z points up. Put a flat side of the part down.
- After each significant step, check your work with `get_screenshot` and `get_scene`.
- For parts that fit together, use the clearance from `AGENTS.md`. Never make a wall thinner than the minimum wall.
- Before you export, call `check_printability` with the folder name of the model. It gives `pass`, `warn` or `fail` for each check, with values and positions.
  - Fix each `fail`. If you cannot fix it, tell the user about it.
  - Fix each `warn`, or tell the user about it.
  - After you fix a problem, call `check_printability` again.
- At the end of every change, call `export_model` with the folder name of the model. It saves the `.FCStd` in `src/<folder>/`. It writes the `.stl` and `.3mf` to `out/<folder>/`.

## History and versions
- Never run git commands. print-bench keeps the history.
- Each turn that changes files becomes one commit on a work-in-progress branch. Saved versions have numbers in the form `X.Y.Z`. The numbers start at `1.0.0` by default.
- Commands for the user: `printbench status`, `printbench save-version`, `printbench discard`, `printbench restore`, `printbench versions`, `printbench list`, `printbench open-in-slicer`.
- Before `discard` or `restore`, close the document of the model with `close_model`. Then FreeCAD cannot overwrite the files.
- Work in the project folder itself. Never work in a git worktree. Never use worktree isolation. History runs only in the project folder, on `main` or on the work-in-progress branch.
- If `printbench status` warns that automatic history is off, tell the user why. Ask the user to open the project folder again.
- Outside Claude Code, hooks do not run. There, run `printbench commit-turn` at the end of each turn.
