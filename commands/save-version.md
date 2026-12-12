---
description: Save the work in progress as a new version
argument-hint: [X.Y.Z] [note]
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*), mcp__plugin_print-bench_printbench-freecad__export_model
---
Save a version.

1. Run `printbench status`.
2. Make sure your latest change to every changed model was exported with the `export_model` tool. Export now if not.
3. Show the user the suggested version number. Ask them to confirm or choose another number, and to add an optional note. Arguments they already gave: $ARGUMENTS
4. Run `printbench save-version <version> --note "<note>"` (leave out `--note` if there is none).
5. Tell the user the result.
