# print-bench Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Claude Code plugin plus portable core (`printbench` CLI, skill, FreeCAD MCP server) that gives agent-driven 3D-print projects one-command setup, automatic per-turn git history and semver versions.

**Architecture:** A stdlib-only Python package `printbench/` holds all logic and shells out to the system `git`. POSIX `sh` launchers pick FreeCAD's bundled Python. The FreeCAD MCP server and bridge addon are copied from the user's `freecad-mcp` repo, renamed, moved to port 9876 and extended with `export_model`/`close_document`. Plugin files (commands, hooks, skill, manifests) are thin wrappers over the CLI.

**Tech Stack:** Python ≥ 3.10 standard library only (`argparse`, `json`, `subprocess`, `unicodedata`, `unittest`, `tempfile`, `xmlrpc`), POSIX sh, system git, Claude Code plugin format.

**Spec:** `docs/superpowers/specs/2026-12-12-print-bench-plugin-design.md`

## Global Constraints

- No third-party Python packages, no pip/uv/Node. Stdlib only. Python ≥ 3.10.
- Git only via the `git` binary (`subprocess.run([...], check=...)`, never `shell=True`).
- Config: `~/.config/printbench/config.json` (override dir with env `PRINTBENCH_CONFIG_DIR`).
- Defaults: projects_dir `~/Documents/3D Prints`, freecad_app `/Applications/FreeCAD.app`, nozzle `0.4`, clearance `0.2`, filaments `["PLA"]`, multi_material `false`. Min wall = 2 × nozzle.
- Supported filaments: `PLA, PETG, ABS, ASA, TPU, PA, PC`.
- Project marker: `<project>/.printbench/project.json` (`format: 1`).
- Model files: `<folder>/<folder>.FCStd`, `.stl`, `.3mf`.
- `.gitattributes`: `*.FCStd binary`, `*.stl binary`, `*.3mf binary`. `.gitignore`: `.DS_Store`, `*.FCBak`, `*.FCStd1`.
- Branches: `main`; work in progress `wip/<unix-seconds>`, at most one. Tags: annotated `X.Y.Z`, no `v`; first `1.0.0`.
- Turn commit message: first line of prompt, ≤ 72 chars (character boundary); fallback `Turn: <changed paths, comma-separated>` (also ≤ 72).
- Never rewrite history: no force-moving `main`, no tag deletion.
- Bridge addon: `Mod/printbench_bridge`, port `9876` (env `PRINTBENCH_PORT`). Never touch `Mod/freecad_mcp`.
- MCP server name in the plugin: `printbench-freecad`.
- Hooks always exit 0 and print nothing outside print-bench projects; errors go to `.git/printbench-hook.log`, never block the session.
- Test command: `python3 -m unittest discover -s tests -t . -v` from repo root.

## Review Focus

1. **No git identity configured** → commits/tags still succeed as `printbench <printbench@localhost>`. (Task 2)
2. **Names with Polish characters that don't decompose** ("Półka łazienkowa") → slug `polka-lazienkowa`; symbol-only names → error, nothing written. (Task 1)
3. **Hook in a non-project folder, or the CLI crashing inside the hook** → exit 0, no stdout; in a project the error is appended to `.git/printbench-hook.log`. (Task 7)
4. **Another tool edited files on `main` without starting work** → `save-version`/`restore` first move those changes onto a new wip branch instead of losing or committing them to `main`. (Tasks 3, 4)
5. **`export_model` when FreeCAD's active document belongs to a different file/project** → refuses, names both paths, writes nothing. (Task 6)

---

## File Structure

```
.claude-plugin/plugin.json  .claude-plugin/marketplace.json  .mcp.json
bin/printbench            # sh launcher for the CLI
mcp/run                   # sh launcher for the MCP server
lib/find-python.sh        # shared interpreter discovery, sourced by both launchers
printbench/__init__.py    # __version__ = "0.1.0"
printbench/__main__.py    # python -m printbench → cli.main()
printbench/cli.py         # argparse dispatch, error → exit 1 + one line
printbench/errors.py      # PrintbenchError
printbench/slug.py        # slugify
printbench/config.py      # Printer, Config, load/save, printer CRUD
printbench/agents_md.py   # render_agents_md
printbench/gitops.py      # Git wrapper (run, identity, branches, tags, trees)
printbench/project.py     # ProjectMeta, create_project, open_project, add_model, find_project
printbench/versions.py    # Version, suggest
printbench/work.py        # commit_turn, status, save_version, discard, restore
printbench/history.py     # list_versions, list_projects, open_in_slicer
printbench/install.py     # setup, sync, stub, addon copy
mcp/freecad_mcp/          # copied server (+ export tools)
freecad_addon/            # copied addon (+ RPCs, VERSION file, port 9876)
hooks/hooks.json  hooks/run-hook   # one sh entry point for all hook events
commands/*.md
skills/print-design/SKILL.md
tests/helpers.py  tests/test_*.py
README.md
```

