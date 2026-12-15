# Standard project structure (issue #6) — design

Status: approved 2026-12-15.

## Why
A new project has no set place for the user's input files, so the agent invents one
(`inspo/`, `photos/`, ...), and FreeCAD files and exports are mixed in one folder per model.

## Layout of new projects (`"format": 2` in `.printbench/project.json`)
```
AGENTS.md  CLAUDE.md
README.md           # project name and a few sentences on what the project is about
in/                 # the user's input: photos, .3mf, .stl, notes. The agent only reads it.
src/<model>/        # <model>.FCStd and the agent's other working files
out/<model>/        # <model>.stl, <model>.3mf
```
- `in/`, `src/` and `out/` exist from the start (each holds a `.gitkeep`).
- `README.md` starts with the name and one generic line. `AGENTS.md` tells the agent to replace
  that line with a few sentences once it knows what the project is about, and to add nothing else.

## Approaches
1. **`src/<model>/` and `out/<model>/`** (picked): every file has one owning model, so `restore`
   brings back a model with its extra files and variants.
2. Files directly in `src/` and `out/`: simpler to browse, but the owner of a variant is unclear.
3. `<model>/{in,src,out}`: does not match the issue; inputs often serve several models.

## Behaviour
- `export_model` writes the `.FCStd` to `src/<model>/` and the exports to `out/<model>/`.
  The MCP server creates the output folder, so the FreeCAD addon does not change.
- `status`, `restore` and `open-in-slicer` treat `src/<model>/` and `out/<model>/` as one model.
  `status` shows changes in `in/` as one entry, `in/`.
- `in/` is part of the history, but `discard` keeps it exactly as it is on disk.
  If only `in/` changed, there is nothing to discard.

## Existing projects
`"format": 1` projects keep `<model>/<model>.*`, and every command keeps working on them.
Opening an old version reads the layout from that version's own `project.json`. `restore` refuses
a version whose format differs from the project's.

## Non-goals
Migrating existing projects; changing `AGENTS.md` in existing projects.
