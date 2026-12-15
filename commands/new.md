---
description: Create a new print-bench project
argument-hint: <project name>
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*), mcp__ccd_session__start_session
---
Create a project. If the user has more than one printer (`printbench printer list`), ask which one to use and pass `--printer "<name>"`.

Run `printbench new "$ARGUMENTS"`. It prints the project folder.

Then open a design session in that folder. In the shell lines of the terminal fallback below, put the folder in single quotes and write a `'` inside it as `'\''`. Tool parameters such as `cwd` take the folder exactly as printed, without quotes.

- **Claude desktop app** (the `mcp__ccd_session__start_session` tool is available; if it is deferred, load it with ToolSearch first): call it with `initiation` `"user_asked"`, `context` `"fresh"`, `cwd` the project folder as printed (no quotes), `use_worktree` `false` (automatic history does not run in a git worktree), `title` `Design: <project name>`, and:
  - `prompt`: `This folder is the new print-bench project "<project name>". Read AGENTS.md, then ask the user in one line what they want to design, and say that they can put photos, .3mf, .stl or other input files in the in/ folder. Do not model anything before they answer.`
  - `background`: `The user just created this project with /print-bench:new in another session. Design with the print-design skill and the printbench-freecad MCP tools.`

  Then tell the user in one line: the project folder, that input files (photos, `.3mf`, `.stl`, notes) go in its `in/` folder, and a link to the new session (`[Design: <project name>](#local_…)`, with the `local_…` id the tool returned).
- **Otherwise**, or if that call is refused or fails: run `printbench open-session '<folder>' --agent claude`. It opens a new terminal tab or window in the folder that runs Claude Code.
  - Exit 0: tell the user in one line the project folder, that input files go in its `in/` folder, and where Claude Code now runs (the `Opened …` line names it).
  - Exit 2 (no terminal can be opened, or none ran the session): tell the user the project folder, and that they design in a new Claude Code session there. Show the line it printed in a `bash` block.
  - Exit 1: show the error, and show `cd '<folder>' && claude` in a `bash` block.