---

### Task 1: Package, launcher, slug, config and printers

**Files:**
- Create: `lib/find-python.sh`, `bin/printbench`, `printbench/{__init__,__main__,cli,errors,slug,config}.py`, `.gitignore` (`__pycache__/`, `*.pyc`)
- Test: `tests/helpers.py`, `tests/test_slug.py`, `tests/test_config.py`, `tests/test_launcher.py`

**Interfaces:**
- Produces:
  - `class PrintbenchError(Exception)` — message is the one-line user-facing error.
  - `slugify(name: str) -> str` — NFKD + drop combining marks + map `ł→l Ł→L ø→o Ø→O đ→d Đ→D ß→ss æ→ae Æ→AE œ→oe Œ→OE`; lowercase; runs of non-`[a-z0-9]` → `-`; trim `-`; empty → `PrintbenchError("Name must contain letters or digits")`.
  - `FILAMENTS = ("PLA","PETG","ABS","ASA","TPU","PA","PC")`
  - `@dataclass Printer: name: str; build_volume_mm: list[float]; nozzle_mm: float = 0.4; clearance_mm: float = 0.2; multi_material: bool = False; filaments: list[str] = ["PLA"]` with `min_wall_mm() -> float`, `validate() -> None` (name non-empty; 3 dims > 0; nozzle > 0; clearance ≥ 0; filaments non-empty and ⊆ FILAMENTS), `to_dict()`, `from_dict(d)`.
  - `@dataclass Config: projects_dir: str; freecad_app: str; default_printer: str | None; printers: list[Printer]` with `printer(name: str | None) -> Printer` (None → default; unknown → error).
  - `config_dir() -> Path` (env `PRINTBENCH_CONFIG_DIR` else `~/.config/printbench`), `load_config() -> Config` (missing file → defaults, no printers), `save_config(cfg) -> None` (pretty JSON, creates dir).
  - CLI: `printbench --version`; `printbench printer add NAME --volume X Y Z [--nozzle N] [--clearance C] [--filaments PLA,PETG] [--multi-material] [--default]`; `printer list`; `printer remove NAME`. First printer added becomes default.
  - `lib/find-python.sh` defines `find_python` that echoes the first of: `$PRINTBENCH_PYTHON`; `<freecad_app>/Contents/Resources/bin/python` (freecad_app from config if present via a `sed` on config.json, else default); `python3` if `sys.version_info >= (3,10)`; else prints `print-bench needs FreeCAD (or Python 3.10+). Install FreeCAD from https://www.freecad.org/downloads.php` to stderr and returns 1.
  - `bin/printbench`: resolves its own real directory (follows symlinks), sources `lib/find-python.sh`, `exec "$PY" -m printbench "$@"` with `PYTHONPATH` set to the repo root.
  - `tests/helpers.py`: `TempEnv` context manager creating a temp root and setting env `PRINTBENCH_CONFIG_DIR=<root>/config`, `PRINTBENCH_FREECAD_MOD=<root>/mod`, `PRINTBENCH_BIN_DIR=<root>/bin` (restored on exit), exposing `.root` and `.projects_dir` (`<root>/projects`); `write_config(env, printers: list[Printer])` saves a config using `env.projects_dir`; `make_printer(**overrides) -> Printer` (`"Test MK4"`, `[250,210,220]`, filaments `["PLA","TPU"]`); `run_cli(*args, cwd=None) -> CompletedProcess` running `bin/printbench` with `PRINTBENCH_PYTHON=sys.executable`.

- [ ] **Step 1: Write failing tests**
  - `test_slug.py`: `"Uchwyt na śmieci" → "uchwyt-na-smieci"`; `"Półka łazienkowa" → "polka-lazienkowa"`; `"  Paper -- Towel  Stand!! " → "paper-towel-stand"`; `"!!!"` and `""` raise `PrintbenchError`.
  - `test_config.py`: defaults (`nozzle 0.4`, `clearance 0.2`, `["PLA"]`, `False`); `min_wall_mm` 0.4→0.8 and 0.6→1.2 (`assertAlmostEqual`); validate rejects zero dim, empty name, unknown filament `"WOOD"`, empty filaments; missing config file → `projects_dir == "~/Documents/3D Prints"` and no printers; save/load round trip; `printer(None)` returns default; unknown name raises.
  - `test_launcher.py`: `run_cli("--version").stdout.strip() == "0.1.0"`; `run_cli("printer","add","MK4","--volume","250","210","220","--filaments","PLA,PETG")` then `printer list` output contains `MK4` and `PLA, PETG` and `(default)`; `printer add` with `--filaments WOOD` exits 1 with a single stderr line.
