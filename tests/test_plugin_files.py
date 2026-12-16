import json
import os
import re
import subprocess
import sys
import unittest

from printbench import __version__
from tests.helpers import REPO

ROOT_VAR = "${CLAUDE_PLUGIN_ROOT}"


def _load(rel):
    return json.loads((REPO / rel).read_text(encoding="utf-8"))


def _frontmatter(path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path} has no frontmatter"
    head = text.split("\n---\n", 1)[0][4:]
    out = {}
    for line in head.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def _subcommands():
    env = dict(os.environ, PRINTBENCH_PYTHON=sys.executable)
    out = subprocess.run([str(REPO / "bin" / "printbench"), "--help"],
                         capture_output=True, text=True, env=env, check=True).stdout
    m = re.search(r"\{([a-z-]+(?:,[a-z-]+)+)\}", out)
    return set(m.group(1).split(","))


def _resolve(cmd):
    p = REPO / cmd.replace(ROOT_VAR, "")[1:] if cmd.startswith(ROOT_VAR) else None
    return p


class PluginFileTests(unittest.TestCase):
    def test_json_files_parse_and_names_agree(self):
        plugin = _load(".claude-plugin/plugin.json")
        market = _load(".claude-plugin/marketplace.json")
        _load("hooks/hooks.json")
        self.assertEqual(plugin["name"], "print-bench")
        self.assertEqual(market["plugins"][0]["name"], "print-bench")

    def test_versions_agree(self):
        # 0.0.0 on main; the release workflow stamps the real version on the release branch.
        mcp = (REPO / "mcp" / "freecad_mcp" / "__init__.py").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'^__version__ = "(.*)"$', mcp, re.M), [__version__])
        self.assertEqual(_load(".claude-plugin/plugin.json")["version"], __version__)

    def test_marketplace_installs_the_release_branch(self):
        entry = _load(".claude-plugin/marketplace.json")["plugins"][0]
        self.assertEqual(entry["source"], {"source": "github", "repo": "afternoon2/print-bench",
                                           "ref": "release"})
        self.assertNotIn("version", entry)  # plugin.json holds it

    def test_hook_events_and_paths(self):
        hooks = _load("hooks/hooks.json")["hooks"]
        self.assertEqual(set(hooks), {"UserPromptSubmit", "Stop", "SessionStart"})
        for groups in hooks.values():
            for group in groups:
                for h in group["hooks"]:
                    p = _resolve(h["command"])
                    self.assertIsNotNone(p, h["command"])
                    self.assertTrue(p.exists(), p)
                    self.assertTrue(os.access(p, os.X_OK), p)

    def test_hook_args_name_the_event(self):
        # Exec form: Claude Code passes `args` to the command and substitutes
        # ${CLAUDE_PLUGIN_ROOT} in each element.
        hooks = _load("hooks/hooks.json")["hooks"]
        expected = {"UserPromptSubmit": ["prompt"], "Stop": ["stop"],
                    "SessionStart": ["session-start"]}
        for event, args in expected.items():
            for group in hooks[event]:
                for h in group["hooks"]:
                    self.assertEqual(h["args"], args, event)

    def test_mcp_server_is_declared_in_the_manifest(self):
        # A repo-root .mcp.json would also load as a project MCP config when this
        # repo itself is opened in Claude Code, where ${CLAUDE_PLUGIN_ROOT} is empty.
        self.assertFalse((REPO / ".mcp.json").exists())
        servers = _load(".claude-plugin/plugin.json")["mcpServers"]
        self.assertEqual(servers, {"printbench-freecad": {
            "command": "${CLAUDE_PLUGIN_ROOT}/mcp/run", "args": []}})

    def test_mcp_command_exists(self):
        servers = _load(".claude-plugin/plugin.json")["mcpServers"]
        for s in servers.values():
            p = _resolve(s["command"])
            self.assertIsNotNone(p)
            self.assertTrue(p.exists() and os.access(p, os.X_OK), p)

    def test_commands_have_frontmatter(self):
        files = sorted((REPO / "commands").glob("*.md"))
        self.assertEqual({f.stem for f in files},
                         {"setup", "new", "list", "status", "save-version",
                          "discard", "restore", "versions", "slicer", "reset"})
        for f in files:
            self.assertTrue(_frontmatter(f).get("description"), f)

    def test_setup_command_flow(self):
        text = (REPO / "commands" / "setup.md").read_text(encoding="utf-8")
        steps = ["printbench find-freecad", "printbench pick-folder", "printbench printer catalog",
                 "printbench printer add", "printbench setup"]
        positions = [text.find(s) for s in steps]
        self.assertNotIn(-1, positions, dict(zip(steps, positions)))
        self.assertEqual(positions, sorted(positions))
        # Re-running setup keeps what exists: printers are listed before any are added.
        self.assertLess(text.find("printbench printer list"), text.find("printbench printer catalog"))
        self.assertGreater(text.find("printbench printer list"), -1)
        # The user's own printers come before the brand question. New ones are saved after add.
        self.assertGreater(text.find("Your list:"), -1)
        self.assertLess(text.find("Your list:"), text.find("Which printer brand?"))
        self.assertLess(text.find("printbench printer add"), text.find("printbench printer catalog add"))
        # catalog add takes no printer options, so they are all given before it.
        for option in ("`--multi-material` to the `printbench printer add` command",
                       "`--default` to the `printbench printer add` command"):
            self.assertIn(option, text)
            self.assertLess(text.find(option), text.find("printbench printer catalog add"))
        # Setup saves new printers in both lists. It must not offer the ones already added.
        self.assertIn("Ignore each `Your list` line", text)
        self.assertIn("timeout", text)  # the folder dialog waits for the user
        self.assertIn("AskUserQuestion", _frontmatter(REPO / "commands" / "setup.md")["allowed-tools"])

    def test_reset_command_flow(self):
        path = REPO / "commands" / "reset.md"
        text = path.read_text(encoding="utf-8")
        # Show the setup, confirm, and only then change it.
        steps = ["Run `printbench reset`", "Reset these settings?", "`printbench reset --printers",
                 "printbench find-freecad", "/print-bench:setup"]
        positions = [text.find(s) for s in steps]
        self.assertNotIn(-1, positions, dict(zip(steps, positions)))
        self.assertEqual(positions, sorted(positions))
        self.assertLess(text.find("Reset these settings?"), text.find("printbench printer remove"))
        for part in ("--freecad", "--projects-dir", "Other"):
            self.assertIn(part, text)
        # The path help is also for a wrong FreeCAD in a usual folder, which the check finds again.
        self.assertIn("If it is not the correct FreeCAD", text)
        self.assertLess(text.find("If it is not the correct FreeCAD"), text.find("--freecad-app"))
        # `printbench reset` marks the default printer; the mark is not part of the name.
        self.assertIn("` (default)` is not part of the name", text)
        self.assertIn("`Printer: <name>`", text)
        self.assertNotIn("does not change files", text)  # it changes the setup files
        self.assertIn("AskUserQuestion", _frontmatter(path)["allowed-tools"])

    def test_new_command_opens_session(self):
        text = (REPO / "commands" / "new.md").read_text(encoding="utf-8").split("---", 2)[2]
        self.assertLess(text.find("printbench new"), text.find("start_session"))
        self.assertIn("use_worktree", text)  # history does not run in a worktree
        self.assertLess(text.find("start_session"), text.find("printbench open-session"))
        self.assertIn("&& claude", text)  # last resort: the line to run by hand
        self.assertIn("mcp__ccd_session__start_session",
                      _frontmatter(REPO / "commands" / "new.md")["allowed-tools"])

    def test_skill_frontmatter(self):
        fm = _frontmatter(REPO / "skills" / "print-design" / "SKILL.md")
        self.assertEqual(fm["name"], "print-design")
        self.assertTrue(fm.get("description"))

    def test_mentioned_subcommands_are_real(self):
        real = _subcommands()
        files = list((REPO / "commands").glob("*.md")) + [
            REPO / "skills" / "print-design" / "SKILL.md"]
        for f in files:
            for sub in re.findall(r"printbench ([a-z-]+)", f.read_text(encoding="utf-8")):
                self.assertIn(sub, real, f"{f.name}: printbench {sub}")

    def test_shell_commands_do_not_double_quote_user_text(self):
        # In double quotes the shell expands $ and backticks in names and notes.
        files = list((REPO / "commands").glob("*.md")) + [
            REPO / "skills" / "print-design" / "SKILL.md"]
        for f in files:
            for cmd in re.findall(r"`(printbench [^`]*|--[^`]*)`", f.read_text(encoding="utf-8")):
                self.assertNotIn('"', cmd, f"{f.name}: {cmd}")


if __name__ == "__main__":
    unittest.main()
