# Interactive Setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `/print-bench:setup` a guided flow: FreeCAD check, native folder picker, and a brand/model printer picker.

**Architecture:** Three new stdlib-only pieces in the `printbench` package (printer catalog, FreeCAD finder, folder picker), each exposed as a `printbench` subcommand. `commands/setup.md` is rewritten to drive them with the question tool.

**Tech Stack:** Python 3.11 stdlib, `unittest`, `osascript` (macOS) / `zenity` (Linux).

**Spec:** `docs/superpowers/specs/2026-12-13-interactive-setup-design.md`

## Global Constraints

- Stdlib only; no new dependencies.
- New steps run as `printbench …` so `allowed-tools: Bash(printbench:*)` covers them.
- FreeCAD lines are exact: `FreeCAD found in <path>` / `FreeCAD not found, please install it`.
- Defaults: PLA filament, 0.4 mm nozzle, 0.2 mm clearance (clearance is not asked).
- Run tests with: `python3 -m unittest discover -s tests -t .`

## Review Focus

1. Picked folder with spaces or non-ASCII characters → path printed intact. `osascript` returns a trailing `/`, which is stripped. (Task 3: `test_osascript_path_with_spaces`)
2. Free-text printer that matches a catalog model in another case ("prusa mk4s") → preset found, case-insensitive and ignoring extra spaces. (Task 1: `test_lookup_ignores_case_and_spacing`)
3. Configured `freecad_app` with `~` → expanded before checking. (Task 2: `test_configured_path_with_tilde`)
4. User cancels the folder dialog → exit 1 `cancelled`, not a traceback. (Task 3: `test_cancel`)
5. `--preset` plus `--volume` together, or neither → clear error. (Task 1: `test_preset_and_volume_rules`)

---

### Task 1: Printer catalog and `--preset`

**Files:**
- Create: `printbench/catalog.py`
- Modify: `printbench/cli.py` (`_printer_add`, `add_printer_commands`; new `_printer_catalog`)
- Test: `tests/test_catalog.py`

**Interfaces:**
- Produces: `CATALOG: dict[str, dict[str, tuple[float, float, float]]]` (brand → model → X Y Z mm), `lookup(name: str) -> tuple[float, float, float] | None` (`name` is `"<Brand> <Model>"`), and the CLI commands `printbench printer catalog` and `printbench printer add NAME --preset "<Brand> <Model>"`.

- [ ] **Step 1: Write failing tests**

```python
def test_catalog_shape(self):  # 4 brands, each 1-4 models, volumes > 0
    self.assertEqual(list(CATALOG), ["Bambu Lab", "Prusa", "Creality", "Elegoo"])
def test_lookup(self):
    self.assertEqual(lookup("Prusa MK4S"), (250, 210, 220))
    self.assertIsNone(lookup("Voron 2.4"))
def test_lookup_ignores_case_and_spacing(self):
    self.assertEqual(lookup("  prusa   mk4s "), (250, 210, 220))
def test_cli_catalog(self):  # run_cli("printer", "catalog")
    # stdout line: "Bambu Lab: A1 mini, A1, P1S, X1 Carbon"
def test_cli_add_preset(self):  # TempEnv; run_cli("printer","add","Bambu Lab A1","--preset","Bambu Lab A1")
    # load_config().printer("Bambu Lab A1").build_volume_mm == [256, 256, 256]
def test_preset_and_volume_rules(self):
    # --preset + --volume -> rc 1, stderr mentions "not both"
    # neither -> rc 1, stderr mentions "--volume or --preset"
    # unknown preset -> rc 1, stderr "Unknown printer preset: X (run: printbench printer catalog)"
```