- [ ] **Step 2: Run** `python3 -m unittest discover -s tests -t . -v` → FAIL (modules missing).
- [ ] **Step 3: Implement** the files above. `chmod +x bin/printbench`.
- [ ] **Step 4: Run** the same command → PASS.
- [ ] **Step 5: Commit** `feat: printbench package, launcher, config and printers`

---

### Task 2: Git wrapper, AGENTS.md, project creation, models

**Files:**
- Create: `printbench/{gitops,agents_md,project}.py`; Modify: `printbench/cli.py`
- Test: `tests/test_agents_md.py`, `tests/test_project.py`

**Interfaces:**
- Consumes: `Printer`, `Config`, `load_config`, `slugify`, `PrintbenchError`, `FILAMENTS`
- Produces:
  - `class Git(root: Path)`: `run(*args, check=True) -> str` (stdout stripped; on failure raise `PrintbenchError("git <args>: <stderr first line>")`); identity: if `git config user.email` is empty, every commit/tag call adds `-c user.name=printbench -c user.email=printbench@localhost`; `init_main()`; `commit_all(message: str) -> bool` (`add -A`; returns False if nothing staged); `current_branch() -> str`; `wip_branch() -> str | None`; `has_changes() -> bool` (non-ignored); `tags() -> list[str]`; `show(rev_path: str) -> bytes`.
  - `render_agents_md(meta: ProjectMeta) -> str` — exact copy below.
  - `@dataclass ModelMeta: name: str; folder: str; filament: str`
  - `@dataclass ProjectMeta: format: int; name: str; slug: str; printer: Printer; models: list[ModelMeta]` (+ `to_dict/from_dict`)
  - `class Project(root: Path, meta: ProjectMeta)` with `git -> Git`, `save_meta()`, `model(name_or_folder) -> ModelMeta | None`.
  - `create_project(cfg: Config, name: str, printer_name: str | None) -> Project` — slug; error `"Project folder already exists: <path>"` if it exists (nothing written); writes `AGENTS.md`, `CLAUDE.md` (`@AGENTS.md\n`), `.gitattributes`, `.gitignore`, `.printbench/project.json`; `git init -b main`; commit `Create project <name>`. On any failure after creating the folder, remove that folder.
  - `open_project(path: Path) -> Project`; `find_project(start: Path) -> Project | None` (walks up to `/`).
  - `add_model(project, name: str, filament: str) -> ModelMeta` — slug folder; errors: `Model already exists: <name>`, `Filament <F> not supported by <printer>`; creates folder, appends meta, `save_meta` (no commit — the next turn commit records it).
  - CLI: `new NAME [--printer P]` prints the created path on stdout; `model add NAME --filament F` (filament defaults to `PLA`), run inside a project (else error `Not inside a print-bench project`).

`AGENTS.md` copy (numbers without trailing zeros, round to 2 decimals first):
```
# <name>

3D-printable models designed in FreeCAD. This project is managed by print-bench.

## Printer: <printer name>
- Build volume: <X> × <Y> × <Z> mm. Every part must fit, or be split into parts that do.
- Nozzle: <n> mm. Minimum wall thickness: <2n> mm.
- Fit clearance: <c> mm between parts that slot or press together.
- Multi-material: <yes|no>.

## Materials
<one line per printer filament, in printer order>

## Rules
- Each model lives in its own folder. If it's unclear which model to work on, ask.
- For a new model, first run `printbench model add "<name>" --filament <FILAMENT>`.
- Only change files inside the current model's folder.
- Use the `printbench-freecad` MCP tools. Finish every change by calling `export_model`.
- Never run git commands; use `printbench` (`status`, `save-version`, `discard`, `restore`, `versions`).
- If your tool does not run print-bench hooks automatically, run `printbench commit-turn` at the end of each turn.
```
Material lines: `- PLA: default rules above.` · `- PETG: add 0.1 mm to the fit clearance.` · `- ABS: expect ~0.6% shrinkage; avoid large flat areas that warp.` · `- ASA: expect ~0.6% shrinkage; avoid large flat areas that warp.` · `- TPU: walls at least 1.2 mm; avoid fine details and bridges.` · `- PA: add 0.1 mm to the fit clearance; prone to warping.` · `- PC: add 0.1 mm to the fit clearance; prone to warping.`

