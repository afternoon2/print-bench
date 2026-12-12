# print-bench — Design

Date: 2026-12-12 · Status: draft for approval
Replaces the earlier desktop-app design (dropped as too heavy).

## Intent

Designing 3D prints with an AI agent driving FreeCAD works, but each project is
set up by hand and the outputs (`.FCStd`, `.stl`, `.3mf`) have no history. The
user works in Claude Code (mostly the desktop app, one session per project
folder). print-bench adds repeatable project setup, automatic per-turn history
and meaningful versions **without a GUI**: a Claude Code plugin around a
portable core that other agent tools can also use.

## Goals

- One command to create a project; one to list projects.
- Automatic history in Claude Code: one git commit per agent turn.
- Explicit versions (semver tags) of the whole project; several models per project.
- Printer limits travel with each project and constrain designs.
- The FreeCAD MCP server ships inside this repo and runs on FreeCAD's bundled
  Python: no `uv`, pip, Node or other package manager.
- The core (CLI + skill + MCP server) works from any agent tool or a terminal.

## Non-goals

- Any GUI, 3D preview, slicing, sending jobs to printers.
- Guaranteed automatic history in tools other than Claude Code (best effort there).
- Undoing a single turn; deleting or renaming models.
- Git remotes, push, LFS.
- Windows (macOS first; Linux should work but is untested).
- Importing existing hand-made project folders.

## Anti-goals

- The user has to run git commands or understand branches/tags.
- The plugin's hooks slow down or change anything in sessions that aren't print
  projects. (The FreeCAD MCP tools are available in every session on purpose, for
  ad-hoc FreeCAD work — my call.)
- Requiring installs beyond FreeCAD and git.

## Approaches considered