- [ ] **Step 2:** Run `python3 -m unittest tests.test_catalog -v`. Expected: FAIL (ImportError).
- [ ] **Step 3: Implement.** `CATALOG` values are the ones in the spec (check them against the makers' spec pages first). `lookup` normalises with `" ".join(s.split()).casefold()`. In `cli.py`, `--volume` loses `required=True`; `_printer_add` resolves the volume from `--preset` and raises `PrintbenchError` for the three cases above.
- [ ] **Step 4:** Run the full suite. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: printer catalog and printer add --preset`.

### Task 2: `printbench find-freecad`

**Files:**
- Create: `printbench/freecad_find.py`
- Modify: `printbench/cli.py` (new `_find_freecad`, registered in `add_install_commands`)
- Test: `tests/test_freecad_find.py`

**Interfaces:**
- Produces: `find_freecad(standard: list[Path] | None = None) -> Path | None` and the CLI command `printbench find-freecad` (exit 0 found / 1 not found).

Search order: configured `load_config().freecad_app` (expanded `~`, must be a dir); `standard` (default `STANDARD_APPS = [/Applications/FreeCAD.app, ~/Applications/FreeCAD.app]`); then `shutil.which` for `freecad`, `FreeCAD`, `freecadcmd`, `FreeCADCmd` (returns that file's path). A config read error counts as "no configured path".

- [ ] **Step 1: Write failing tests** (TempEnv; pass `standard=[]` or temp dirs so the machine's real FreeCAD does not leak in; patch `PATH` to a temp dir)
  - `test_configured_app`: a temp `FreeCAD.app` dir in config → returned.
  - `test_configured_path_with_tilde`: config `freecad_app="~/X.app"`, `HOME` patched to a temp dir that contains `X.app` → returned.
  - `test_standard_location`: config points to a missing path, `standard=[tmp/FreeCAD.app]` → returned.
  - `test_on_path`: an executable `freecadcmd` in the patched `PATH` → returned.
  - `test_not_found` → `None`.
  - `test_cli_lines`: call `cli.main(["find-freecad"])` in-process with `freecad_find.STANDARD_APPS` patched; capture stdout. Expect `FreeCAD found in <path>` with rc 0, and `FreeCAD not found, please install it` with rc 1.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement as described above.
- [ ] **Step 4:** Run the full suite. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: printbench find-freecad`.

### Task 3: `printbench pick-folder`

**Files:**
- Create: `printbench/picker.py`
- Modify: `printbench/cli.py` (new `_pick_folder`, registered in `add_install_commands`)
- Test: `tests/test_picker.py`

**Interfaces:**
- Produces: `pick_folder(prompt: str) -> str`, which raises `PickerCancelled` or `PickerUnavailable` (both subclasses of `PrintbenchError`). The CLI command `printbench pick-folder [--prompt TEXT]` prints the path and exits 0; on cancel it prints `cancelled` to stderr and exits 1; with no picker it prints `no folder picker available` to stderr and exits 2.

macOS (`sys.platform == "darwin"`): run `osascript -e 'POSIX path of (choose folder with prompt "<prompt>" default location (path to documents folder))'`. Escape `\` and `"` in the prompt. A non-zero exit whose stderr contains `-128` means cancelled; any other failure, or a missing `osascript`, means unavailable. Linux: `zenity --file-selection --directory --title=<prompt>`; exit 1 means cancelled; zenity missing or `DISPLAY`/`WAYLAND_DISPLAY` both unset means unavailable. Strip the trailing newline, and strip a trailing `/` unless the path is `/`. Default prompt: `Choose the folder for your print-bench projects`.

- [ ] **Step 1: Write failing tests.** Put fake `osascript`/`zenity` shell scripts in a temp dir and make it the only entry on `PATH`. Patch `sys.platform` (and `DISPLAY` for zenity).
  - `test_osascript_path_with_spaces`: fake prints `/Users/me/3D Prints ąę/` → `"/Users/me/3D Prints ąę"`.
  - `test_cancel`: fake writes `execution error: User canceled. (-128)` to stderr and exits 1 → `PickerCancelled`.
  - `test_osascript_missing`: empty `PATH` → `PickerUnavailable`.
  - `test_zenity`: platform `linux`, `DISPLAY=:0`, fake prints `/home/me/prints` → returned. Exit 1 → `PickerCancelled`. No `DISPLAY` → `PickerUnavailable`.
  - `test_prompt_is_escaped`: fake echoes its `-e` argument to a file; prompt `a "b"` appears as `a \"b\"`.
  - `test_cli_exit_codes`: in-process `cli.main(["pick-folder"])` with `picker.pick_folder` patched to raise each error → rc 1 / 2 and the stderr text above.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. `cli.main` returns 1 for any `PrintbenchError`, so `_pick_folder` catches `PickerUnavailable` itself and returns 2.
- [ ] **Step 4:** Run the full suite. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: printbench pick-folder opens the OS folder dialog`.

### Task 4: Rewrite `commands/setup.md`

**Files:**
- Modify: `commands/setup.md`, `README.md` (the setup line in the command table and the install paragraph)
- Test: `tests/test_plugin_files.py` (the existing `test_mentioned_subcommands_are_real` covers the new names); add `test_setup_command_flow`

- [ ] **Step 1: Write the failing test** `test_setup_command_flow`: `commands/setup.md` mentions, in this order, `printbench find-freecad`, `printbench pick-folder`, `printbench printer catalog`, `printbench printer add`, `printbench setup`; and it names `AskUserQuestion`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Rewrite `setup.md` to the spec's "New flow" steps 1–7. Keep the frontmatter, and add `AskUserQuestion` to `allowed-tools`. The wording must tell the agent to:
  - stop after a not-found FreeCAD line;
  - give each question's default as the first option, labelled `(default)`;
  - pass `--preset` when the model came from the catalog, or when free text matches the catalog (`printer add` errors if it does not);
  - ask for the build volume only for unknown printers;
  - map `ABS + ASA` to `ABS,ASA`;
  - give `--default` to the first printer only;
  - end by showing `printbench setup` output in full and a one-line summary that mentions clearance 0.2 mm.
- [ ] **Step 4:** Run the full suite. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: interactive /print-bench:setup`.