- [ ] **Step 1: Write failing tests**
  - `test_agents_md.py`: with `make_printer()` contains `"250 × 210 × 220 mm"`, `"Minimum wall thickness: 0.8 mm"`, `"- TPU: walls at least 1.2 mm"`, not `"- PETG:"`, `"Multi-material: no."`, `"printbench-freecad"`, `"export_model"`, `"printbench commit-turn"`; all seven material lines equal the copy above when all filaments are enabled.
  - `test_project.py`:
    - `create_writes_scaffold_and_commits_on_main`: files exist; `git rev-parse --abbrev-ref HEAD == "main"`; last message `Create project Paper Towel Stand`; no tags; `git status --porcelain` empty.
    - `create_refuses_existing_folder`: pre-existing folder with one file → error; folder still has exactly that file.
    - `create_without_git_identity`: env `GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_SYSTEM=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`, HOME=tempdir → succeeds; author `printbench <printbench@localhost>`.
    - `gitignore_ignores_backups`: `git check-ignore` succeeds for `m/m.FCBak`, `m/m.FCStd1`, `.DS_Store`.
    - `add_model_creates_folder_and_meta`; `add_model_rejects_duplicate`; `add_model_rejects_unsupported_filament` (`PETG` with printer `["PLA","TPU"]`).
    - `find_project_walks_up` from `<project>/vertical`; returns None in a plain tempdir.
    - CLI: `run_cli("new","Cable Clip")` in a TempEnv with one printer prints `<projects_dir>/cable-clip`; `run_cli("model","add","x")` outside a project exits 1 with `Not inside a print-bench project`.
- [ ] **Step 2: Run** tests → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** full suite → PASS.
- [ ] **Step 5: Commit** `feat: create projects and models as git repos`

---

### Task 3: Versions, turn commits, status

**Files:**
- Create: `printbench/{versions,work}.py`; Modify: `printbench/cli.py`
- Test: `tests/test_versions.py`, `tests/test_work.py`

**Interfaces:**
- Consumes: `Project`, `Git`, `PrintbenchError`
- Produces:
  - `@dataclass(frozen=True, order=True) Version: major: int; minor: int; patch: int` with `parse(s) -> Version` (exactly `\d+\.\d+\.\d+`, else `PrintbenchError("Version must look like 1.2.0")`) and `__str__`.
  - `suggest(latest: Version | None, model_added: bool) -> Version` — None → `1.0.0`; added → `(M+1).0.0`; else `M.(m+1).0`.
  - `latest_version(project) -> Version | None` (max of tags that parse).
  - `turn_message(prompt: str | None, changed: list[str]) -> str`
  - `ensure_wip(project) -> str` — returns the wip branch; if on `main`, `git switch -c wip/<unix-seconds>` (keeps working changes).
  - `commit_turn(project, prompt: str | None) -> bool` — if nothing changed: False, no branch created. Else `ensure_wip`, commit with `turn_message`.
  - `@dataclass Status: latest: Version | None; wip: str | None; turns: int; changed_models: list[str]; suggested: Version | None; uncommitted: bool`
  - `status(project) -> Status` — `turns` = commits in `main..wip`; `changed_models` = model folders whose tree differs from `main` (or that are new); `suggested` only when wip exists; `model_added` = a folder in wip's `project.json` not in main's.
  - CLI: `commit-turn [--prompt-file F]` (reads F if it exists and deletes it right after reading, so a stale prompt never labels a later turn; outside a project exits 0 silently); `status` prints e.g. `Latest version: 2.1.0` / `Work in progress: 3 turns, changed: vertical` / `Suggested next version: 2.2.0`, or `No work in progress.`

- [ ] **Step 1: Write failing tests**
  - `test_versions.py`: suggest `None→1.0.0`; `2.1.3`+added → `3.0.0`; `2.1.3`+changed → `2.2.0`; parse rejects `"2.0"`, `"v2.0.0"`, `"2.0.0-beta"`, `""`; `Version.parse("2.10.0") > Version.parse("2.9.0")`.
  - `test_work.py`:
    - `first_change_starts_wip`: add model + write `vertical/vertical.stl`; `commit_turn(p, "make the base 5 mm wider\nmore")` → True; branch matches `^wip/\d+$`; last message `make the base 5 mm wider`; `main` unchanged.
    - `no_change_no_commit_no_branch`: fresh project → False; still on `main`.
    - `message_truncated_on_char_boundary`: prompt `"ś" * 100` → message length ≤ 72 chars.
    - `fallback_message_lists_files`: None prompt → `Turn: vertical/vertical.stl`.
    - `second_turn_stays_on_same_wip`; `status_counts_turns_and_models` (2 turns, `changed_models == ["vertical"]`, suggested `1.0.0`).
    - CLI: `commit-turn --prompt-file F` uses F's first line and deletes F; with no changes F is still deleted; `commit-turn` in a plain tempdir exits 0 with empty stdout/stderr.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** full suite → PASS.
