import json
import time
from dataclasses import dataclass, field

from printbench.errors import PrintbenchError
from printbench.versions import Version, latest_version, suggest

_MAX_MESSAGE = 72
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


def _folders(project, ref: str) -> list:
    try:
        data = json.loads(project.git.show(f"{ref}:{_META}").decode("utf-8"))
    except (PrintbenchError, ValueError):
        return []
    return [m["folder"] for m in data.get("models", []) if "folder" in m]


def status(project) -> Status:
    git = project.git
    st = Status(latest=latest_version(project), wip=git.wip_branch(),
                uncommitted=git.has_changes())
    if st.wip is None:
        return st
    st.turns = int(git.run("rev-list", "--count", f"main..{st.wip}") or 0)
    main_folders = set(_folders(project, "main"))
    wip_folders = _folders(project, st.wip)
    model_added = any(f not in main_folders for f in wip_folders)
    for folder in wip_folders:
        differs = git._exec(["diff", "--quiet", "main", st.wip, "--", folder],
                            check=False).returncode != 0
        dirty = bool(git.run("status", "--porcelain", "--", folder))
        if differs or dirty:
            st.changed_models.append(folder)
    st.suggested = suggest(st.latest, model_added)
    return st
