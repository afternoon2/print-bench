---
description: Reset parts of the print-bench setup (printers, FreeCAD location, projects folder)
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*), AskUserQuestion
---
Reset the parts of the print-bench setup that the user selects. The command changes only the print-bench setup. The projects, the projects folder and the user's own printer list stay. Obey these rules in every step:

- Write as little text of your own as possible.
- Ask each question with the AskUserQuestion tool.
- In each command, put each printer name and path in single quotes. Write each `'` in the full name or path as `'\''`. A name can contain `$`, `"` or a backtick.

1. **Current setup.** Run `printbench reset`. Without options, this command changes nothing. It prints the printers, the FreeCAD location and the projects folder. Each printer has its own line: `Printer: <name>`. A name can contain a comma. Show the output. If the command fails, show the error and stop.
2. **Parts.** Ask "What do you want to reset?" (multiSelect) with the options `Printers`, `FreeCAD location` and `Projects folder`. If step 1 shows `Printers: none`, omit `Printers`.
3. **Printers.** Do this step only if the user selected `Printers` and step 1 shows more than one printer. Ask "Which printers do you want to remove?" (multiSelect). The options are `All printers`, then the names of the first three printers. If there are more than three printers, say in the question that the user can type other names in "Other". The text ` (default)` is not part of the name.
4. **Confirmation.** Write one line that names each printer and each setting that you will reset. If the projects folder is one of them and it is not `~/Documents/3D Prints`, say that `/print-bench:list` will not show the projects in the old folder. Say that the files stay. Then ask "Reset these settings?" with the options `No (default)` and `Yes`. If the answer is not Yes, stop.
5. **Reset.** Run only the commands for the parts that the user selected.
   - For some of the printers, run `printbench printer remove '<name>'` one time for each printer.
   - For the other parts, run `printbench reset` one time with the applicable options. For example, run `printbench reset --printers --freecad`. The options are:
     - `--printers`: all printers.
     - `--freecad`: the FreeCAD location.
     - `--projects-dir`: the projects folder.
   - Show the output. If a command fails, show the error and stop.
6. **FreeCAD check.** Do this step only if you reset the FreeCAD location. Run `printbench find-freecad`. Show the line that it prints.
   - Exit 0: tell the user which FreeCAD setup will use. If it is not the correct FreeCAD, the user can set the path with `printbench setup --freecad-app '<path>'`.
   - Exit 1: FreeCAD is not in a usual folder. Tell the user to install FreeCAD, or to set its path with the same command.
7. **Finish.** Tell the user to run `/print-bench:setup` to set up these parts again.