- [ ] **Step 5: Commit** `feat: per-turn commits on a work-in-progress branch`

---

### Task 4: Save version, discard, restore

**Files:**
- Modify: `printbench/work.py`, `printbench/cli.py`; Test: `tests/test_work.py`

**Interfaces:**
- Consumes: `commit_turn`, `ensure_wip`, `status`, `latest_version`, `Version`, `suggest`
- Produces:
  - `save_version(project, version: Version | None, note: str | None) -> Version`:
    1. `commit_turn(project, "Final changes")`.
    2. No wip → `PrintbenchError("Nothing to save: no work in progress")`.
    3. `version = version or status.suggested`; must be > `latest_version` else `PrintbenchError("Version must be newer than <latest>")`. Checked after step 1 and before step 4, so a rejected version leaves everything committed on the wip branch (nothing lost, `main` untouched).
    4. `git commit-tree <wip>^{tree} -p main -p <wip> -m "Version X.Y.Z" [-m note]` → `git update-ref refs/heads/main <new> <old-main>` → `git tag -a X.Y.Z -m <note or "Version X.Y.Z"> <new>` → `git switch main` → `git branch -D <wip>`.
  - `discard(project) -> None` — no wip and no changes → `PrintbenchError("Nothing to discard")`; `git switch -f main`; `git clean -fd` (keeps ignored files); delete wip.
  - `restore(project, model: str, version: Version) -> None` — tag must exist (`Version <v> not found`); model must exist in the tag's `project.json` (`Model <m> not in <v>`); `ensure_wip` (pending changes first committed via `commit_turn(project, "Before restore")`); `git rm -r -q --ignore-unmatch <folder>`; `git checkout <tag> -- <folder>`; commit `Restore <model name> from X.Y.Z`.
  - CLI: `save-version [X.Y.Z] [--note N]` prints `Saved version X.Y.Z`; `discard`; `restore MODEL X.Y.Z`.

- [ ] **Step 1: Write failing tests** (in `test_work.py`)
  - `first_save_is_1_0_0`: model + turn → `save_version(p, None, "first")` → tag `1.0.0` annotated with message `first`; on `main`; no wip branches; `git rev-list --parents -n1 main` shows 2 parents; turn commit reachable from tag.
  - `adding_model_suggests_major` (after 1.0.0 add `horizontal` → status.suggested `2.0.0`); `changing_model_suggests_minor` (`2.1.0` after 2.0.0).
  - `save_rejects_not_newer`: after `1.0.0`, change, `save_version(Version(1,0,0))` → error; still on wip; change is committed on wip.
  - `save_picks_up_changes_made_on_main`: write a file while on `main` (no commit-turn) → `save_version` succeeds and the file is in the tag.
  - `discard_restores_main`: add `horizontal`, write file, turn, then an untracked extra file → `discard` → folder gone, `project.json` has no `horizontal`, on `main`, no wip; an ignored `x.FCBak` written before discard still exists.
  - `restore_replaces_only_that_model`: v1 vertical=A; v2 vertical=B + horizontal=H; plus `vertical/extra.txt` added in v2 → `restore(p,"vertical",1.0.0)` → vertical stl == A, `extra.txt` gone, horizontal == H, last message `Restore vertical from 1.0.0`, `status.suggested == 2.1.0`.
  - `restore_unknown_version_errors`; `restore_unknown_model_errors`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** full suite → PASS.
- [ ] **Step 5: Commit** `feat: save versions, discard work, restore models`

---

### Task 5: Version history, project list, open in slicer

**Files:**
- Create: `printbench/history.py`; Modify: `printbench/cli.py`; Test: `tests/test_history.py`

**Interfaces:**
- Produces:
  - `@dataclass VersionInfo: version: Version; date: str /* YYYY-MM-DD */; note: str | None; models: list[str]; added: list[str]`
  - `list_versions(project) -> list[VersionInfo]` — newest first; `models` from the tag's `project.json`; `added` = folders absent from the previous version.
  - `@dataclass ProjectSummary: name: str; path: Path; latest: Version | None; models: list[str]; wip: bool`
  - `list_projects(cfg: Config) -> list[ProjectSummary]` — direct subfolders of `projects_dir` (`~` expanded) with a marker, sorted by name; missing projects_dir → empty list.
  - `open_in_slicer(project, model: str, version: Version | None) -> Path` — current file or extracted from the tag into `tempfile.mkdtemp()`; opener = env `PRINTBENCH_OPEN_CMD` split by spaces, else `open` (macOS) / `xdg-open`; missing file → `No .3mf for <model> in <version|working copy>`.
  - CLI: `versions` (e.g. `2.0.0  2026-12-12  added horizontal  — note`); `list` (columns: name, version or `—`, models comma-separated, `● work in progress` flag); `open-in-slicer MODEL [X.Y.Z]`.

