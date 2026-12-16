"""Common printers and their build volumes (X, Y, Z in mm), for setup's printer picker.

Brand -> series -> model -> volume. Each level has 2 to 4 entries: a setup question shows
at most 4 options plus "Other".

The volume is the maker's published one. For a printer with two nozzles it is what one nozzle
reaches, because a part in one material must fit that (H2D: 325 mm wide, not the total 350).
"""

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
            "H2C": (325, 320, 325),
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
            "Neptune 3": (220, 220, 280),
            "Neptune 3 Pro": (225, 225, 280),
            "Neptune 3 Plus": (320, 320, 400),
            "Neptune 3 Max": (420, 420, 500),
        },
    },
}


def _norm(name: str) -> str:
    return " ".join(name.split()).casefold()


def lookup(name: str) -> "tuple | None":
    """Build volume of "<Brand> <Model>", ignoring case and extra spaces; None if unknown."""
    key = _norm(name)
    for brand, series in CATALOG.items():
        for models in series.values():
            for model, volume in models.items():
                if _norm(f"{brand} {model}") == key:
                    return volume
    return None
