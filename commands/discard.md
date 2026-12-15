---
description: Discard the work in progress
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*), mcp__plugin_print-bench_printbench-freecad__close_model
---
Discard the work in progress. You cannot undo this. The command keeps the user's input files in `in/`.

Exception: older projects do not have `src/` and `out/`. In those projects, the command also deletes input files that the user added after the last version.

1. Run `printbench status`. Show the user what the command will delete: the work in progress, and any unsaved changes that are not yet in a turn.
   - If the project has `src/` and `out/`, do not include `in/`. The command keeps these files.
   - In such a project, `in/` can be the only unsaved change, with no work in progress. If so, tell the user that there is nothing to discard. Then stop.
2. Ask the user for explicit confirmation. If the user does not clearly say yes, stop.
3. Find each model that the status shows as changed or with unsaved changes. Call the `close_model` tool for each of these models. Then FreeCAD cannot overwrite the files later.
4. Run `printbench discard`. Tell the user the result.
