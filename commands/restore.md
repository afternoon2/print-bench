---
description: Restore one model from a saved version
argument-hint: <model> <X.Y.Z>
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*), mcp__plugin_print-bench_printbench-freecad__close_model
---
Restore a model from a saved version. Arguments: $ARGUMENTS. If the model or the version is missing, run `printbench versions` and ask the user.

1. Call the `close_model` tool for the model. Then FreeCAD cannot overwrite the restored files.
2. Run `printbench restore <model> <X.Y.Z>`.
3. Tell the user that the restored model is now work in progress. Tell the user that they can save it as a new version.
