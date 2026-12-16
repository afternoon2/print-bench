import subprocess
from pathlib import Path

from printbench.errors import PrintbenchError

_IDENTITY_SUBCOMMANDS = ("commit", "tag", "commit-tree", "var")
_FALLBACK_IDENTITY = ["-c", "user.name=printbench", "-c", "user.email=printbench@localhost"]
# The user's signing setup or hooks must never hang or fail print-bench's own commits and tags.
# switch, checkout and restore run post-checkout, whose exit status becomes theirs.
_OBJECT_SUBCOMMANDS = ("commit", "tag", "commit-tree", "mktag", "switch", "checkout",
                       "restore")
_NO_SIGN_NO_HOOKS = ["-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false",
                     "-c", "core.hooksPath=/dev/null"]


class Git:
    """Thin wrapper around the git binary for one repository."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def _has_identity(self) -> bool:
        r = subprocess.run(["git", "config", "user.email"], cwd=self.root,
                           capture_output=True, text=True)
        return r.returncode == 0 and bool(r.stdout.strip())

    def _exec(self, args, check: bool, input=None):
        """Run git; for commit, tag, commit-tree and var, add fallback identity flags
        automatically when the repo has no user.email configured; for commit, tag,
        commit-tree, mktag, switch, checkout and restore, turn off signing and hooks. The
        subcommand is the first argument that is not an option (so --literal-pathspecs
        may come first). `input` (str) is sent to stdin."""
        cmd = ["git"]
        sub = next((a for a in args if not a.startswith("-")), None)
        if sub in _IDENTITY_SUBCOMMANDS and not self._has_identity():
            cmd += _FALLBACK_IDENTITY
        if sub in _OBJECT_SUBCOMMANDS:
            cmd += _NO_SIGN_NO_HOOKS
        cmd += list(args)
        r = subprocess.run(cmd, cwd=self.root, capture_output=True,
                           input=None if input is None else input.encode("utf-8"))
        if check and r.returncode != 0:
            err = r.stderr.decode("utf-8", "replace").strip().splitlines()
            raise PrintbenchError(f"git {' '.join(args)}: {err[0] if err else 'failed'}")
        return r

    def run(self, *args, check: bool = True, input=None) -> str:
        """Return stdout stripped. Identity fallback is automatic (see _exec)."""
        return self._exec(args, check, input).stdout.decode("utf-8", "replace").strip()

    def init_main(self) -> None:
        self.run("init", "-b", "main")

    def commit_all(self, message: str) -> bool:
        self.run("add", "-A")
        if self._exec(["diff", "--cached", "--quiet"], check=False).returncode == 0:
            return False
        self.run("commit", "-m", message)
        return True

    def current_branch(self) -> str:
        return self.run("rev-parse", "--abbrev-ref", "HEAD")

    def wip_branch(self):
        out = self.run("for-each-ref", "--format=%(refname:short)", "refs/heads/wip/")
        names = out.splitlines()
        return names[0] if names else None

    def git_path(self, name: str) -> Path:
        """A file in this checkout's git dir; works in linked worktrees, where .git is a file."""
        return self.root / self.run("rev-parse", "--git-path", name)

    def is_linked_worktree(self) -> bool:
        git_dir = (self.root / self.run("rev-parse", "--git-dir")).resolve()
        common = (self.root / self.run("rev-parse", "--git-common-dir")).resolve()
        return git_dir != common

    def has_changes(self) -> bool:
        return bool(self.run("status", "--porcelain"))

    def tags(self) -> list:
        return self.run("tag", "--list").splitlines()

    def show(self, rev_path: str) -> bytes:
        return self._exec(["show", rev_path], check=True).stdout
