---
description: Restore one model from a saved version
argument-hint: <model> <X.Y.Z>
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*), mcp__plugin_print-bench_printbench-freecad__close_model
---
Restore a model from a saved version. Arguments: $ARGUMENTS. If the model or the version is missing, run `printbench versions`. Then ask the user.

1. Call the `close_model` tool for the model. Then FreeCAD cannot overwrite the restored files.
2. Run `printbench restore <model> <X.Y.Z>`.
3. Run `printbench status`.
   - If it shows work in progress, tell the user that the model now matches version `<X.Y.Z>`. Tell the user that they can save the work in progress as a new version.
   - If it shows no work in progress, tell the user that the model already matched that version. There is nothing to save.
