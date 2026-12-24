# `check_printability` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An MCP tool that reports whether a model will print well, before it is exported.

**Architecture:** The MCP server reads the limits from `project.json` and calls the FreeCAD addon. The addon
meshes and measures each part. A module without FreeCAD imports picks samples and builds the report.

**Tech Stack:** Python standard library, FreeCAD `Mesh`, XML-RPC, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-24-check-printability-design.md`

## Global Constraints

- Standard library only. Addon modules have the prefix `printbench_`.
- Minimum wall = 2 x nozzle; for TPU at least 1.2 mm. Thickness tolerance 0.02 mm.
- Overhang limit 45° with 1° tolerance; regions below 1 mm² are left out.
- At most 2000 samples and 20 s for the model; fewer than 200 samples for a part gives at least `warn`.
- `where` has at most 5 entries, worst first.
- The check saves nothing and writes nothing to the project.
- `freecad_addon/VERSION`: 4.

## Review Focus

- The running addon is older than the server: say to restart FreeCAD, not a raw XML-RPC fault. (Task 2)
- `project.json` has no usable printer: a clear error, not a traceback. (Task 2)
- `PRINTBENCH_TIMEOUT` is below 20 s: sampling stops before the call times out. (Task 1)
- The mesh has zero-area facets: they are never sampled and do not crash. (Task 1)
- Many thin samples next to each other: `where` lists different places. (Task 1)

---

### Task 1: Report logic

**Files:** Create `freecad_addon/printbench_printability_logic.py`, `tests/test_printability_logic.py`.

**Interfaces (produces):**
- `sample_budget(timeout) -> float`: `min(20, timeout / 2)`
- `pick_samples(areas, count) -> [(facet index, u, v)]`: same result on every run, in mixed order
- `point_in_facet(points, u, v) -> (x, y, z)`
- `thickness(point, normal, hits) -> float | None`; `hits` is `[(point, facet normal)]`
- `overhang_regions(facets, bed_z) -> [{"at_mm", "area_mm2"}]`; `facets` is `[(points, normal, area)]`
- `build_report(limits, parts) -> dict`; a part has `name`, `label`, `size_mm`, `watertight`, `samples`
  (int), `thin` (`[(thickness, point)]`), `overhangs` (from `overhang_regions`)

- [ ] Write tests for each check at pass/warn/fail and at its limit, and for the Review Focus lines.
- [ ] Run `python3 -m unittest tests.test_printability_logic`; expect an import error.
- [ ] Implement; run again; expect OK.

### Task 2: Addon call and MCP tool

**Files:** Modify `freecad_addon/printbench_rpc.py`, `freecad_addon/VERSION`, `mcp/freecad_mcp/rpc_client.py`,
`mcp/freecad_mcp/tools.py`; tests in `tests/mcp/test_tools.py`, `tests/mcp/test_rpc_client.py`.

**Interfaces:**
- Consumes: all of Task 1.
- Produces: RPC `check_printability(fcstd, limits) -> {"ok": True, "report": dict} | {"ok": False, "error": str}`;
  `limits` has `build_volume_mm`, `nozzle_mm`, `min_wall_mm`, `max_overhang_deg`.

- [ ] Write tests: tool registered; limits for PLA and TPU; format 1 project; bad printer; failed check;
  old addon gives "Restart FreeCAD"; the 1.2 mm of TPU agrees with `AGENTS.md`.
- [ ] Run them; expect failures. Implement. Run again; expect OK.

### Task 3: Texts

**Files:** Modify `skills/print-design/SKILL.md`, `printbench/agents_md.py`; test in `tests/test_agents_md.py`.

- [ ] Test that `AGENTS.md` contains `check_printability` and `Z up`; run; expect a failure.
- [ ] Add the texts of the spec; run again; expect OK.

### Task 4: Verification

- [ ] `python3 -m unittest discover -s tests -t .`; expect OK.
- [ ] In real FreeCAD: plain box, 0.5 mm wall, thin pin, 45° chamfer, flat ledge, open shell.