- [ ] **Step 1: Write failing tests**
  - `versions_newest_first_with_added`: 1.0.0 (vertical, note "first"), 2.0.0 (+horizontal) → `[2.0.0, 1.0.0]`, added `["horizontal"]` / `["vertical"]`, note kept.
  - `list_projects_shows_wip_and_versions`: two projects in a temp projects_dir, one with wip → summaries sorted, `wip` flags correct, a plain folder without marker is ignored; missing dir → `[]`.
  - `open_in_slicer_extracts_old_version`: `PRINTBENCH_OPEN_CMD` = a script that copies its argument to a known path → copied bytes equal the 1.0.0 `.3mf`; working tree status clean afterwards.
  - CLI: `list` output contains project names and `● work in progress`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** full suite → PASS.
- [ ] **Step 5: Commit** `feat: version history, project list, open in slicer`

---

### Task 6: FreeCAD MCP server and bridge addon

**Files:**
- Copy from `/Users/jakubantolak/Documents/GitHub/freecad-mcp` (read-only source): `src/freecad_mcp/*.py` → `mcp/freecad_mcp/`; `freecad_addon/*.py` → `freecad_addon/`; its unit tests → `tests/mcp/` (adjust imports).
- Create: `mcp/run`, `freecad_addon/VERSION` (`1`), `freecad_addon/export_logic.py`
- Modify: copied `__main__.py`, `rpc_client.py`, `InitGui.py`, `rpc_server.py`, `core.py`, `tools.py`
- Test: `tests/mcp/test_tools.py` (copied + new), `tests/test_export_logic.py`

**Interfaces:**
- Port: default `9876` everywhere, env `PRINTBENCH_PORT` (replaces `FREECAD_MCP_PORT`; host env `PRINTBENCH_HOST`). Log prefix `[print-bench]`. Server name reported over MCP: `printbench-freecad`.
- `freecad_addon/export_logic.py` (pure, no FreeCAD import):
  `choose_document(docs: list[tuple[str, str]], active: str | None, target: str) -> str` — `docs` = (name, file_name or ""), `active` = active doc name. Returns the doc name to save: the doc whose file equals `target` (normalised abs path); else the active doc if its file is `""`; else raise `ValueError("Active document is <file>, not <target>. Open or create the model's document first.")`; no active doc and no match → `ValueError("No open document for <target>")`.
- New bridge RPCs (in `rpc_server.py`/`core.py`): `export_model(fcstd: str, stl: str, threemf: str) -> dict` — `choose_document`, `saveAs`/`save`, then `Mesh.export(objs, stl)` and `Mesh.export(objs, threemf)` where `objs` = visible objects whose `Shape` has solids; returns `{"ok": True, "files": [...]}` or `{"ok": False, "error": ...}`. `close_document(fcstd: str) -> dict` — closes the doc with that file if open (ok either way).
- New MCP tools in `tools.py`:
  - `export_model(folder: str, project_dir: str | None = None)` — `project_dir` defaults to env `CLAUDE_PROJECT_DIR` (Claude Code sets it for plugin MCP servers), then `os.getcwd()`. Error text (no RPC call) if `<project_dir>/.printbench/project.json` is missing or `folder` isn't a model in it; else RPC with `<project_dir>/<folder>/<folder>.{FCStd,stl,3mf}`.
  - `close_model(folder: str, project_dir: str | None = None)` — same resolution and validation, RPC `close_document`.
- `mcp/run`: sources `lib/find-python.sh`, `exec "$PY" -m freecad_mcp` with `PYTHONPATH=<repo>/mcp`.

- [ ] **Step 1: Copy** the files; rename/port changes; run copied tests → PASS (baseline).
- [ ] **Step 2: Write failing tests**
  - `test_export_logic.py`: match by file wins over active; unsaved active chosen when no match; active belongs to other file → `ValueError` mentioning both paths; nothing open → `ValueError`.
  - `tests/mcp/test_tools.py` (fake client as in copied tests): `project_dir` omitted → taken from env `CLAUDE_PROJECT_DIR`; `export_model` outside a project returns error text and makes no RPC call; unknown folder → error, no call; valid → RPC called with the three absolute paths; `close_model` likewise; default port is 9876.
