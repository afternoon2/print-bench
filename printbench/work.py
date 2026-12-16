import json
import os
import re
import time
from dataclasses import dataclass, field

from printbench.errors import PrintbenchError
from printbench.layout import INPUT, OUTPUT, SOURCE, model_dirs
from printbench.project import ModelMeta, open_project
from printbench.versions import Version, latest_version, suggest

_MAX_MESSAGE = 72
_FOLDER_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_META = ".printbench/project.json"


def turn_message(prompt, changed: list) -> str:
    if prompt:
        for line in prompt.splitlines():
            line = line.strip()
            if line:
                return line[:_MAX_MESSAGE]
    return ("Turn: " + ", ".join(changed))[:_MAX_MESSAGE]


def _new_wip_name(git) -> str:
    base = f"wip/{int(time.time())}"
    existing = set(git.run("for-each-ref", "--format=%(refname:short)",
                           "refs/heads/wip/").splitlines())
    name, n = base, 1
    while name in existing:
        n += 1
        name = f"{base}-{n}"
    return name


def ensure_wip(project) -> str:
    git = project.git
    current = git.current_branch()
    if current.startswith("wip/"):
        return current
    existing = git.wip_branch()
    if existing:
        git.run("switch", existing)
        return existing
    if current != "main":
        raise PrintbenchError(f"Cannot start work from branch {current}; switch to main")
    name = _new_wip_name(git)
    git.run("switch", "-c", name)
    return name


def commit_turn(project, prompt) -> bool:
    git = project.git
    if not git.has_changes():
        return False
    ensure_wip(project)
    git.run("add", "-A")
    out = git.run("diff", "--cached", "--name-only", "-z")
    changed = [p for p in out.split("\0") if p]
    if not changed:
        return False
    return git.commit_all(turn_message(prompt, changed))


@dataclass
class Status:
    latest: object = None
    wip: object = None
    turns: int = 0
    changed_models: list = field(default_factory=list)
    suggested: object = None
    uncommitted: bool = False
    unsaved: list = field(default_factory=list)
    history_off: "str | None" = None


def _folders(project, ref: str) -> list:
    try:
        data = json.loads(project.git.show(f"{ref}:{_META}").decode("utf-8"))
    except (PrintbenchError, ValueError):
        return []
    return [m["folder"] for m in data.get("models", []) if "folder" in m]


def _owner(project, path: str, folders) -> str:
    """The model folder a changed path belongs to, "in/" for the user's input, else the path."""
    parts = path.split("/")
    if project.meta.format < 2:
        return parts[0] if parts[0] in folders else path
    if parts[0] == INPUT and len(parts) > 1:
        return f"{INPUT}/"
    if parts[0] in (SOURCE, OUTPUT) and len(parts) > 1 and parts[1] in folders:
        return parts[1]
    return path


def _expand(project, path: str) -> list:
    """The files behind a path from git status, which names only src/ or out/, and not the
    models in it, when nothing in that folder is tracked."""
    if project.meta.format < 2 or path not in (f"{SOURCE}/", f"{OUTPUT}/"):
        return [path]
    out = project.git.run("ls-files", "--others", "--exclude-standard", "-z", "--", path)
    return [p for p in out.split("\0") if p]


def _unsaved(project, folders) -> list:
    """Model folders, "in/" or other paths, with changes not yet committed in a turn."""
    raw = project.git._exec(["status", "--porcelain", "-z"], check=True).stdout
    entries = raw.decode("utf-8", "replace").split("\0")
    found, i = [], 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        if entry[0] in "RC":
            i += 1  # the next entry is the rename's or copy's original path
        for path in _expand(project, entry[3:]):
            item = _owner(project, path, folders)
            if item not in found:
                found.append(item)
    return found


def history_off(project) -> "str | None":
    """Why the per-turn commits cannot run in this folder, or None when they can."""
    git = project.git
    if git.is_linked_worktree():
        return ("this folder is a linked git worktree; "
                "open the project folder itself, without worktree isolation")
    branch = git.current_branch()
    if branch == "HEAD":
        return "no branch is checked out; switch to main"
    if branch != "main" and not branch.startswith("wip/"):
        return f"branch {branch} is not main or a work-in-progress branch; switch to main"
    return None


def status(project) -> Status:
    git = project.git
    st = Status(latest=latest_version(project), wip=git.wip_branch(),
                history_off=history_off(project))
    main_folders = set(_folders(project, "main"))
    current = [m.folder for m in project.meta.models]
    st.unsaved = _unsaved(project, main_folders.union(current))
    st.uncommitted = bool(st.unsaved)
    if st.wip is None:
        st.changed_models = [f for f in st.unsaved if f in current]
        if st.unsaved:
            st.suggested = suggest(st.latest, any(f not in main_folders for f in current))
        return st
    st.turns = int(git.run("rev-list", "--count", f"main..{st.wip}") or 0)
    wip_folders = _folders(project, st.wip)
    model_added = any(f not in main_folders for f in wip_folders)
    for folder in wip_folders:
        dirs = model_dirs(project.meta.format, folder)
        dirty = bool(git.run("status", "--porcelain", "--", *dirs))
        if dirty or _differs(git, st.wip, *dirs):
            st.changed_models.append(folder)
    st.suggested = suggest(st.latest, model_added)
    return st


def _reload_meta(project) -> None:
    project.meta = open_project(project.root).meta


