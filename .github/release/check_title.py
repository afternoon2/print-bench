"""Check that PR_TITLE is a conventional commit: it becomes the commit on main, and the
release workflow reads the next version from it."""
import os
import re
import sys

TYPES = ("feat", "fix", "perf", "revert", "docs", "style", "refactor", "test", "build", "ci",
         "chore")
TITLE = re.compile(rf"(?:{'|'.join(TYPES)})(?:\([^()\r\n]+\))?!?: \S.*")
HELP = f"""The pull request title is not a conventional commit: {{title!r}}
Examples: "feat: new command", "fix(setup): wait for the dialog", "feat!: drop old projects"
Types: {', '.join(TYPES)}
Only feat, fix, perf, revert and "!" make a release."""


def main() -> int:
    title = os.environ.get("PR_TITLE", "")
    if TITLE.fullmatch(title):
        return 0
    print(HELP.format(title=title), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
