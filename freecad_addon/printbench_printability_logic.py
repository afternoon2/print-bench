"""FreeCAD-independent part of the check_printability RPC.

Imports no FreeCAD modules so it is unit-testable off-GUI. printbench_rpc.py measures the
meshes; this module picks the sample points and turns the measurements into the report.
Points and normals are (x, y, z) in mm, in the coordinates of the exported mesh.
"""

import bisect
import itertools
import math
import random

MAX_SAMPLES = 2000        # for the whole model
MIN_SAMPLES = 200         # fewer for a part: its thickness checks cannot pass
MAX_SECONDS = 20.0        # FreeCAD's window is blocked while it samples
MAX_OVERHANG_DEG = 45

_THICKNESS_TOLERANCE = 0.02  # a mesh only approximates curves
_SIZE_TOLERANCE = 0.01
_ANGLE_TOLERANCE_DEG = 1
_OPPOSITE_DEG = 30        # a wall's two sides are parallel within this angle
_START_GAP = 0.001        # a hit this close is the surface the ray starts from
_BED_GAP = 0.01
_MIN_REGION_MM2 = 1.0
_MAX_PLACES = 5
_PLACE_DISTANCE = 5.0     # samples closer than this are one place in the report
_RANK = {"pass": 0, "warn": 1, "fail": 2}


def sample_budget(timeout):
    """Seconds to spend on samples when the caller waits `timeout` seconds for the result."""
    return min(MAX_SECONDS, timeout / 2)