def save_version(project, version, note) -> Version:
    """Merge the work in progress into main as a new tagged version."""
    git = project.git
    note = note.strip() if note else None
    commit_turn(project, "Final changes")
    wip = git.wip_branch()
    if wip is None:
        raise PrintbenchError("Nothing to save: no work in progress")
    ensure_wip(project)
    latest = latest_version(project)
    version = version or status(project).suggested
    if latest is not None and version <= latest:
        raise PrintbenchError(f"Version must be newer than {latest}")
    if git._exec(["merge-base", "--is-ancestor", "main", wip], check=False).returncode != 0:
        raise PrintbenchError("main moved since work started; cannot save safely")
    old_main = git.run("rev-parse", "--verify", "refs/heads/main")
    wip_sha = git.run("rev-parse", "--verify", f"refs/heads/{wip}")
    title = f"Version {version}"
    messages = ["-m", title] + (["-m", note] if note else [])
    new = git.run("commit-tree", f"{wip_sha}^{{tree}}", "-p", old_main, "-p", wip_sha, *messages)
    tagger = git.run("var", "GIT_COMMITTER_IDENT")
    tag_obj = git.run("mktag", input=(f"object {new}\ntype commit\ntag {version}\n"
                                      f"tagger {tagger}\n\n{note or title}\n"))
    # Move main and create the tag in one transaction: both happen or neither does.
    git.run("update-ref", "--stdin", input=(
        f"start\nupdate refs/heads/main {new} {old_main}\n"
        f"create refs/tags/{version} {tag_obj}\nprepare\ncommit\n"))
    git.run("switch", "main")
    git.run("branch", "-D", wip)
    _reload_meta(project)
    return version


def _differs(git, wip: str, *paths) -> bool:
    return git._exec(["diff", "--quiet", "main", wip, "--", *paths],
                     check=False).returncode != 0


def _return_to_main(project, outside: list) -> None:
    """Check out main, but leave in/ alone: no step removes or writes the user's files there,
    so they survive a step that fails. HEAD moves last, so discard can then run again."""
    git = project.git
    if git.current_branch() != "main":
        # git switch checks this, but it would also replace in/.
        elsewhere = git.run("for-each-ref", "--format=%(worktreepath)", "refs/heads/main")
        if elsewhere:
            raise PrintbenchError(f"Cannot discard: main is checked out in {elsewhere}")
    git.run("restore", "--source=main", "--staged", "--worktree", "--", *outside)
    git.run("clean", "-fd", "--", *outside)
    git.run("read-tree", "main")
    git.run("symbolic-ref", "-m", "discard", "HEAD", "refs/heads/main")
    if not os.path.lexists(project.root / INPUT) and git.run("ls-files", "--", INPUT):
        git.run("restore", "--", INPUT)  # the folder itself is part of the layout


def discard(project) -> None:
    """Throw away all work in progress and return to main. The user's input in in/ stays."""
    git = project.git
    wip = git.wip_branch()
    keeps_inputs = project.meta.format >= 2
    outside = [".", f":(exclude){INPUT}"] if keeps_inputs else ["."]
    if not git.run("status", "--porcelain", "--", *outside):
        only_inputs = wip is not None and _differs(git, wip) and not _differs(git, wip, *outside)
        if wip is None or only_inputs:
            raise PrintbenchError("Nothing to discard")
    if keeps_inputs:
        _return_to_main(project, outside)
    else:
        git.run("switch", "-f", "main")
        git.run("clean", "-fd")
    if wip is not None:
        git.run("branch", "-D", wip)
    _reload_meta(project)


def _valid_folder(folder) -> bool:
    """Only the shape slugify produces: no globs, pathspec magic, dots or separators."""
    return isinstance(folder, str) and _FOLDER_RE.fullmatch(folder) is not None


def restore(project, model: str, version: Version) -> None:
    """Replace one model's files with their content at a saved version, as work in progress."""
    git = project.git
    tag = str(version)
    if git._exec(["rev-parse", "-q", "--verify", f"refs/tags/{tag}"], check=False).returncode != 0:
        raise PrintbenchError(f"Version {version} not found")
    try:
        data = json.loads(git.show(f"refs/tags/{tag}:{_META}").decode("utf-8"))
    except (PrintbenchError, ValueError):
        data = {}
    found = next((m for m in data.get("models", [])
                  if model in (m.get("name"), m.get("folder"))), None)
    if found is None or not _valid_folder(found.get("folder")):
        raise PrintbenchError(f"Model {model} not in {version}")
    folder = found["folder"]
    if data.get("format", 1) != project.meta.format:
        raise PrintbenchError(f"Version {version} uses another project layout; "
                              "its models cannot be restored here")
    had_wip = git.wip_branch() is not None
    before_committed = commit_turn(project, "Before restore")
    wip = ensure_wip(project)
    lit = "--literal-pathspecs"
    for d in model_dirs(project.meta.format, folder):
        git.run(lit, "rm", "-r", "-q", "--ignore-unmatch", "--", d)
        if git.run(lit, "ls-tree", "-d", "--name-only", f"refs/tags/{tag}", "--", d):
            git.run(lit, "checkout", f"refs/tags/{tag}", "--", d)
    _reload_meta(project)
    if not any(m.folder == folder for m in project.meta.models):
        # The model was removed since that version: bring back its metadata too.
        project.meta.models.append(ModelMeta(name=found.get("name") or folder, folder=folder,
                                             filament=found.get("filament") or "PLA"))
        project.save_meta()
    restored = git.commit_all(f"Restore {found.get('name', folder)} from {version}")
    if not (had_wip or before_committed or restored):
        # Identical content: drop the empty work-in-progress branch this call created.
        git.run("switch", "main")
        git.run("branch", "-D", wip)
    _reload_meta(project)
