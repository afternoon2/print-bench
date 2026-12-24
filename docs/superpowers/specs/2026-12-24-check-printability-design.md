# `check_printability`: design

Issue: https://github.com/afternoon2/print-bench/issues/21. Size: a project.

"Call" marks a choice made while writing this, not one the user made.

## Intent

The agent models and exports a part, but nothing checks that the part will print well. A new MCP tool
checks the model before the export, so the agent fixes problems or tells the user about them.

## Goals

- `check_printability` takes a model folder and returns pass/warn/fail for each check, with values.
- The `print-design` skill and `AGENTS.md` tell the agent to run it before `export_model`.
- Unit tests cover the report logic without FreeCAD.

## Non-goals

- Other print orientations. The user decided: parts are checked as modelled, Z up, and the agent is told
  to model that way.
- Repairing the model, slicing, support generation, or checks of gaps and fits between parts.
- Rewriting `AGENTS.md` in projects that exist already. They learn about the tool from the skill.
- Blocking `export_model`. The tool reports; it never prevents an export.

A failure even if it works: so many false alarms that the agent learns to ignore the report.

## Approaches

1. **A new call in the FreeCAD addon (chosen by the user).** The server reads the limits, the addon
   measures, a FreeCAD-free module decides. Same structure as `export_model`. Users need the new addon.
2. A script sent through `run_python`. No addon update, but the geometry code is a string, hard to test,
   and shares a namespace with the agent's code.
3. A temporary STL analysed in plain Python. Fully testable, but needs its own ray casting, and is slow.

## Design

### Parts

- `mcp/freecad_mcp/tools.py`: registers the tool with the same arguments as `export_model` (`folder`,
  `project_dir`). Reads the limits, calls the addon, returns the report as JSON text.
- `mcp/freecad_mcp/rpc_client.py`: `check_printability(fcstd, limits)`. It also sends its own timeout,
  because FreeCAD can run with another `PRINTBENCH_TIMEOUT`.
- `freecad_addon/printbench_rpc.py`: the handler. Finds the document with `choose_document` and the parts
  with `select_export_objects`, as the export does, and takes the measurements.
- `freecad_addon/printbench_printability_logic.py`: no FreeCAD imports. Picks sample points, groups
  overhang facets, and turns measurements into the report.
- `freecad_addon/VERSION`: 3 to 4.

The check recomputes the document, as the export does. It does not save it and writes nothing to the project.

### Limits

From `.printbench/project.json`: build volume, nozzle, and the filament of the model.
Minimum wall = 2 x nozzle. For TPU it is at least 1.2 mm. `AGENTS.md` states the same rule, and a test
keeps the two in agreement.

### Mesh

Each part is exported on its own with `Mesh.export` to a temporary STL outside the project, read back, and
deleted. The check then sees the geometry that `export_model` writes. Parts are checked one by one,
because two overlapping solids in one mesh still count as closed.

### Checks

| Check | pass | warn | fail |
|---|---|---|---|
| `build_volume` | fits | | does not fit |
| `watertight` | `isSolid()` and no non-manifolds | | otherwise |
| `thin_walls` | none | a wall from the nozzle width up to the minimum wall | |
| `tiny_features` | none | | a wall or feature below the nozzle width |
| `overhangs` | none | any steeper than 45° | |

- **Build volume:** compares sizes, not position. The slicer places the part on the bed. The part may turn
  90° around Z. (Call)
- **Thin walls, tiny features:** one set of samples serves both. From a point on the surface, a ray goes
  inward along the normal. The distance to the point where it leaves the material is the thickness; in
  overlapping solids that is not the first surface. A sample counts only if the surface there faces the
  opposite way within 30°, and if the wall does not run out to a sharp edge. So chamfers and the tips of
  ramps are no false alarm.
  Limits have a tolerance of 0.02 mm, because the mesh approximates curves. (Call)
- **Overhangs:** a facet counts if it faces down and is more than 45° from vertical, with a tolerance of
  1°, so a 45° chamfer passes. Facets on the bed (lowest Z of the part) do not count. Regions below
  1 mm² are left out. Bridges and the tops of horizontal holes do count, so this check only warns. (Call)
- If a mesh is not watertight, thickness has no meaning: those two checks give `warn` with the reason
  that they did not run. (Call)

### Sampling

- Use `Mesh.foraminate`, which returns all hits. `nearestFacetOnRay` cannot be used: it looks both ways
  along the line and returns the start surface (tested in FreeCAD 26.3).
- At most 2000 points for the whole model, but never fewer than 200 for a part. Half are spread by area; half are spread over the facets,
  because small features have little area but many facets. The choice is the same on every run. (Call)
- A ray took 0.7 ms on 16,000 facets and 1.6 ms on 32,000. FreeCAD's window is blocked meanwhile, so
  sampling stops after 20 s in total, shared between the parts, or after half of the time that the caller
  still waits. Recompute and export do not count toward the 20 s. (Call)
- The report gives the number of samples. If a part has fewer than 200, because time ran
  out, its thickness checks give at least `warn`, with a `reason`. Sampling can miss a very small spot; the tool description says so.

### Report

```json
{
  "status": "warn",
  "limits": {"build_volume_mm": [250, 210, 220], "nozzle_mm": 0.4, "min_wall_mm": 0.8, "max_overhang_deg": 45},
  "parts": [{
    "name": "Body", "label": "Hook", "status": "warn",
    "checks": {
      "build_volume": {"status": "pass", "size_mm": [40, 20, 60]},
      "watertight": {"status": "pass"},
      "thin_walls": {"status": "warn", "samples": 2000, "count": 31, "min_mm": 0.6,
                     "where": [{"at_mm": [12.0, 3.1, 40.0], "thickness_mm": 0.6}]},
      "tiny_features": {"status": "pass", "samples": 2000, "count": 0},
      "overhangs": {"status": "warn", "area_mm2": 84.2,
                    "where": [{"at_mm": [20.0, 10.0, 55.0], "area_mm2": 84.2}]}
    }
  }]
}
```

`status` is the worst status below it. `where` has at most 5 entries, worst first, in the coordinates of
the exported mesh. A check that is not `pass` can have a `reason` in words.

### Errors

As for `export_model`: an invalid folder, no matching document, or no visible solids gives a text error.
If the running addon does not know the call, the error says to restart FreeCAD to load the new addon.

### Texts

- Skill: model each part in print orientation, Z up, with its flat side down. Run `check_printability`
  before `export_model`. Fix every `fail`. Fix each `warn` or tell the user about it. After a fix, run it
  again. Written in Simplified Technical English with the `asd-ste100` skill, if it is available.
- `AGENTS.md` template: the same rules in short.
- `README.md`: only if it lists the tools or describes the export step.

### Tests

- Logic: every check at pass, warn and fail and at its limits; tolerances; bed facets; region grouping;
  sample choice; worst status; parts with too few samples; an open mesh.
- Server: the tool is registered, passes the right limits (also TPU and older projects), and reports
  errors, including an old addon.
- By hand in a real FreeCAD, because CI has none: a plain box, a 0.5 mm wall, a thin pin, a 45° chamfer,
  a flat ledge, an open shell.

## Left to the builder

Names inside the modules, exact wording of messages, and how the samples are spread.
