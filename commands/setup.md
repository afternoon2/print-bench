---
description: One-time print-bench setup (projects folder, FreeCAD, printers)
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*)
---
Set up print-bench. Ask the user, in one message:

1. Projects folder (default `~/Documents/3D Prints`).
2. FreeCAD location (default `/Applications/FreeCAD.app`).
3. At least one printer: name, build volume (X Y Z in mm), nozzle diameter (default 0.4), fit clearance (default 0.2), filaments (from PLA, PETG, ABS, ASA, TPU, PA, PC; default PLA) and whether it prints multi-material.

Then run `printbench setup --projects-dir "<folder>" --freecad-app "<path>"`, and for each printer run `printbench printer add "<name>" --volume X Y Z --nozzle N --clearance C --filaments A,B` (add `--multi-material` if needed, and `--default` for the main printer).

Show the user the full output, including any line that asks them to restart FreeCAD.
