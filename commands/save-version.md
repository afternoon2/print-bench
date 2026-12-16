---
description: Save the work in progress as a new version
argument-hint: [X.Y.Z] [note]
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*), mcp__plugin_print-bench_printbench-freecad__export_model
---
Save a version.

1. Run `printbench status`.
2. Make sure that the latest export of every changed model contains your latest change. If it does not, export the model now with the `export_model` tool.
3. Show the user the suggested version number. Ask the user to confirm it or to choose a different number. Also ask for an optional note. Arguments that the user already gave: $ARGUMENTS
4. Run `printbench save-version <version> --note '<note>'`. Put the note in single quotes. Write each `'` in the note as `'\''`. If there is no note, omit `--note`.
5. Tell the user the result.
