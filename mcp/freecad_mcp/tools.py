"""Registers the agent-facing MCP tools onto an MCPServer."""

import json
import os
import re

from . import headless as _headless
from .rpc_client import FreeCADConnectionError

_VIEWS = ["iso", "front", "rear", "top", "bottom", "left", "right"]
_FOLDER_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_META = os.path.join(".printbench", "project.json")


def _text(s):
    return [{"type": "text", "text": s}]


class _InvalidModel(Exception):
    pass


def _model_files(args):
    """Return the absolute (.FCStd, .stl, .3mf) paths of a model.

    Projects with "format" 2 keep them in src/<folder>/ and out/<folder>/, older ones
    together in <folder>/ (the same rule as printbench/layout.py).
    Raises _InvalidModel if the project or the folder is not valid.
    """
    folder = args.get("folder")
    project_dir = (args.get("project_dir") or os.environ.get("CLAUDE_PROJECT_DIR")
                   or os.getcwd())
    project_dir = os.path.abspath(project_dir)
    if not isinstance(folder, str) or not _FOLDER_RE.fullmatch(folder):
        raise _InvalidModel(
            f"Invalid model folder {folder!r}: use the model's folder name "
            "(lowercase letters, digits and hyphens).")
    meta_path = os.path.join(project_dir, _META)
    if not os.path.isfile(meta_path):
        raise _InvalidModel(
            f"{project_dir} is not a print-bench project (no {_META}). "
            "Pass project_dir or work inside a print-bench project.")
    try:
        with open(meta_path, encoding="utf-8") as fh:
            meta = json.load(fh)
        legacy = meta.get("format", 1) < 2
        folders = [m.get("folder") for m in meta.get("models", []) if isinstance(m, dict)]
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        raise _InvalidModel(f"Cannot read {meta_path}: {exc}") from exc
    if folder not in folders:
        known = ", ".join(f for f in folders if isinstance(f, str)) or "none"
        raise _InvalidModel(
            f"No model folder {folder!r} in project {project_dir}. Models: {known}.")
    src, out = (os.path.join(project_dir, *([] if legacy else [top]), folder, folder)
                for top in ("src", "out"))
    return src + ".FCStd", out + ".stl", out + ".3mf"


_MODEL_SCHEMA = {
    "type": "object",
    "properties": {
        "folder": {"type": "string",
                   "description": "The model's folder name in the project, e.g. wall-hook"},
        "project_dir": {"type": "string",
                        "description": "Project folder; omit to use the current project"}},
    "required": ["folder"],
}


