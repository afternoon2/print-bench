---
description: Open a model's .3mf in your slicer
argument-hint: <model> [X.Y.Z]
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*)
---
Open a model in the slicer. Arguments: $ARGUMENTS. If the model is missing, ask the user which one.

Run `printbench open-in-slicer <model> [X.Y.Z]` (add the version to open a saved version instead of the current work) and tell the user the result.
