"""Common printers and their build volumes (X, Y, Z in mm), for setup's printer picker.

At most 4 brands and 4 models per brand: the setup question shows 4 options plus "Other".
"""

CATALOG = {
    "Bambu Lab": {
        "A1 mini": (180, 180, 180),
        "A1": (256, 256, 256),
        "P1S": (256, 256, 256),
        "X1 Carbon": (256, 256, 256),
    },
    "Prusa": {
        "MINI+": (180, 180, 180),
        "MK4S": (250, 210, 220),
        "Core One": (250, 220, 270),
        "XL": (360, 360, 360),
    },
    "Creality": {
        "Ender-3 V3 SE": (220, 220, 250),
        "Ender-3 V3 KE": (220, 220, 240),
        "K1C": (220, 220, 250),
        "K1 Max": (300, 300, 300),
    },
    "Elegoo": {
        "Neptune 4 Pro": (225, 225, 265),
        "Neptune 4 Plus": (320, 320, 385),
        "Neptune 4 Max": (420, 420, 480),
        "Centauri Carbon": (256, 256, 256),
    },
}


def _norm(name: str) -> str:
    return " ".join(name.split()).casefold()


def lookup(name: str) -> "tuple | None":
    """Build volume of "<Brand> <Model>", ignoring case and extra spaces; None if unknown."""
    key = _norm(name)
    for brand, models in CATALOG.items():
        for model, volume in models.items():
            if _norm(f"{brand} {model}") == key:
                return volume
    return None
