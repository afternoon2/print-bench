---
description: Create a new print-bench project
argument-hint: <project name>
allowed-tools: Bash(printbench:*), Bash(${CLAUDE_PLUGIN_ROOT}/bin/printbench:*), mcp__ccd_session__start_session
---
The project name is: $ARGUMENTS

## 1. Create the project

In shell commands, put the project name and the printer name in single quotes. Write each `'` in the full name as `'\''`. A name can contain `$`, `"` or a backtick.

1. Run `printbench printer list`. If the user has more than one printer, ask which printer to use.
2. Run `printbench new '<project name>'`. If the user chose a printer, add `--printer '<name>'`. The command prints the project folder.

## 2. Open a design session in the project folder

Use the Claude desktop app if the `mcp__ccd_session__start_session` tool is available. The tool can be deferred. If it is deferred, load it with ToolSearch first.

Use the terminal if the tool is not available, or if the call is refused or fails.

### Claude desktop app

1. Call `mcp__ccd_session__start_session` with these parameters:
   - `initiation`: `"user_asked"`
   - `context`: `"fresh"`
   - `cwd`: the project folder, exactly as the command printed it. Do not add quotes.
   - `use_worktree`: `false`. Automatic history does not run in a git worktree.
   - `title`: `Design: <project name>`
   - `prompt`: `This folder is the new print-bench project "<project name>". Read AGENTS.md. Then ask the user in one line what they want to design. Also say that they can put photos, .3mf, .stl or other input files in the in/ folder. Do not model anything before they answer.`
   - `background`: `The user just created this project with /print-bench:new in another session. Design with the print-design skill and the printbench-freecad MCP tools.`
2. Tell the user these three things in one line:
   - The project folder.
   - Input files (photos, `.3mf`, `.stl`, notes) go in the `in/` folder of the project.
   - A link to the new session: `[Design: <project name>](#local_…)`. Use the `local_…` id that the tool returned.

### Terminal

In shell commands, put the folder in single quotes. Write each `'` in the full folder path as `'\''`.

1. Run `printbench open-session '<folder>' --agent claude`. The command opens a new terminal tab or window in the folder and runs Claude Code there.
2. Read the exit code:
   - Exit 0: tell the user these three things in one line:
     - The project folder.
     - Input files go in the `in/` folder of the project.
     - The place where Claude Code now runs. The `Opened …` line names it.
   - Exit 2: the command could not open a terminal, or no terminal ran the session. Tell the user the project folder. Tell the user to design in a new Claude Code session in that folder. The command prints an `error:` line and a `cd … && claude` line. Tell the user the reason from the `error:` line. Show only the `cd … && claude` line in a `bash` block.
   - Exit 1: show the error. Show `cd '<folder>' && claude` in a `bash` block.
