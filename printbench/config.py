import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from printbench.errors import PrintbenchError

FILAMENTS = ("PLA", "PETG", "ABS", "ASA", "TPU", "PA", "PC")
DEFAULT_PROJECTS_DIR = "~/Documents/3D Prints"
DEFAULT_FREECAD_APP = "/Applications/FreeCAD.app"


@dataclass
class Printer:
    name: str
    build_volume_mm: list
    nozzle_mm: float = 0.4
    clearance_mm: float = 0.2
    multi_material: bool = False
    filaments: list = field(default_factory=lambda: ["PLA"])

    def min_wall_mm(self) -> float:
        return 2 * self.nozzle_mm

    def validate(self) -> None:
        if not self.name or not self.name.strip():
            raise PrintbenchError("Printer name must not be empty")
        if len(self.build_volume_mm) != 3 or any(d <= 0 for d in self.build_volume_mm):
            raise PrintbenchError("Build volume needs 3 dimensions greater than 0")
        if self.nozzle_mm <= 0:
            raise PrintbenchError("Nozzle must be greater than 0")
        if self.clearance_mm < 0:
            raise PrintbenchError("Clearance must not be negative")
        if not self.filaments:
            raise PrintbenchError("Printer needs at least one filament")
        bad = [f for f in self.filaments if f not in FILAMENTS]
        if bad:
            raise PrintbenchError(
                f"Unknown filament {', '.join(bad)} (supported: {', '.join(FILAMENTS)})")

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "build_volume_mm": list(self.build_volume_mm),
            "nozzle_mm": self.nozzle_mm,
            "clearance_mm": self.clearance_mm,
            "multi_material": self.multi_material,
            "filaments": list(self.filaments),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Printer":
        return cls(
            name=d["name"],
            build_volume_mm=list(d["build_volume_mm"]),
            nozzle_mm=d.get("nozzle_mm", 0.4),
            clearance_mm=d.get("clearance_mm", 0.2),
            multi_material=d.get("multi_material", False),
            filaments=list(d.get("filaments", ["PLA"])),
        )


@dataclass
class Config:
    projects_dir: str = DEFAULT_PROJECTS_DIR
    freecad_app: str = DEFAULT_FREECAD_APP
    default_printer: "str | None" = None
    printers: list = field(default_factory=list)
    agent_command: "str | None" = None

    def printer(self, name: "str | None" = None) -> Printer:
        if name is None:
            name = self.default_printer
            if name is None:
                raise PrintbenchError("No default printer configured; run: printbench printer add")
        for p in self.printers:
            if p.name == name:
                return p
        raise PrintbenchError(f"Unknown printer: {name}")


def config_dir() -> Path:
    env = os.environ.get("PRINTBENCH_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".config" / "printbench"


def _config_path() -> Path:
    return config_dir() / "config.json"


def load_config() -> Config:
    path = _config_path()
    if not path.exists():
        return Config()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise PrintbenchError(f"Cannot read config {path}: {e}")
    if not isinstance(data, dict):
        raise PrintbenchError(f"Cannot read config {path}: it is not a JSON object")
    try:
        printers = [Printer.from_dict(p) for p in data.get("printers", [])]
    except KeyError as e:
        raise PrintbenchError(f"Cannot read config {path}: a printer has no {e}")
    except (AttributeError, TypeError, ValueError) as e:
        raise PrintbenchError(f"Cannot read config {path}: the printers are not valid ({e})")
    agent = data.get("agent_command")
    return Config(
        projects_dir=data.get("projects_dir", DEFAULT_PROJECTS_DIR),
        freecad_app=data.get("freecad_app", DEFAULT_FREECAD_APP),
        default_printer=data.get("default_printer"),
        agent_command=agent if isinstance(agent, str) else None,
        printers=printers,
    )


def save_config(cfg: Config) -> None:
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "projects_dir": cfg.projects_dir,
        "freecad_app": cfg.freecad_app,
        "default_printer": cfg.default_printer,
        "agent_command": cfg.agent_command,
        "printers": [p.to_dict() for p in cfg.printers],
    }
    # Keep non-ASCII paths literal: lib/find-python.sh reads freecad_app with sed.
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
