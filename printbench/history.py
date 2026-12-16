import json
import os
import shlex
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from printbench.errors import PrintbenchError
from printbench.layout import output_dir
from printbench.project import META_PATH, open_project
from printbench.versions import Version, latest_version
from printbench.work import _valid_folder

_FIELD, _RECORD = "\x1f", "\x1e"


@dataclass
class VersionInfo:
    version: Version
    date: str
    note: "str | None"
    models: list = field(default_factory=list)
    added: list = field(default_factory=list)


@dataclass
class ProjectSummary:
    name: str
    path: Path
    latest: "Version | None"
    models: list
    wip: bool
    error: "str | None" = None  # why the project could not be read


def _tag_meta(git, tag: str) -> dict:
    try:
        return json.loads(git.show(f"refs/tags/{tag}:{META_PATH.as_posix()}").decode("utf-8"))
    except (PrintbenchError, ValueError):
        return {}


def _folders(meta: dict) -> list:
    return [m["folder"] for m in meta.get("models", []) if "folder" in m]


def list_versions(project) -> list:
    """Saved versions, newest first."""
    git = project.git
    fmt = _FIELD.join(["%(refname:short)", "%(creatordate:short)", "%(contents)"]) + _RECORD
    out = git.run("for-each-ref", "refs/tags", f"--format={fmt}")
    entries = []
    for rec in out.split(_RECORD):
        rec = rec.strip()
        if not rec:
            continue
        tag, date, note = (rec.split(_FIELD) + ["", ""])[:3]
        try:
            entries.append((Version.parse(tag), date, note.strip()))
        except PrintbenchError:
            continue
    entries.sort(key=lambda e: e[0])
    infos, previous = [], set()
    for version, date, note in entries:
        models = _folders(_tag_meta(git, str(version)))
        added = [m for m in models if m not in previous]
        previous = set(models)
        infos.append(VersionInfo(version, date,
                                 None if not note or note == f"Version {version}" else note,
                                 models, added))
    return list(reversed(infos))


def list_projects(cfg) -> list:
    root = Path(cfg.projects_dir).expanduser()
    if not root.is_dir():
        return []
    found = []
    for d in root.iterdir():
        if not (d / META_PATH).is_file():
            continue
        try:
            project = open_project(d)
            found.append(ProjectSummary(
                name=project.meta.name, path=d, latest=latest_version(project),
                models=[m.folder for m in project.meta.models],
                wip=project.git.wip_branch() is not None))
        except (PrintbenchError, OSError, ValueError) as e:
            # One broken project must not hide the others.
            found.append(ProjectSummary(name=d.name, path=d, latest=None, models=[],
                                        wip=False, error=str(e)))
    return sorted(found, key=lambda s: s.name)


def _opener() -> list:
    env = os.environ.get("PRINTBENCH_OPEN_CMD")
    if env:
        return shlex.split(env)
    return ["open" if sys.platform == "darwin" else "xdg-open"]


def open_in_slicer(project, model: str, version) -> Path:
    label = str(version) if version else "working copy"
    if version is None:
        meta = project.model(model)
        folder, fmt = (meta.folder if meta else None), project.meta.format
    else:
        data = _tag_meta(project.git, str(version))
        found = next((m for m in data.get("models", [])
                      if model in (m.get("name"), m.get("folder"))), None)
        folder, fmt = (found.get("folder") if found else None), data.get("format", 1)
    if not _valid_folder(folder):
        raise PrintbenchError(f"No .3mf for {model} in {label}")
    rel = f"{output_dir(fmt, folder)}/{folder}.3mf"
    if version is None:
        path = project.root / rel
        if not path.is_file():
            raise PrintbenchError(f"No .3mf for {model} in {label}")
    else:
        try:
            data = project.git.show(f"refs/tags/{version}:{rel}")
        except PrintbenchError:
            raise PrintbenchError(f"No .3mf for {model} in {label}")
        path = Path(tempfile.mkdtemp(prefix="printbench-")) / f"{folder}-{version}.3mf"
        path.write_bytes(data)
    try:
        subprocess.run([*_opener(), str(path)], check=True)
    except (OSError, subprocess.CalledProcessError):
        raise PrintbenchError(f"Could not open {path}")
    return path
