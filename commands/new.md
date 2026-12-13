---
description: Create a new print-bench project
argument-hint: <project name>
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*)
---
Create a project. If the user has more than one printer (`printbench printer list`), ask which one to use and pass `--printer "<name>"`.

Run `printbench new "$ARGUMENTS"`.

Then tell the user the project folder it printed, and that they should start a new Claude Code session in that folder to design in it.
