---
description: Open a model's .3mf in your slicer
argument-hint: <model> [X.Y.Z]
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*)
---
Open a model in the slicer. Arguments: $ARGUMENTS. If the model is missing, ask the user which model to open.

1. Run `printbench open-in-slicer <model> [X.Y.Z]`. Without a version, the command opens the current work. To open a saved version, add its number.
2. Tell the user the result.
