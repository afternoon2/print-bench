---
description: Throw away the work in progress
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*), mcp__plugin_print-bench_printbench-freecad__close_model
---
Discard the work in progress. This cannot be undone. The user's input files in `in/` are kept. Exception: older projects without `src/` and `out/`, where input files added since the last version are lost too.

1. Run `printbench status` and show the user what would be lost: the work in progress and any unsaved changes not yet in a turn.
2. Ask for explicit confirmation. Stop if they do not clearly say yes.
3. For each model that status lists as changed or with unsaved changes, call the `close_model` tool so FreeCAD cannot overwrite the files later.
4. Run `printbench discard` and tell the user the result.
