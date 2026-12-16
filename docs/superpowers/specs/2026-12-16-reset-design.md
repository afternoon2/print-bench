# `/print-bench:reset`: design

Issue: https://github.com/afternoon2/print-bench/issues/16. Size: a small change.

## Intent

A user who set up the wrong printer, FreeCAD or projects folder can undo it and set it up again.
Today setup can only add a printer. It also keeps using the saved FreeCAD as long as that app exists.

## Goals

- `/print-bench:reset` asks what to reset: printers (all or some), the FreeCAD location, the projects folder.
- It shows what will be lost and asks for confirmation before it changes anything.
- `/print-bench:setup` then asks for the missing parts again.

## Non-goals

- Reset deletes no files: not the projects, not the projects folder, not the FreeCAD bridge.
- It keeps the user's own printer list (`catalog.json`), the agent command and the bridge token.
- Existing projects do not change. Each has its own copy of its printer.

## Approaches

1. **A command that asks what to reset (chosen).** The user proposed a separate command in the issue, and
   asked for FreeCAD and the projects folder to be included. One wrong printer does not cost the others.
2. Wipe everything without asking. Simpler, but the user enters every correct setting again.
3. A "Remove a printer" answer in setup. No new command, but hard to find, and it comes after the
   FreeCAD and folder steps.

## Design

CLI: `printbench reset [--printers] [--freecad] [--projects-dir]`. Without options it changes nothing and
prints the current printers, FreeCAD location and projects folder.

- `--printers`: removes all printers and the default printer.
- `--freecad`: `freecad_app` goes back to its default, and the cached `mod_dir` leaves `install.json`, so
  the next setup or sync asks FreeCAD again.
  `install.json` keeps the old location as `previous_freecad_app`. `lib/find-python.sh` tries it last, because
  that FreeCAD can have the only Python that runs `printbench`. A location without a good Python does not
  replace a saved one.
- `--projects-dir`: goes back to `~/Documents/3D Prints`. `/print-bench:list` does not show projects in
  the old folder until the user selects that folder again.
- It prints one line for each part, with the old value.

`printbench printer remove` (exists) removes single printers. It now also prints the new default printer
when it removes the default one.

`commands/reset.md`: show the current printers and settings, ask what to reset, ask which printers, confirm,
run the commands, then tell the user to run `/print-bench:setup`.

## Left to the builder

Exact wording of the output and the command text (Simplified Technical English).
