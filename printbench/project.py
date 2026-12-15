import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from printbench.agents_md import render_agents_md, render_readme
from printbench.config import Config, Printer
from printbench.errors import PrintbenchError
from printbench.gitops import Git
from printbench.layout import FORMAT, INPUT, OUTPUT, SOURCE, model_dirs
from printbench.slug import slugify

META_PATH = Path(".printbench") / "project.json"
_GITATTRIBUTES = "*.FCStd binary\n*.stl binary\n*.3mf binary\n"
_GITIGNORE = ".DS_Store\n*.FCBak\n*.FCStd1\n.claude/settings.local.json\n"


@dataclass
class ModelMeta:
    name: str
    folder: str
    filament: str


@dataclass
class ProjectMeta:
    format: int
    name: str
    slug: str
    printer: Printer
    models: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "format": self.format,
            "name": self.name,
            "slug": self.slug,
            "printer": self.printer.to_dict(),
            "models": [{"name": m.name, "folder": m.folder, "filament": m.filament}
                       for m in self.models],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ProjectMeta":
        return cls(
            format=d["format"],
            name=d["name"],
            slug=d["slug"],
            printer=Printer.from_dict(d["printer"]),
            models=[ModelMeta(m["name"], m["folder"], m["filament"]) for m in d.get("models", [])],
        )


class Project:
    def __init__(self, root: Path, meta: ProjectMeta):
        self.root = Path(root)
        self.meta = meta
        self.git = Git(self.root)

    def save_meta(self) -> None:
        path = self.root / META_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.meta.to_dict(), indent=2) + "\n", encoding="utf-8")

    def model(self, name_or_folder: str):
        for m in self.meta.models:
            if name_or_folder in (m.name, m.folder):
                return m
        return None


def create_project(cfg: Config, name: str, printer_name) -> Project:
    printer = cfg.printer(printer_name)
    slug = slugify(name)
    projects_dir = Path(cfg.projects_dir).expanduser()
    root = projects_dir / slug
    if root.exists():
        raise PrintbenchError(f"Project folder already exists: {root}")
    projects_dir.mkdir(parents=True, exist_ok=True)
    # Outside the try: a folder another process made in the meantime is not ours to remove.
    try:
        root.mkdir()
    except FileExistsError:
        raise PrintbenchError(f"Project folder already exists: {root}")
    try:
        meta = ProjectMeta(format=FORMAT, name=name, slug=slug, printer=printer, models=[])
        project = Project(root, meta)
        (root / "AGENTS.md").write_text(render_agents_md(meta), encoding="utf-8")
        (root / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
        (root / "README.md").write_text(render_readme(meta), encoding="utf-8")
        for folder in (INPUT, SOURCE, OUTPUT):
            (root / folder).mkdir()
            (root / folder / ".gitkeep").touch()  # git does not keep empty folders
        (root / ".gitattributes").write_text(_GITATTRIBUTES, encoding="utf-8")
        (root / ".gitignore").write_text(_GITIGNORE, encoding="utf-8")
        project.save_meta()
        project.git.init_main()
        project.git.commit_all(f"Create project {name}")
        return project
    except BaseException:
        shutil.rmtree(root, ignore_errors=True)
        raise


def open_project(path: Path) -> Project:
    path = Path(path)
    meta_file = path / META_PATH
    try:
        meta = ProjectMeta.from_dict(json.loads(meta_file.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise PrintbenchError(f"Cannot read project {meta_file}: {e}")
    return Project(path, meta)


def find_project(start: Path):
    current = Path(start).resolve()
    for d in (current, *current.parents):
        if (d / META_PATH).is_file():
            return open_project(d)
    return None


def add_model(project: Project, name: str, filament: str) -> ModelMeta:
    folder = slugify(name)
    if project.model(name) or project.model(folder):
        raise PrintbenchError(f"Model already exists: {name}")
    printer = project.meta.printer
    if filament not in printer.filaments:
        raise PrintbenchError(f"Filament {filament} not supported by {printer.name}")
    for d in model_dirs(project.meta.format, folder):
        (project.root / d).mkdir(parents=True, exist_ok=True)
    model = ModelMeta(name=name, folder=folder, filament=filament)
    project.meta.models.append(model)
    project.save_meta()
    return model