def pick_samples(areas, count):
    """Return `count` samples as (facet index, u, v) for point_in_facet.

    Half are spread by area. Half are spread over the facets, because small features have
    little area but many facets. The order is mixed, so a prefix is also a fair sample.
    """
    facets = [i for i, area in enumerate(areas) if area > 0]
    if not facets:
        return []
    rng = random.Random(0)
    by_area = count - count // 2
    ends = list(itertools.accumulate(areas[i] for i in facets))
    chosen = [facets[min(bisect.bisect_right(ends, (k + rng.random()) / by_area * ends[-1]),
                         len(facets) - 1)]
              for k in range(by_area)]
    step = len(facets) / max(count // 2, 1)
    if step < 1:
        chosen += [facets[k % len(facets)] for k in range(count // 2)]
    else:
        chosen += [facets[int((k + rng.random()) * step)] for k in range(count // 2)]
    rng.shuffle(chosen)
    return [(i, rng.random(), rng.random()) for i in chosen]


def point_in_facet(points, u, v):
    if u + v > 1:
        u, v = 1 - u, 1 - v
    a, b, c = points
    return tuple(a[k] + u * (b[k] - a[k]) + v * (c[k] - a[k]) for k in range(3))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def thickness(point, normal, hits):
    """Return the thickness of the wall below `point`, or None if that is not a wall.

    `normal` points out of the part. `hits` are the (point, facet normal) pairs where the
    line through `point` along `normal` meets the mesh, in both directions.
    """
    inside = [(-_dot([h - p for h, p in zip(hit, point)], normal), facet_normal)
              for hit, facet_normal in hits]
    inside = [(d, n) for d, n in inside if d > _START_GAP]
    if not inside:
        return None
    nearest = min(d for d, _ in inside)
    # A ray through an edge meets two facets at the same distance.
    if any(_dot(n, normal) <= -math.cos(math.radians(_OPPOSITE_DEG))
           for d, n in inside if d - nearest <= _START_GAP):
        return nearest
    return None


def overhang_regions(facets, bed_z):
    """Group the overhanging facets, (points, normal, area) each, into connected regions."""
    limit = -math.sin(math.radians(MAX_OVERHANG_DEG + _ANGLE_TOLERANCE_DEG))
    steep = [(points, area) for points, normal, area in facets
             if area > 0 and normal[2] < limit
             and max(p[2] for p in points) > bed_z + _BED_GAP]
    parent = list(range(len(steep)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owner = {}
    for i, (points, _) in enumerate(steep):
        for p in points:
            j = owner.setdefault(tuple(round(c, 3) for c in p), i)
            parent[root(i)] = root(j)
    groups = {}
    for i in range(len(steep)):
        groups.setdefault(root(i), []).append(steep[i])
    regions = []
    for group in groups.values():
        total = sum(area for _, area in group)
        if total >= _MIN_REGION_MM2:
            # The middle of the largest facet; the middle of a ring would be in its hole.
            largest = max(group, key=lambda f: f[1])[0]
            regions.append({"at_mm": _round([sum(p[k] for p in largest) / 3 for k in range(3)]),
                            "area_mm2": round(total, 1)})
    return sorted(regions, key=lambda r: -r["area_mm2"])


def _round(values):
    return [round(v, 2) for v in values]


def _worst(statuses):
    return max(statuses, key=_RANK.__getitem__, default="pass")


def _build_volume(size, volume):
    fits = (size[2] <= volume[2] + _SIZE_TOLERANCE
            and all(s <= v + _SIZE_TOLERANCE
                    for s, v in zip(sorted(size[:2]), sorted(volume[:2]))))
    return {"status": "pass" if fits else "fail", "size_mm": _round(size)}


def _places(found):
    places = []
    for value, point in sorted(found):
        if all(math.dist(point, p) >= _PLACE_DISTANCE for _, p in places):
            places.append((value, point))
            if len(places) == _MAX_PLACES:
                break
    return [{"at_mm": _round(p), "thickness_mm": round(t, 2)} for t, p in places]


def _thickness_check(part, found, bad_status):
    if not part["watertight"]:
        return {"status": "warn", "samples": 0, "count": 0,
                "reason": "Not checked: the mesh is not watertight."}
    check = {"status": bad_status if found else "pass",
             "samples": part["samples"], "count": len(found)}
    if found:
        check["min_mm"] = round(min(t for t, _ in found), 2)
        check["where"] = _places(found)
    if part["samples"] < MIN_SAMPLES:
        check["status"] = _worst([check["status"], "warn"])
        check["reason"] = (f"Only {part['samples']} points were checked: the model is too "
                           "detailed or has too many parts for a full check.")
    return check


def _part_report(limits, part):
    nozzle = limits["nozzle_mm"] - _THICKNESS_TOLERANCE
    wall = limits["min_wall_mm"] - _THICKNESS_TOLERANCE
    overhangs = {"status": "warn" if part["overhangs"] else "pass",
                 "area_mm2": round(sum(r["area_mm2"] for r in part["overhangs"]), 1)}
    if part["overhangs"]:
        overhangs["where"] = part["overhangs"][:_MAX_PLACES]
    checks = {
        "build_volume": _build_volume(part["size_mm"], limits["build_volume_mm"]),
        "watertight": {"status": "pass" if part["watertight"] else "fail"},
        "thin_walls": _thickness_check(
            part, [s for s in part["thin"] if nozzle <= s[0] < wall], "warn"),
        "tiny_features": _thickness_check(
            part, [s for s in part["thin"] if s[0] < nozzle], "fail"),
        "overhangs": overhangs,
    }
    return {"name": part["name"], "label": part["label"],
            "status": _worst([c["status"] for c in checks.values()]), "checks": checks}


def build_report(limits, parts):
    """Return the report for the measured parts.

    `parts` holds a dict for each part: "name", "label", "size_mm", "watertight",
    "samples" (number of points measured), "thin" ((thickness, point) for at least every
    sample below the minimum wall) and "overhangs" (from overhang_regions).
    """
    reports = [_part_report(limits, part) for part in parts]
    return {"status": _worst([r["status"] for r in reports]), 
            "limits": {**limits, "max_overhang_deg": MAX_OVERHANG_DEG},
            "parts": reports}
