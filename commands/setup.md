---
description: One-time print-bench setup (projects folder, FreeCAD, printers)
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*), AskUserQuestion
---
Set up print-bench as a short guided flow. Keep your own text to a minimum: one line per step at most. Ask every question with the AskUserQuestion tool; put the default first and add ` (default)` to its label. In every command, put each folder, path and printer name in single quotes, and write a `'` inside it as `'\''`: a folder name may hold `$`, `"` or a backtick.

1. **FreeCAD.** Run `printbench find-freecad` and show its one line as it is. If it exits 1 (`FreeCAD not found, please install it`), stop here: do nothing else.
2. **Projects folder.** Say "Choose the projects folder in the dialog (it may open behind this window)." and run `printbench pick-folder` with a Bash timeout of 600000 ms: the dialog waits for the user.
   - Exit 0: the printed path is the folder.
   - Exit 3 (cancelled): keep the current folder: leave out `--projects-dir` in step 8. Say so; on a first setup that folder is `~/Documents/3D Prints`.
   - Exit 2 (no dialog available or the dialog timed out), exit 1 (show the error) or a Bash timeout: ask for the folder in plain text, default `~/Documents/3D Prints`.
3. **Current printers.** Run `printbench printer list`. If it lists printers, show them and ask "Keep your printers?" with `Keep them (default)` and `Add another printer`. On Keep, go to step 8.
4. **Printer brand.** Run `printbench printer catalog` (one line per brand: `Brand: model, model, …`). Ask "Which printer brand?" with the brands as options. "Other" is the user's free text: a full printer name.
5. **Printer details.** Ask these in one AskUserQuestion call:
   - "Which <brand> printer?": that brand's models. Leave this question out when the brand was free text.
   - "Which filaments do you print?" (multiSelect): `PLA (default)`, `PETG`, `ABS + ASA`, `TPU`. Say in the question that PA and PC go in "Other". With no answer, use PLA.
   - "Nozzle diameter?": `0.4 mm (default)`, `0.2 mm`, `0.6 mm`, `0.8 mm`.
   - "Does it print multi-material (AMS, MMU)?": `No (default)`, `Yes`.
6. **Add the printer.** The name is `<Brand> <Model>`, or the free text. Map `ABS + ASA` to `ABS,ASA`.
   - If the name is in the catalog (same words, any case), run `printbench printer add '<name>' --preset '<name>' --nozzle <N> --filaments <A,B>`.
   - If not, ask in plain text for the build volume (X Y Z in mm), then run `printbench printer add '<name>' --volume X Y Z --nozzle <N> --filaments <A,B>`.
   - Add `--multi-material` if the answer was Yes. Add `--default` only when step 3 listed no printers, and only to the first printer added.
   - If the command fails, show the error and ask how to continue.
7. **More printers.** Ask "Add another printer?" with `No (default)` and `Yes`. On Yes, go back to step 4.
8. **Finish.** Run `printbench setup --projects-dir '<folder>'` (without `--projects-dir` if the dialog was cancelled). Add `--freecad-app '<path>'` when the path from step 1 ends in `.app`. Show the full output, including any line that asks the user to restart FreeCAD. End with one line: the folder, the printers, and "fit clearance 0.2 mm (change it with `printbench printer remove` and `printbench printer add --clearance`)".
