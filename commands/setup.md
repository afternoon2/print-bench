---
description: One-time print-bench setup (projects folder, FreeCAD, printers)
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*), AskUserQuestion
---
Set up print-bench as a short guided flow. Obey these rules in every step:

- Write as little text of your own as possible. Write one line of your own text for each step at most. This limit does not apply to command output and errors that a step tells you to show.
- Ask each question with the AskUserQuestion tool, unless the step tells you to ask in plain text. Put the default option first. Add ` (default)` to its label.
- In each command, put each folder, path and printer name in single quotes. Write each `'` in the full path or name as `'\''`. A folder name can contain `$`, `"` or a backtick.

1. **FreeCAD.** Run `printbench find-freecad`. Show the one line that it prints, without changes. If it exits 1 (`FreeCAD not found, please install it`), stop here. Do not do the other steps.
2. **Projects folder.** Say this line: "Choose the projects folder in the dialog (it may open behind this window)."
   Then run `printbench pick-folder` with a Bash timeout of 600000 ms, because the dialog waits for the user.
   - Exit 0: the command prints the path of the folder. Use this folder.
   - Exit 3: the user cancelled the dialog. Keep the current folder. Omit `--projects-dir` in step 8. Tell the user that you keep the current folder. On a first setup, that folder is `~/Documents/3D Prints`.
   - Exit 2 (no dialog is available, or the dialog timed out): ask for the folder in plain text. The default is `~/Documents/3D Prints`.
   - Exit 1: show the error. Then ask for the folder as for exit 2.
   - Bash timeout: ask for the folder as for exit 2.
3. **Current printers.** Run `printbench printer list`. If it lists no printers, go to step 4. If it lists printers, show them. Ask "Keep your printers?" with the options `Keep them (default)` and `Add another printer`. If the user keeps them, go to step 8.
4. **Printer brand and series.** Run `printbench printer catalog`. It prints one line for each series: `Brand / Series: model, model, …`. If the user has a local printer list, the command first prints one line for each printer in it: `Your list: <full printer name>`. If the command fails, show the error. Ask the user to correct the file that the error names. Then run the command again.
   - Ignore each `Your list` line for a printer that the user already added. These are the printers from step 3 and from step 6. Two names are the same if they have the same words, in any case.
   - If other `Your list` lines remain, ask "Use a printer from your list?" first. The options are the first three names that remain, then `Choose another printer`. If more than three names remain, show all of them before the question. Say in the question that the user can type one of them in "Other". If the user selects or types a name, that name is the full printer name. In that case, go to step 5 immediately.
   - Ask "Which printer brand?" with the brands as options. If the user selects "Other", their free text is a full printer name. In that case, go to step 5 immediately.
   - Then ask "Which <brand> series?" with the series of that brand as options. Put the models of each series in the description of its option. If the user selects "Other", their free text is the model.
5. **Printer details.** Ask these questions in one AskUserQuestion call:
   - "Which <brand> printer?": the options are the models of the series from step 4. If step 4 gave a full printer name or a model, omit this question.
   - "Which filaments do you print?" (multiSelect): `PLA (default)`, `PETG`, `ABS + ASA`, `TPU`. Say in the question that PA and PC go in "Other". If the user gives no answer, use PLA.
   - "Nozzle diameter?": `0.4 mm (default)`, `0.2 mm`, `0.6 mm`, `0.8 mm`.
   - "Does it print multi-material (AMS, MMU)?": `No (default)`, `Yes`.
6. **Add the printer.** The printer name is `<Brand> <Model>`. If step 4 gave a full printer name, use that name. Write `ABS + ASA` as `ABS,ASA` in the command.
   - If the name is in the catalog (same words, any case), run `printbench printer add '<name>' --preset '<name>' --nozzle <N> --filaments <A,B>`.
   - If the name is not in the catalog, ask in plain text for the build volume (X Y Z in mm). Then run `printbench printer add '<name>' --volume X Y Z --nozzle <N> --filaments <A,B>`.
   - If the multi-material answer was Yes, add `--multi-material` to the `printbench printer add` command.
   - Add `--default` to the `printbench printer add` command only if step 3 listed no printers, and only for the first printer that you add.
   - If the command fails, show the error. Ask the user how to continue.
   - If the command succeeds and the name was not in the catalog, save the printer in the user's local list. Run `printbench printer catalog add '<brand>' '<model>' --volume X Y Z`. Do not add other options to this command. The brand is the name of the maker. The model is the remaining part of the name. If the name does not contain a maker, do not run this command.
7. **More printers.** Ask "Add another printer?" with the options `No (default)` and `Yes`. If the answer is Yes, go to step 4.
8. **Finish.** Select the options from this list. Then run `printbench setup` one time with them.
   - `--projects-dir '<folder>'`: omit this option if the user cancelled the dialog in step 2.
   - `--freecad-app '<path>'`: add this option only if the path from step 1 ends in `.app`.

   After the command:
   - Show the full output. Include any line that asks the user to restart FreeCAD.
   - End with one line that contains the folder, the printers, and this text: "fit clearance 0.2 mm (change it with `printbench printer remove` and `printbench printer add --clearance`)".
