"""Commit HEAD with its version numbers set to X.Y.Z on the `release` branch and push it.

Run by semantic-release (see .releaserc.json) in the root of the repo: stamp.py X.Y.Z
Works on git objects only: the working tree, the index and `main` do not change.
"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

BRANCH = "refs/heads/release"
PLACEHOLDER = "0.0.0"
# Each file holds its line exactly once.
VERSION_LINES = {
    ".claude-plugin/plugin.json": '"version": "{}"',
    "printbench/__init__.py": '__version__ = "{}"',
    "mcp/freecad_mcp/__init__.py": '__version__ = "{}"',
}
# The workflow's token may not push workflow files, and installs do not need them.
LEFT_OUT = ".github"
VERSION = re.compile(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}")
# Used only when GIT_AUTHOR_NAME and the like are not set; semantic-release sets them.
IDENTITY = ["-c", "user.name=github-actions[bot]",
            "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]


class StampError(Exception):
    pass


def git(*args: str, index: "str | None" = None, input: "str | None" = None) -> str:
    """Run git and return its exact stdout."""
    env = {**os.environ, "GIT_INDEX_FILE": index} if index else None
    r = subprocess.run(["git", *IDENTITY, *args], env=env, capture_output=True,
                       input=None if input is None else input.encode("utf-8"))
    if r.returncode:
        lines = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise StampError(f"git {args[0]}: {lines[-1] if lines else 'failed'}")
    return r.stdout.decode("utf-8")


def remote_tip() -> "str | None":
    """The commit at the tip of the remote release branch, fetched; None without a branch."""
    found = git("ls-remote", "origin", BRANCH).split()
    if not found:
        return None
    git("fetch", "--quiet", "--no-tags", "origin", found[0])
    return found[0]


def stamped_tree(version: str) -> str:
    """Write HEAD's tree, without LEFT_OUT and with `version` in VERSION_LINES."""
    with tempfile.TemporaryDirectory() as tmp:
        index = str(Path(tmp) / "index")
        git("read-tree", "HEAD", index=index)
        git("rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", LEFT_OUT, index=index)
        for path, line in VERSION_LINES.items():
            text = git("show", f"HEAD:{path}")
            count = text.count(line.format(PLACEHOLDER))
            if count != 1:
                raise StampError(f"{path} has {line.format(PLACEHOLDER)} {count} times, not once")
            text = text.replace(line.format(PLACEHOLDER), line.format(version))
            blob = git("hash-object", "-w", "--stdin", input=text).strip()
            mode = git("ls-tree", "HEAD", "--", path).split()[0]
            git("update-index", "--cacheinfo", f"{mode},{blob},{path}", index=index)
        return git("write-tree", index=index).strip()


def stamp(version: str) -> str:
    """Push `version` to the release branch; returns a line that says what happened."""
    tip = remote_tip()
    tree = stamped_tree(version)
    if tip and git("rev-parse", f"{tip}^{{tree}}").strip() == tree:
        return f"release already holds {version}"
    source = git("rev-parse", "HEAD").strip()
    parent = ["-p", tip] if tip else []
    commit = git("commit-tree", tree, *parent, "-m", f"release: {version}",
                 "-m", f"Built from {source}.").strip()
    # No force: a push that would drop a commit fails.
    git("push", "--quiet", "origin", f"{commit}:{BRANCH}")
    return f"release now holds {version} ({commit[:7]})"


def main(args: "list[str]") -> int:
    try:
        if len(args) != 1 or not VERSION.fullmatch(args[0]):
            raise StampError("usage: stamp.py X.Y.Z")
        print(stamp(args[0]))
    except StampError as e:
        print(f"stamp.py: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