def register_tools(server, client, run_headless=_headless.run_headless):
    # -- run_python -------------------------------------------------------
    def run_python(args):
        result = client.run_python(args["code"])  # may raise FreeCADConnectionError
        if result.get("ok"):
            parts = []
            if result.get("stdout"):
                parts.append("stdout:\n" + result["stdout"].rstrip("\n"))
            parts.append("result: " + (result.get("result_repr") or "None"))
            if result.get("error"):
                parts.append("\n[post-processing warning]\n" + result["error"])
            return _text("\n".join(parts))
        return _text(
            "Python error:\n"
            + (result.get("traceback") or result.get("error") or "unknown error"))

    server.register_tool(
        "run_python",
        "Execute Python inside the running FreeCAD GUI. Pre-bound names: "
        "FreeCAD, FreeCADGui, App, Gui, Doc (active document). The value of the "
        "last expression is returned as result. Use for all modeling operations.",
        {"type": "object",
         "properties": {"code": {"type": "string", "description": "Python source to run"}},
         "required": ["code"]},
        run_python,
    )

    # -- get_screenshot ---------------------------------------------------
    def get_screenshot(args):
        view = args.get("view", "iso")
        width = int(args.get("width", 800))
        height = int(args.get("height", 600))
        result = client.get_screenshot(view, width, height)
        if not result.get("ok"):
            return _text("Screenshot failed: " + (result.get("error") or "unknown"))
        return [{"type": "image", "data": result["image_b64"], "mimeType": "image/png"}]

    server.register_tool(
        "get_screenshot",
        "Capture the FreeCAD 3D viewport and return it as an image so you can "
        "visually verify your work. Requires the GUI to be running.",
        {"type": "object",
         "properties": {
             "view": {"type": "string", "enum": _VIEWS, "default": "iso"},
             "width": {"type": "integer", "default": 800},
             "height": {"type": "integer", "default": 600}}},
        get_screenshot,
    )

    # -- get_scene --------------------------------------------------------
    def get_scene(args):
        info = client.get_document_info()
        objects = client.get_objects(args.get("doc"))
        return _text(json.dumps({"document": info, "objects": objects}, indent=2))

    server.register_tool(
        "get_scene",
        "Return a text snapshot of the active FreeCAD document and its objects "
        "(names, labels, types, visibility) for grounding.",
        {"type": "object",
         "properties": {"doc": {"type": "string",
                                "description": "Document name; omit for active"}}},
        get_scene,
    )

    # -- run_headless -----------------------------------------------------
    def run_headless_tool(args):
        timeout = int(args.get("timeout", 60))
        result = run_headless(args["script"], timeout=timeout)
        return _text(
            f"returncode: {result['returncode']}\n"
            f"stdout:\n{result.get('stdout', '')}\n"
            f"stderr:\n{result.get('stderr', '')}")

    server.register_tool(
        "run_headless",
        "Run a FreeCAD Python script in a headless freecadcmd subprocess (no GUI). "
        "Use for batch work or exports when the GUI is not available.",
        {"type": "object",
         "properties": {
             "script": {"type": "string", "description": "Python script to run"},
             "timeout": {"type": "integer", "default": 60}},
         "required": ["script"]},
        run_headless_tool,
    )

    # -- connection_status ------------------------------------------------
    def connection_status(args):
        try:
            info = client.ping()
        except FreeCADConnectionError as exc:
            return _text(f"NOT connected to FreeCAD GUI.\n{exc}")
        return _text(f"Connected to FreeCAD GUI (version {info.get('version')}).")

    server.register_tool(
        "connection_status",
        "Check whether the live FreeCAD GUI is reachable. If not, use run_headless.",
        {"type": "object", "properties": {}},
        connection_status,
    )

    # -- export_model -----------------------------------------------------
    def export_model(args):
        try:
            fcstd, stl, threemf = _model_files(args)
        except _InvalidModel as exc:
            return _text(f"Error: {exc}")
        # The bridge only creates the .FCStd's folder; git does not keep an empty out/<folder>/.
        os.makedirs(os.path.dirname(stl), exist_ok=True)
        result = client.export_model(fcstd, stl, threemf)
        if not result.get("ok"):
            return _text("Export failed: " + (result.get("error") or "unknown error"))
        return _text(f"Exported model {args['folder']!r}:\n"
                     + "\n".join(result.get("files") or []))

    server.register_tool(
        "export_model",
        "Save a model of the current print-bench project. Saves the model's "
        "FreeCAD document as src/<folder>/<folder>.FCStd and writes "
        "out/<folder>/<folder>.stl and out/<folder>/<folder>.3mf from the visible solids "
        "(all three in <folder>/ in older projects without src/ and out/). Call it at the "
        "end of every change. The active FreeCAD document must be this model's document "
        "or a new, unsaved document.",
        _MODEL_SCHEMA,
        export_model,
    )

    # -- close_model ------------------------------------------------------
    def close_model(args):
        try:
            fcstd = _model_files(args)[0]
        except _InvalidModel as exc:
            return _text(f"Error: {exc}")
        result = client.close_document(fcstd)
        if not result.get("ok"):
            return _text("Close failed: " + (result.get("error") or "unknown error"))
        if result.get("closed"):
            return _text(f"Closed the FreeCAD document {fcstd} without saving.")
        return _text(f"{fcstd} was not open in FreeCAD.")

    server.register_tool(
        "close_model",
        "Close the FreeCAD document of a model in the current print-bench project "
        "(src/<folder>/<folder>.FCStd) without saving. Call it before the model's files "
        "are discarded or restored. Does nothing if the document is not open.",
        _MODEL_SCHEMA,
        close_model,
    )