- **Desktop app (Tauri)** — dropped: too much UI work for the value.
- **Skill only** — no automatic history (skills can't run on events), no MCP bundling.
- **Plugin around a portable core (chosen)** — CLI + skill + MCP server are
  tool-agnostic; the Claude Code plugin adds slash commands, the history hook and
  one-step install.

Where Claude runs: **one session per project folder** (user's choice). `/print-new`
and `/print-list` work from any session; everything else acts on the session's
folder.

## Design

### 1. Repository layout

```
.claude-plugin/plugin.json        # plugin manifest
.claude-plugin/marketplace.json   # repo is its own marketplace
bin/printbench                    # sh launcher → finds Python, runs printbench.cli
printbench/                       # Python package, stdlib only: the core CLI
  cli.py  config.py  project.py  gitops.py  versions.py  agents_md.py
mcp/freecad_mcp/                  # MCP server (moved from the freecad-mcp repo)
mcp/run                           # sh launcher for the MCP server
freecad_addon/                    # bridge addon, copied into FreeCAD's Mod folder
skills/print-design/SKILL.md      # portable workflow skill
commands/print-*.md               # Claude Code slash commands
hooks/hooks.json                  # UserPromptSubmit + Stop hooks
.mcp.json                         # registers the FreeCAD MCP server
tests/                            # unittest, stdlib only
README.md
```

### 2. Runtime: Python from FreeCAD

`bin/printbench` and `mcp/run` are POSIX `sh` launchers that pick an interpreter:
1. `$PRINTBENCH_PYTHON` if set;
2. FreeCAD's bundled Python (macOS: `/Applications/FreeCAD.app/Contents/Resources/bin/python`;
   also the FreeCAD path saved in config);
3. `python3` on PATH if ≥ 3.10.
Otherwise print a clear error naming FreeCAD. All Python code is stdlib-only.
Git is called as the system `git` binary (macOS prompts to install the command-line
tools the first time).

### 3. Global config

`~/.config/printbench/config.json`:
```json
{
  "projects_dir": "~/Documents/3D Prints",
  "freecad_app": "/Applications/FreeCAD.app",
  "default_printer": "Prusa MK4",
  "printers": [{
    "name": "Prusa MK4",
    "build_volume_mm": [250, 210, 220],
    "nozzle_mm": 0.4,
    "clearance_mm": 0.2,
    "multi_material": false,
    "filaments": ["PLA", "PETG"]
  }]
}
```
Defaults: nozzle 0.4, clearance 0.2, filaments `["PLA"]`, multi-material false.
Supported filaments: PLA, PETG, ABS, ASA, TPU, PA, PC. Min wall = 2 × nozzle.

### 4. Project layout

```
<projects_dir>/<slug>/
  AGENTS.md                 # generated at creation: printer limits, materials, rules
  CLAUDE.md                 # "@AGENTS.md"
  .gitattributes            # *.FCStd *.stl *.3mf binary
  .gitignore                # .DS_Store, *.FCBak, *.FCStd1
  .printbench/project.json  # name, printer snapshot, models [{name, folder, filament}]
  <model-folder>/<model-folder>.FCStd | .stl | .3mf
```
- Slug: transliterate to ASCII, lowercase, non-alphanumerics → `-`, trimmed.
  "Uchwyt na śmieci" → `uchwyt-na-smieci`. Empty slug → error.
- The printer profile is **copied** into the project at creation; later edits to
  the global config don't change existing projects.
- A project is recognised by `.printbench/project.json` in the folder.

### 5. `AGENTS.md` (generated)

Project name; printer section (build volume, nozzle, min wall, clearance,
multi-material); one material line per supported filament (PETG/PA/PC: +0.1 mm
clearance; ABS/ASA: ~0.6% shrink, avoid large flat areas; TPU: walls ≥ 1.2 mm);
rules:
- Each model lives in its own folder; ask which model to work on if unclear; for
  a new model, run `printbench model add "<name>" --filament <F>` first.
- Only change files inside that model's folder.
- Finish every change by calling the `export_model` MCP tool.
- Never run git commands; use `printbench`.
- If your tool doesn't run print-bench hooks automatically, run
  `printbench commit-turn` at the end of each turn.

### 6. Versions and history (git model)

- `main` holds only saved versions. Each version is an annotated tag `X.Y.Z`
  (no `v`) on `main`; the user's note is the tag message. First version `1.0.0`.
- **Work in progress** = one hidden branch `wip/<unix-seconds>`. It is created
  automatically by the first `commit-turn` that finds changes while on `main`
  (changes are carried onto the new branch). At most one `wip/*` per project.
- **Turn commits**: one per turn, only if files changed. Message = first line of
  the user's prompt (≤ 72 chars, cut on a character boundary) when captured,
  else `Turn: <changed paths>`.
- **Save version**: commit pending changes, then a merge commit on `main`
  (parents: main tip, wip tip; tree: wip tip) with message `Version X.Y.Z`, then
  annotated tag, delete branch, back on `main`. Version must be newer than the
  latest tag.
- **Suggested number**: a model folder present in wip but not on `main` → next
  major; otherwise next minor. User may choose patch or any higher number.
- **Discard**: back to `main`, remove untracked non-ignored files, delete branch.
- **Restore** `<model> <version>`: start/continue work in progress, replace that
  model's folder with its content at the tag, commit `Restore <model> from X.Y.Z`.
  Other models untouched; history never rewritten.
- `.printbench/project.json` is tracked, so adding a model is part of the work in
  progress and disappears on discard.

### 7. CLI: `printbench`

All subcommands print plain text for humans/agents and exit non-zero with a one-line
error on failure.

| Command | Where | Does |
|---|---|---|
| `setup [--projects-dir D] [--freecad-app P]` | anywhere | writes config, installs/updates bridge addon, symlinks `printbench` into `~/.local/bin` |
| `printer add/list/remove` | anywhere | manage printer profiles (flags per field) |
| `new "<name>" [--printer P]` | anywhere | create project in `projects_dir`, `git init -b main`, scaffold, commit `Create project <name>`; prints path |
| `list` | anywhere | table: name, latest version, models, work-in-progress flag |
| `model add "<name>" --filament F` | project | create folder, add to project.json (filament must be supported) |
| `status` | project | latest version, work in progress (turn count, changed models), suggested version |
| `commit-turn [--prompt-file F]` | project | turn commit as in §6; silent no-op outside a project |
| `save-version [X.Y.Z] [--note N]` | project | as in §6; without a number uses the suggestion |
| `discard` | project | as in §6 |
| `restore <model> <X.Y.Z>` | project | as in §6 |
| `versions` | project | list versions newest first: number, date, note, models added |
| `open-in-slicer <model> [X.Y.Z]` | project | open the `.3mf` (from a tag: extracted to a temp dir) with the default app |

### 8. Claude Code plugin

- **Commands** (markdown prompts that run `printbench` and present the result):
  `/print-setup` (asks questions, then runs `setup` + `printer add`), `/print-new`,
  `/print-list`, `/print-status`, `/print-save-version` (shows suggestion, asks
  for number + note, then saves), `/print-discard` (confirms first),
  `/print-restore`, `/print-versions`, `/print-slicer`.
- **Hooks**:
  - `UserPromptSubmit` → saves the prompt to `.git/printbench-prompt` (inside
    `.git`, so never committed).
  - `Stop` → `printbench commit-turn --prompt-file .git/printbench-prompt`.
  - Both exit immediately (0, no output) when the folder isn't a print-bench
    project; the `sh` check happens before Python starts.
- **MCP**: `.mcp.json` registers `printbench-freecad` → `${CLAUDE_PLUGIN_ROOT}/mcp/run`
  (distinct name, so its tools never collide with the standalone `freecad` server).
- **Skill**: `skills/print-design/SKILL.md` — the workflow in §5–§6 in agent
  terms, plus FreeCAD modelling tips (parametric bodies, verify with screenshots).
  Portable: other tools can load it, or just rely on `AGENTS.md`.
- **Before discard/restore** the commands tell the agent to close the model's
  document in FreeCAD (via MCP) so FreeCAD can't later overwrite restored files.

### 9. MCP server and bridge

- **Coexists with the standalone `freecad-mcp`** (user decision). The user keeps
  their `freecad` server and `Mod/freecad_mcp` addon; print-bench ships its own
  copy of the code (tools `run_python`, `get_screenshot`, `get_scene`,
  `run_headless`, `connection_status`, same behaviour) plus the additions below.
  The two codebases are maintained separately; no automatic syncing.
- `AGENTS.md` and the skill tell the agent to use the `printbench-freecad` tools
  in print projects (only they have `export_model`).
- New tool `export_model(folder)` *(my call: documents are bound by file path)*.
  Target file: `<project>/<folder>/<folder>.FCStd`, where `<project>` is the MCP
  server's cwd (the session folder). The bridge looks for an open document whose
  file is that path; if none and the active document is unsaved (no file name),
  it saves the active one there; if the active document belongs to another file,
  it refuses with a clear error naming both. Then it saves, and exports: `.stl` =
  all visible solids merged into one mesh; `.3mf` = one object per visible body.
  Fails outside a print-bench project.
- New bridge RPC `close_document(path)` used before discard/restore.
- Bridge addon installed as `Mod/printbench_bridge` on port **9876** (env
  `PRINTBENCH_PORT`), so it can coexist with the standalone freecad-mcp addon.
- `setup` copies the addon and tells the user to restart FreeCAD.

### 10. Staying in sync after plugin updates *(my call)*

- `~/.local/bin/printbench` is a small stub script (not a symlink). It reads the
  current plugin path from `~/.config/printbench/install.json` and execs it.
- A `SessionStart` hook runs `printbench sync` (fast, silent when nothing to do):
  rewrites `install.json` with the current `${CLAUDE_PLUGIN_ROOT}`, and if the
  installed bridge addon's version file differs from the bundled one, copies the
  new addon and prints one line asking the user to restart FreeCAD.

### 11. Install (README)

```
/plugin marketplace add afternoon2/print-bench
/plugin install print-bench@print-bench
/print-setup
```
Other tools: clone the repo, run `bin/printbench setup`, register `mcp/run` as an
MCP server, point the tool at `skills/print-design/SKILL.md`.

## Left to the builder

- Internal module boundaries inside `printbench/`.
- Exact wording of command prompts and the skill, within the rules above.
- Output formatting of `list`, `status`, `versions`.
- Test layout (stdlib `unittest`, temp git repos).
