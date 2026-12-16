# Interactive `/print-bench:setup` — design

## Intent

`/print-bench:setup` asks everything as one block of text and the user types the answers back.
Make it a short guided flow: a native folder picker, a one-line FreeCAD check, and click-to-pick
printers. Fewer tokens, fewer typos.

## Goals

- Projects folder: the user picks it in the OS folder dialog.
- FreeCAD: checked first; the agent asks nothing. It reports exactly `FreeCAD found in <path>`
  or `FreeCAD not found, please install it`, and setup stops when it is not found.
- Printer: chosen from a list (brand, then model); free text when it is not listed.

## Non-goals

- No new printer settings; no editing of existing printers (still `printer remove` + `add`).
- No Windows support (the project is macOS first, Linux untested).

## Anti-goals

- No new permission prompts: every new step runs through `printbench …`, which the command's
  `allowed-tools: Bash(printbench:*)` already allows.
- Setup must still work when there is no folder dialog (SSH, Linux without zenity).

## Approaches

- **A. Brand, then model (picked).** Brand question (4 options + Other), then model question
  (≤4 models of that brand + Other). Build volume comes from a built-in catalog. Two clicks.
- B. One list of the 4 most popular models + Other. One click, but most users would type.
- Rejected: free-text name matched against a catalog. It still needs typing.

The question tool shows at most 4 options plus an automatic "Other" text field. That limit
shapes both A and the filament question.

## Design

### New CLI pieces (`printbench/…`)

- `printbench pick-folder [--prompt TEXT]`. macOS: `osascript` `choose folder` (starts in
  `~/Documents`). Linux: `zenity --file-selection --directory` when it is installed. Prints the
  chosen path. Exit 1 with `cancelled` on cancel; exit 2 with `no folder picker available`.
- `printbench find-freecad`. Checks the configured `freecad_app`, `/Applications/FreeCAD.app`,
  `~/Applications/FreeCAD.app`, then `freecad`/`freecadcmd` on `PATH`. Prints
  `FreeCAD found in <path>` (exit 0) or `FreeCAD not found, please install it` (exit 1).
- Printer catalog (`printbench/catalog.py`): brand → models → build volume (mm).
  - Bambu Lab: A1 mini 180³, A1 256³, P1S 256³, X1 Carbon 256³
  - Prusa: MINI+ 180³, MK4S 250×210×220, Core One 250×220×270, XL 360³
  - Creality: Ender-3 V3 SE 220×220×250, Ender-3 V3 KE 220×220×240, K1C 220×220×250,
    K1 Max 300³
  - Elegoo: Neptune 4 Pro 225×225×265, Neptune 4 Plus 320×320×385,
    Neptune 4 Max 420×420×480, Centauri Carbon 256³
- `printbench printer catalog` prints one line per brand: `Bambu Lab: A1 mini, A1, P1S, X1 Carbon`.
- `printbench printer add NAME --preset "Brand Model"` fills `--volume` from the catalog.
  `--volume` is then optional; giving both is an error.

### New flow (`commands/setup.md`)

1. Run `printbench find-freecad` and show its single line. If not found, stop: setup does nothing
   else (a half-done setup would have to be run again anyway).
2. Run `printbench pick-folder`. On success use the path. On cancel, use
   `~/Documents/3D Prints` and say so. When no picker is available, ask in text (default shown).
3. Run `printbench printer catalog`. One question call: brand (4 brands; Other = free text).
4. One question call with four questions:
   - Model: that brand's models; Other = free text.
   - Filaments, multi-select: **PLA (default)** first, then PETG, ABS + ASA, TPU; Other for PA / PC.
   - Nozzle: **0.4 mm (default)** first, then 0.2, 0.6, 0.8; Other = free text.
   - Multi-material (AMS / MMU): No (default) / Yes.
5. If the printer is in the catalog: `printer add "<Brand Model>" --preset "<Brand Model>" …`.
   If not: ask for the build volume in text, then `printer add … --volume X Y Z`.
   Clearance stays 0.2 and is not asked. The summary says so.
6. Ask "Add another printer?" Yes / No; on Yes repeat 3–5. The first printer is `--default`.
7. Run `printbench setup --projects-dir … --freecad-app <found path>` and show its output
   (including the FreeCAD restart line).

## Builder's calls

- Exact catalog numbers. Check them against the makers' spec pages.
- Error wording other than the two FreeCAD lines.
- Tests: catalog lookup, `--preset` / `--volume` rules, `find-freecad` with fake paths,
  `pick-folder` with a stubbed `osascript`/`zenity` on `PATH`.