- [ ] **Step 3: Run** → FAIL. **Step 4: Implement.** **Step 5: Run** full suite → PASS.
- [ ] **Step 6: Commit** `feat: printbench-freecad MCP server and bridge with export_model`

---

### Task 7: Setup, sync and the hook entry point

**Files:**
- Create: `printbench/install.py`, `hooks/run-hook`; Modify: `printbench/cli.py`
- Test: `tests/test_install.py`, `tests/test_hook.py`

**Interfaces:**
- Produces:
  - `mod_dir() -> Path` — env `PRINTBENCH_FREECAD_MOD`, else macOS `~/Library/Application Support/FreeCAD/Mod`, Linux `~/.local/share/FreeCAD/Mod`.
  - `bin_dir() -> Path` — env `PRINTBENCH_BIN_DIR`, else `~/.local/bin`.
  - `install_addon(plugin_root: Path) -> bool` — copies `freecad_addon/` to `mod_dir()/printbench_bridge` when the installed `VERSION` differs or is missing (replace the folder); returns True if copied. Never touches other `Mod` entries.
  - `write_stub(plugin_root: Path) -> Path` — writes `config_dir()/install.json` `{"plugin_root": "..."}` and an executable `bin_dir()/printbench`: `#!/bin/sh` that reads `plugin_root` from install.json (`sed`) and `exec "$root/bin/printbench" "$@"`; if the path is gone, prints `print-bench moved; run /print-bench:setup or 'printbench setup' again` and exits 1.
  - `setup(plugin_root, projects_dir: str | None, freecad_app: str | None) -> list[str]` — updates config fields given, then `install_addon`, `write_stub`; returns human lines (incl. `Restart FreeCAD to load the print-bench bridge.` when copied; `~/.local/bin is not on your PATH` hint when absent from PATH).
  - `sync(plugin_root) -> list[str]` — `write_stub` + `install_addon`; returns `[]` when nothing changed, else the restart line.
  - CLI: `setup [--projects-dir D] [--freecad-app P]`, `sync`, both using the repo root of the running package as plugin_root; `hook-prompt` reads stdin JSON and writes its `prompt` field to `<git-dir>/printbench-prompt`.
  - `hooks/run-hook EVENT` (sh): `dir="${CLAUDE_PROJECT_DIR:-$PWD}"`; for `prompt`/`stop`, if `$dir/.printbench/project.json` is missing → `exit 0` immediately (before Python). `prompt` → `printbench hook-prompt`; `stop` → `printbench commit-turn --prompt-file "$dir/.git/printbench-prompt"`; `session-start` → `printbench sync` (always, output shown). Python stdout/stderr for prompt/stop appended to `$dir/.git/printbench-hook.log`. Always `exit 0`.

- [ ] **Step 1: Write failing tests**
  - `test_install.py` (all dirs via env overrides): first `setup` copies the addon + `VERSION`, writes stub and install.json, returns restart line; second `sync` returns `[]` and doesn't copy; bump bundled `VERSION` in a temp copy of the repo → `sync` copies again; a pre-existing `Mod/freecad_mcp` folder is untouched; stub execs `--version` → `0.1.0`; stub with a missing plugin_root exits 1 with the moved message.
  - `test_hook.py`: `run-hook stop` in a plain tempdir → exit 0, empty stdout/stderr, no files created; in a project with a change and a prompt written via `run-hook prompt` (stdin `{"prompt":"add a lip"}`) → a commit `add a lip` on wip, prompt file removed; with `PRINTBENCH_PYTHON=/nonexistent` in a project → exit 0, no stdout, log file has an entry.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement**, `chmod +x hooks/run-hook`. **Step 4: Run** full suite → PASS.
- [ ] **Step 5: Commit** `feat: setup, sync and hook entry point`

---

### Task 8: Claude Code plugin packaging, skill, commands, README

Facts (Claude Code docs, checked 2026-12-12): manifest `.claude-plugin/plugin.json` (only `name` required); everything else at plugin root; plugin `bin/` is put on the Bash tool's PATH, so `printbench` is callable directly; `hooks/hooks.json` must wrap events in `{"hooks": {...}}`; `${CLAUDE_PLUGIN_ROOT}` and `${CLAUDE_PROJECT_DIR}` are substituted in hook commands, `.mcp.json` command/args/env and command markdown, and exported to hooks and MCP servers, but are **not** set in the Bash tool; plugin commands appear as `/print-bench:<file>`; plugin MCP tools are named `mcp__plugin_print-bench_printbench-freecad__<tool>`; validate with `claude plugin validate .`.

