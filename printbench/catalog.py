"""Common printers and their build volumes (X, Y, Z in mm), for setup's printer picker.

Brand -> series -> model -> volume. Each level has 2 to 4 entries: a setup question shows
at most 4 options plus "Other".

The volume is the maker's published one. For a printer with two nozzles it is what one nozzle
reaches, because a part in one material must fit that (H2D: 325 mm wide, not the total 350).
Add a model only if the maker's spec or slicer profile confirms its volume. Users add the others
to their own list.

The user's own printers are in catalog.json in the config folder, as brand -> model ->
[X, Y, Z]. They have no series, and they win over a built-in printer with the same name.
"""
import json
import sys
from pathlib import Path

from printbench.config import config_dir
from printbench.errors import PrintbenchError

CATALOG = {
    "Bambu Lab": {
        "A series": {
            "A1 mini": (180, 180, 180),
            "A1": (256, 256, 256),
            "A2L": (330, 320, 325),
        },
        "P series": {
            "P1S": (256, 256, 256),
            "P2S": (256, 256, 256),
            "P1P": (256, 256, 256),
            "P3C": (256, 256, 260),
        },
        "X series": {
            "X1 Carbon": (256, 256, 256),
            "X2D": (256, 256, 260),
            "X1E": (256, 256, 256),
            "X1": (256, 256, 256),
        },
        "H series": {
            "H2D": (325, 320, 325),
            "H2S": (340, 320, 340),
            "H3C": (330, 320, 325),
        },
    },
    "Prusa": {
        "Core One series": {
            "Core One": (250, 220, 270),
            "Core One L": (300, 300, 330),
            "Core One INDX": (248, 205, 270),
            "Core One L INDX": (298, 275, 330),
        },
        "MK series": {
            "MK4S": (250, 210, 220),
            "MK4": (250, 210, 220),
            "MK3.5": (250, 210, 210),
            "MK3S+": (250, 210, 210),
        },
        "MINI and XL": {
            "MINI+": (180, 180, 180),
            "XL": (360, 360, 360),
        },
    },
    "Creality": {
        "Ender-3 V3 series": {
            "Ender-3 V3 SE": (220, 220, 250),
            "Ender-3 V3 KE": (220, 220, 240),
            "Ender-3 V3": (220, 220, 250),
            "Ender-3 V3 Plus": (300, 300, 330),
        },
        "K1 series": {
            "K1C": (220, 220, 250),
            "K1": (220, 220, 250),
            "K1 SE": (220, 220, 250),
            "K1 Max": (300, 300, 300),
        },
        "K2 series": {
            "K2": (260, 260, 260),
            "K2 SE": (220, 215, 245),
            "K2 Pro": (300, 300, 300),
            "K2 Plus": (350, 350, 350),
        },
        "Hi, SPARKX, K3, Ender-3 V4": {
            "Hi": (260, 260, 300),
            "SPARKX i7": (260, 260, 255),
            "K3": (260, 260, 260),
            "Ender-3 V4": (220, 220, 235),
        },
    },
    "Elegoo": {
        "Centauri series": {
            "Centauri Carbon": (256, 256, 256),
            "Centauri Carbon 2": (256, 256, 256),
            "Centauri": (256, 256, 256),
            "Centauri 2": (256, 256, 256),
        },
        "Neptune 4 series": {
            "Neptune 4": (225, 225, 265),
            "Neptune 4 Pro": (225, 225, 265),
            "Neptune 4 Plus": (320, 320, 385),
            "Neptune 4 Max": (420, 420, 480),
        },
        "Neptune 3 series": {
            "Neptune 3 Pro": (225, 225, 280),
            "Neptune 3 Plus": (320, 320, 400),
            "Neptune 3 Max": (420, 420, 500),
        },
    },
}


def _clean(name: str) -> str:
    return " ".join(name.split())


def _norm(name: str) -> str:
    return _clean(name).casefold()


def _own_path() -> Path:
    return config_dir() / "catalog.json"


def _volume(value) -> tuple:
    """Check one build volume. Whole numbers become int, so the file stays easy to read."""
    if (not isinstance(value, (list, tuple)) or len(value) != 3
            or any(isinstance(d, bool) or not isinstance(d, (int, float)) for d in value)
            or any(not 0 < d <= sys.float_info.max for d in value)):  # also no nan, inf
        raise PrintbenchError("Build volume needs 3 dimensions greater than 0")
    return tuple(int(d) if d == int(d) else d for d in value)


def load_own() -> dict:
    """The user's own printers: brand -> model -> volume. Empty if there is no file."""
    path = _own_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise PrintbenchError(f"Cannot read your printer list {path}: {e}")
    if not isinstance(data, dict):
        raise PrintbenchError(f"Cannot read your printer list {path}: expected brands in {{}}")
    own = {}
    for brand, models in data.items():
        if not brand.strip() or not isinstance(models, dict):
            raise PrintbenchError(
                f"Cannot read your printer list {path}: brand '{brand}' needs a name and models in {{}}")
        own[brand] = {}
        for model, volume in models.items():
            if not model.strip():
                raise PrintbenchError(
                    f"Cannot read your printer list {path}: brand '{brand}' has a model without a name")
            try:
                own[brand][model] = _volume(volume)
            except PrintbenchError as e:
                raise PrintbenchError(
                    f"Cannot read your printer list {path}: {brand} {model}: {e}")
    return own


def _save_own(own: dict) -> None:
    path = _own_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(own, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _drop(own: dict, name: str) -> "str | None":
    """Remove the printer called name from own. Return its stored name, None if it is not there.

    A hand-written file can hold one printer in more than one spelling, so remove every match.
    """
    found = [(brand, model) for brand, models in own.items() for model in models
             if _norm(f"{brand} {model}") == _norm(name)]
    for brand, model in found:
        del own[brand][model]
        if not own[brand]:
            del own[brand]
    return " ".join(found[0]) if found else None


def add_own(brand: str, model: str, volume) -> "tuple[str, bool]":
    """Add a printer to the user's list, or replace it. Return its name and if it was there."""
    brand, model = _clean(brand), _clean(model)
    if not brand or not model:
        raise PrintbenchError("Printer brand and model must not be empty")
    volume = _volume(volume)
    own = load_own()
    replaced = _drop(own, f"{brand} {model}") is not None
    brand = next((b for b in own if _norm(b) == _norm(brand)), brand)
    own.setdefault(brand, {})[model] = volume
    _save_own(own)
    return f"{brand} {model}", replaced


def remove_own(brand: str, model: str) -> str:
    own = load_own()
    removed = _drop(own, f"{brand} {model}")
    if removed is None:
        raise PrintbenchError(f"Not in your printer list: {_clean(f'{brand} {model}')}")
    _save_own(own)
    return removed


def lookup(name: str) -> "tuple | None":
    """Build volume of "<Brand> <Model>", ignoring case and extra spaces; None if unknown.

    If the user's list cannot be read, a built-in printer still works, with a warning.
    """
    key = _norm(name)
    built_in = {brand: {m: v for models in series.values() for m, v in models.items()}
                for brand, series in CATALOG.items()}
    try:
        own, problem = load_own(), None
    except PrintbenchError as e:
        own, problem = {}, e
    for catalog in (own, built_in):
        for brand, models in catalog.items():
            for model, volume in models.items():
                if _norm(f"{brand} {model}") == key:
                    if problem:
                        print(f"warning: {problem}. Using the built-in volume of {brand} {model}.",
                              file=sys.stderr)
                    return volume
    if problem:
        raise problem
    return None
