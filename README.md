<p align="center">
  <img src="assets/icon.svg" alt="print-bench logo" width="128">
</p>

# print-bench

Agent-driven 3D print design in FreeCAD, with automatic git history and versions. A Claude Code plugin around a portable, stdlib-only Python CLI (`printbench`), a FreeCAD MCP server and a skill. Each print project is a git repo with the same folders (`in/`, `src/`, `out/`); every agent turn is committed, and you save named versions (`1.0.0`, `1.1.0`, ...) when you are happy.

## Requirements
- macOS (Linux should work but is untested)
- [FreeCAD](https://www.freecad.org/) (its bundled Python runs everything; no pip, uv or Node). Without it, `python3` 3.11 or newer is used.
- `git`

## Install (Claude Code)
```
claude plugin marketplace add afternoon2/print-bench
claude plugin install print-bench@print-bench
```
Then run `/print-bench:setup` in Claude Code. It checks that FreeCAD is installed, opens a folder dialog for the projects folder, and lets you pick your printer from a list (brand, series, then model) or type one that is not listed. **Restart FreeCAD after setup** so it loads the bridge addon.

Setup asks FreeCAD for its user folder and installs the bridge in its `Mod` folder (for FreeCAD 1.1 on macOS: `~/Library/Application Support/FreeCAD/v1-1/Mod`). Set `PRINTBENCH_FREECAD_MOD` to use another folder. After a FreeCAD upgrade, start the new FreeCAD once; the next Claude Code session installs the bridge in its folder (or run `/print-bench:setup` again).

To get a new version later, run these and restart Claude Code:
```
claude plugin marketplace update print-bench
claude plugin update print-bench@print-bench
```
The [releases](https://github.com/afternoon2/print-bench/releases) list what changed.

### Your own printer list
Setup saves a printer that it does not know in your own list, `~/.config/printbench/catalog.json`, and offers it when you add a printer, unless you already added it. Plugin updates do not change this file. You can also change the list yourself:
```
printbench printer catalog add 'Voron' '2.4 350' --volume 350 350 340
printbench printer catalog remove 'Voron' '2.4 350'
```
or edit the file (brand, model, then X, Y, Z in mm):
```json
{"Voron": {"2.4 350": [350, 350, 340]}}
```
A printer in your list wins over a built-in one with the same name. A change to the list does not change printers that you already added with setup.

## Daily flow
1. `/print-bench:new My project` creates the project folder and git repo.
2. `/print-bench:new` then opens a design session in that folder: in the Claude desktop app a new session, elsewhere a new terminal tab or window running `claude`. If it cannot, start a Claude Code session in that folder yourself (the project folder itself, without worktree isolation: automatic history does not run in a linked git worktree or on another branch, and `printbench status` warns about it) and ask for a design. Put photos, models or notes for the agent in `in/`. The agent saves a `.FCStd` and exports `.stl` and `.3mf` for each model; each turn is committed automatically on a hidden work-in-progress branch.
3. `/print-bench:save-version` saves the work as a version (it suggests the number and asks for a note).
4. `/print-bench:discard` throws the work in progress away; `/print-bench:restore <model> <X.Y.Z>` brings a model back from a version; `/print-bench:slicer <model>` opens its `.3mf` in your slicer.

## Project folders
```
AGENTS.md    printer limits, materials and rules for the agent
README.md    a few sentences on what the project is about
in/          your input for the agent: photos, .3mf, .stl, notes, anything
src/<model>/ the agent's working files (FreeCAD)
out/<model>/ exported .stl and .3mf
```
`/print-bench:discard` keeps your files in `in/`. Projects made before this layout keep one folder per model and still work.

## Commands

| Command | Does |
|---|---|
| `/print-bench:setup` | One-time setup: FreeCAD check, projects folder, printers |
| `/print-bench:reset` | Remove printers, or reset the FreeCAD location or projects folder (asks first, deletes no files) |
| `/print-bench:new <name>` | Create a project |
| `/print-bench:list` | List all projects |
| `/print-bench:status` | Latest version, work in progress, suggested next version |
| `/print-bench:save-version [X.Y.Z] [note]` | Save the work in progress as a version |
| `/print-bench:discard` | Throw away the work in progress (asks first) |
| `/print-bench:restore <model> <X.Y.Z>` | Bring a model back from a version |
| `/print-bench:versions` | List saved versions |
| `/print-bench:slicer <model> [X.Y.Z]` | Open a model's `.3mf` in the slicer |

The same actions exist as `printbench` subcommands; run `printbench --help`.

## Other agent tools
1. Clone the released code (`git clone -b release https://github.com/afternoon2/print-bench`) and run `bin/printbench setup --agent-command '<your agent>'` (for example `codex` or `gemini`).
2. Register `mcp/run` as an MCP server (it speaks MCP over stdio).
3. Load `skills/print-design/SKILL.md`, or rely on the `AGENTS.md` generated in each project.
4. Without Claude Code hooks, the agent runs `printbench commit-turn` at the end of each turn.
5. After `printbench new "<name>"`, `printbench open-session '<folder>'` opens a new terminal tab or window in the project running your agent (`--agent` overrides the one set in setup). It exits 2 and prints the line to run by hand when no terminal can be opened or none runs the session within 20 s (when iTerm asks before it runs the script, until 100 s after the start) (macOS: a new tab in the iTerm you run it from, a new window in Terminal, else your default for `.command` files; Linux: `x-terminal-emulator`, `gnome-terminal`, `konsole` or `xterm`).

## Coexisting with standalone freecad-mcp
print-bench ships its own server (`printbench-freecad`) and bridge addon (`Mod/printbench_bridge`, port 9876, override with `PRINTBENCH_PORT`). It never touches an existing `Mod/freecad_mcp` or a `freecad` MCP server you have configured. The standalone freecad-mcp bridge uses port 9875 by default and print-bench's bridge uses 9876, so both can run side by side. If you change either port, keep them different (`PRINTBENCH_PORT` for print-bench).

The bridge only answers requests that carry the token in `~/.config/printbench/bridge-token` (created on first use, readable only by you); print-bench's MCP server sends it, so other programs and web pages cannot run code in FreeCAD.

## Tests
```
python3 -m unittest discover -s tests -t . -v
```

## Releases
Merging a pull request into `main` releases it when its title asks for that: `fix: …` gives a patch, `feat: …` a minor and `feat!: …` a major version. GitHub Actions runs the tests, then [semantic-release](https://semantic-release.gitbook.io) picks the version, commits a copy of `main` with that version to the `release` branch, tags `main` (`vX.Y.Z`) and writes the release notes. The plugin installs from `release`; on `main` the version is always `0.0.0`.

## License
[MIT](LICENSE)