**Files:**
- Create: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.mcp.json`, `hooks/hooks.json`, `commands/{setup,new,list,status,save-version,discard,restore,versions,slicer}.md` (shown as `/print-bench:new` etc.; the plugin name already says print), `skills/print-design/SKILL.md`, `README.md`
- Test: `tests/test_plugin_files.py`

**Interfaces / exact content:**
- `plugin.json`: `{"name": "print-bench", "version": "0.1.0", "description": "Agent-driven 3D print design in FreeCAD with automatic git history and versions.", "author": {"name": "afternoon2"}}`
- `marketplace.json`: `{"name": "print-bench", "owner": {"name": "afternoon2"}, "plugins": [{"name": "print-bench", "source": "./", "description": <same as plugin.json>}]}`
- `.mcp.json`: `{"mcpServers": {"printbench-freecad": {"command": "${CLAUDE_PLUGIN_ROOT}/mcp/run", "args": []}}}`
- `hooks/hooks.json`: `UserPromptSubmit` → `"${CLAUDE_PLUGIN_ROOT}/hooks/run-hook" prompt` (timeout 10), `Stop` → `… stop` (timeout 30), `SessionStart` (matcher `startup|resume`) → `… session-start` (timeout 30). Use exec form (`command` + `args`).
- Commands: each has `description` and, where it takes input, `argument-hint`; `allowed-tools: Bash(printbench *)` (plus the `close_model` MCP tool for discard/restore). Bodies, in order:
  - `setup`: ask the user for projects folder (default `~/Documents/3D Prints`), FreeCAD location (default `/Applications/FreeCAD.app`) and at least one printer (name, build volume, nozzle 0.4, clearance 0.2, filaments, multi-material); run `printbench setup …` and `printbench printer add …`; relay the output (incl. restart-FreeCAD line).
  - `new` (`argument-hint: <project name>`): `printbench new "$ARGUMENTS"` (ask which printer if more than one); then tell the user to start a new session in the printed folder.
  - `list`: inject !`printbench list` and present it.
  - `status`: inject !`printbench status`.
  - `save-version` (`[X.Y.Z] [note]`): run `printbench status`; first make sure the agent's latest change was exported with `export_model`; show the suggested number and ask the user to confirm or change it and add an optional note; run `printbench save-version <v> --note "<note>"`.
  - `discard`: show `printbench status`, ask for explicit confirmation, call `close_model` for each changed model, run `printbench discard`.
  - `restore` (`<model> <X.Y.Z>`): call `close_model` for the model, run `printbench restore`, then tell the user the model is back as work in progress.
  - `versions`: inject !`printbench versions`.
  - `slicer` (`<model> [X.Y.Z]`): run `printbench open-in-slicer`.
- `SKILL.md` frontmatter: `name: print-design`, `description: Use when designing or changing a 3D-printable model in a print-bench project (a folder with .printbench/project.json) using FreeCAD.` Body covers, briefly: read `AGENTS.md` first; one folder per model, ask if unclear, `printbench model add` for new ones; respect printer and material limits; model parametrically and check with `get_screenshot`; always finish with `export_model`; never run git; how versions/work-in-progress work and which `printbench` commands exist; outside Claude Code run `printbench commit-turn` each turn.
- `README.md`: what it is; requirements (FreeCAD, git); install (`claude plugin marketplace add afternoon2/print-bench`, `claude plugin install print-bench@print-bench`, then `/print-bench:setup`); daily flow; command table; other agent tools (clone, `bin/printbench setup`, register `mcp/run` as an MCP server, load `skills/print-design/SKILL.md`, rely on `AGENTS.md`); coexistence with standalone freecad-mcp (port 9876).

- [ ] **Step 1: Write failing tests** `test_plugin_files.py`: all JSON files parse; `plugin.json["name"] == marketplace plugins[0]["name"] == "print-bench"`; every hook command path and `.mcp.json` command (after replacing `${CLAUDE_PLUGIN_ROOT}` with the repo root) exists and is executable; hook events are exactly `UserPromptSubmit`, `Stop`, `SessionStart`; each `commands/*.md` starts with `---` and has a `description`; `SKILL.md` frontmatter has `name: print-design` and a `description`; every `printbench <subcommand>` mentioned in commands/skill is a real CLI subcommand (parse `printbench --help`).
- [ ] **Step 2: Run** → FAIL. **Step 3: Write the files.** **Step 4: Run** full suite → PASS.
- [ ] **Step 5: Validate** `claude plugin validate .` → `Validation passed` (warnings allowed, report them).
- [ ] **Step 6: Commit** `feat: Claude Code plugin packaging, skill and commands`
