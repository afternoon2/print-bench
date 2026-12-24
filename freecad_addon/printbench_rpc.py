"""XML-RPC server running inside FreeCAD; marshals calls onto the GUI thread."""

import base64
import os
import queue
import tempfile
import threading
import time
import traceback

import FreeCAD
import FreeCADGui
try:
    from PySide6 import QtCore  # FreeCAD 1.x
except ImportError:
    from PySide2 import QtCore  # FreeCAD 0.x

from printbench_auth import load_or_create_token, make_server
from printbench_core import PythonRunner, capture, result_timeout, wait_for
from printbench_export_logic import (
    choose_document, document_for_file, is_reference, select_export_objects)
from printbench_printability_logic import (
    build_report, overhang_regions, pick_samples, point_in_facet, sample_budget,
    samples_per_part, thin_wall)

_VIEW_METHODS = {
    "iso": "viewIsometric", "front": "viewFront", "rear": "viewRear",
    "top": "viewTop", "bottom": "viewBottom", "left": "viewLeft",
    "right": "viewRight",
}


class _MainThreadInvoker(QtCore.QObject):
    """Runs callables on the Qt main thread and waits (bounded) for the result."""

    def __init__(self):
        super().__init__()
        self.moveToThread(QtCore.QCoreApplication.instance().thread())
        self._timeout = result_timeout()

    def invoke(self, func):
        result_box = queue.Queue(maxsize=1)

        def wrapper():
            capture(func, result_box)

        QtCore.QTimer.singleShot(0, self, wrapper)
        return wait_for(result_box, self._timeout)


def _describe(obj):
    """Describe a document object for select_export_objects.

    Needs a real FreeCAD, so unit tests do not cover it; the selection rules
    live in printbench_export_logic.py, which they do.
    """
    containers = []
    parent = obj.getParentGeoFeatureGroup()
    while parent is not None:
        containers.append(parent.Name)
        parent = parent.getParentGeoFeatureGroup()
    shape = getattr(obj, "Shape", None)
    return {
        "name": obj.Name,
        "visible": bool(getattr(obj, "Visibility", False)),
        "has_solids": bool(shape is not None and shape.Solids),
        "users": [u.Name for u in obj.InList],
        "is_reference": is_reference(
            obj.TypeId, getattr(getattr(obj, "Proxy", None), "Type", None)),
        "containers": containers,
    }


def _exported_mesh(obj):
    """Return the mesh that export_model writes for obj."""
    import Mesh
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "part.stl")
        Mesh.export([obj], path)
        return Mesh.Mesh(path)


def _measure(obj):
    """Measure one part for build_report, without the samples. Returns (part, mesh, facets)."""
    mesh = _exported_mesh(obj)
    box = mesh.BoundBox
    facets = [(f.Points, tuple(f.Normal), f.Area) for f in mesh.Facets]
    part = {"name": obj.Name, "label": obj.Label,
            "size_mm": [box.XLength, box.YLength, box.ZLength],
            "watertight": bool(mesh.isSolid() and not mesh.hasNonManifolds()),
            "samples": 0, "thin": [],
            "overhangs": overhang_regions(facets, box.ZMin)}
    return part, mesh, facets


def _sample(part, mesh, facets, count, min_wall, deadline):
    """Add the thickness samples to a part. Stops at `deadline` (time.monotonic)."""
    if not part["watertight"]:
        return  # Without a closed surface there is no inside to measure.

    def cast(point, direction):
        # Not nearestFacetOnRay: it also looks backwards and finds the start facet.
        hits = mesh.foraminate(tuple(point), tuple(direction))
        return [(hit, facets[i][1]) for i, hit in hits.items()]

    for index, u, v in pick_samples([f[2] for f in facets], count):
        if time.monotonic() > deadline:
            break
        points, normal, _ = facets[index]
        point = point_in_facet(points, u, v)
        wall = thin_wall(point, normal, min_wall, cast)
        part["samples"] += 1
        if wall is not None:
            part["thin"].append((wall, point))


class _Handlers:
    def __init__(self, invoker):
        self._invoker = invoker
        self._runner = None

    def _get_runner(self):
        if self._runner is None:
            self._runner = PythonRunner(namespace={
                "FreeCAD": FreeCAD, "App": FreeCAD,
                "FreeCADGui": FreeCADGui, "Gui": FreeCADGui,
                "Doc": FreeCAD.ActiveDocument,
            })
        # Keep Doc fresh each call.
        self._runner.namespace["Doc"] = FreeCAD.ActiveDocument
        return self._runner

    def ping(self):
        return self._invoker.invoke(lambda: {
            "version": ".".join(FreeCAD.Version()[:3]), "gui": True})

    def run_python(self, code):
        def _do():
            result = self._get_runner().run(code)
            try:
                doc = FreeCAD.ActiveDocument
                if doc is not None:
                    doc.recompute()
                FreeCADGui.updateGui()
            except Exception:
                note = "post-processing (recompute/updateGui) failed:\n" + traceback.format_exc()
                result["error"] = (result.get("error") + "\n" + note) if result.get("error") else note
                result["traceback"] = (
                    (result.get("traceback") + "\n" + note) if result.get("traceback") else note
                )
            return result
        try:
            return self._invoker.invoke(_do)
        except Exception as exc:  # e.g. the GUI thread did not answer in time
            return {"ok": False, "stdout": "", "result_repr": "",
                    "error": f"{type(exc).__name__}: {exc}", "traceback": None}

    def get_screenshot(self, view, width, height):
        def _do():
            v = FreeCADGui.ActiveDocument.ActiveView
            method = _VIEW_METHODS.get(view)
            if method:
                getattr(v, method)()
            v.fitAll()
            tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
            path = tmp.name
            tmp.close()
            try:
                v.saveImage(path, int(width), int(height), "Current")
                with open(path, "rb") as fh:
                    data = base64.b64encode(fh.read()).decode("ascii")
                return {"ok": True, "image_b64": data, "error": None}
            finally:
                os.unlink(path)
        try:
            return self._invoker.invoke(_do)
        except Exception as exc:
            return {"ok": False, "image_b64": "", "error": str(exc)}

    def get_objects(self, doc=None):
        def _do():
            document = FreeCAD.getDocument(doc) if doc else FreeCAD.ActiveDocument
            if document is None:
                return []
            return [{"name": o.Name, "label": o.Label,
                     "type": o.TypeId, "visible": getattr(o, "Visibility", True)}
                    for o in document.Objects]
        return self._invoker.invoke(_do)

    def get_document_info(self):
        def _do():
            active = FreeCAD.ActiveDocument
            return {
                "active_doc": active.Name if active else None,
                "docs": list(FreeCAD.listDocuments().keys()),
                "objects_count": len(active.Objects) if active else 0,
                "errors": [],
            }
        return self._invoker.invoke(_do)

    # The three RPCs below need a real FreeCAD and are not covered by unit tests;
    # every decision lives in printbench_export_logic.py and
    # printbench_printability_logic.py, which are.
    def export_model(self, fcstd, stl, threemf):
        def _do():
            import Mesh
            docs = [(name, d.FileName or "")
                    for name, d in FreeCAD.listDocuments().items()]
            active = FreeCAD.ActiveDocument
            name = choose_document(docs, active.Name if active else None, fcstd,
                                   target_exists=os.path.exists(fcstd))
            doc = FreeCAD.getDocument(name)
            doc.recompute()
            os.makedirs(os.path.dirname(fcstd), exist_ok=True)
            if doc.FileName:
                doc.save()  # choose_document matched it to fcstd
            else:
                doc.saveAs(fcstd)
            by_name = {o.Name: o for o in doc.Objects}
            chosen = select_export_objects([_describe(o) for o in doc.Objects])
            objs = [by_name[n] for n in chosen]
            if not objs:
                return {"ok": False,
                        "error": f"Saved {fcstd}, but there are no visible solids "
                                 "to write to STL/3MF."}
            Mesh.export(objs, stl)
            Mesh.export(objs, threemf)
            return {"ok": True, "files": [fcstd, stl, threemf]}
        try:
            return self._invoker.invoke(_do)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def check_printability(self, fcstd, limits, timeout):
        """`timeout` is how long the client waits, in seconds."""
        started = time.monotonic()

        def _do():
            docs = [(name, d.FileName or "")
                    for name, d in FreeCAD.listDocuments().items()]
            active = FreeCAD.ActiveDocument
            doc = FreeCAD.getDocument(choose_document(
                docs, active.Name if active else None, fcstd,
                target_exists=os.path.exists(fcstd)))
            doc.recompute()
            chosen = select_export_objects([_describe(o) for o in doc.Objects])
            if not chosen:
                return {"ok": False, "error": "There are no visible solids to check."}
            measured = [_measure(doc.getObject(name)) for name in chosen]
            # The time for samples starts here: a slow recompute or export must not use it up.
            now = time.monotonic()
            deadline = now + sample_budget(min(timeout, result_timeout()), now - started)
            for i, (part, mesh, facets) in enumerate(measured):
                now = time.monotonic()
                share = max(deadline - now, 0) / (len(measured) - i)
                _sample(part, mesh, facets, samples_per_part(len(measured)),
                        limits["min_wall_mm"], now + share)
            return {"ok": True, "report": build_report(limits, [m[0] for m in measured])}
        try:
            return self._invoker.invoke(_do)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def close_document(self, fcstd):
        def _do():
            docs = [(name, d.FileName or "")
                    for name, d in FreeCAD.listDocuments().items()]
            name = document_for_file(docs, fcstd)
            if name is None:
                return {"ok": True, "closed": False}
            FreeCAD.closeDocument(name)
            return {"ok": True, "closed": True}
        try:
            return self._invoker.invoke(_do)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}


def start_server(host="127.0.0.1", port=9876):
    # Every request must carry the shared token (see printbench_auth.py).
    token = load_or_create_token()
    invoker = _MainThreadInvoker()
    server = make_server(host, port, token, _Handlers(invoker))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    FreeCAD.Console.PrintMessage(
        f"[print-bench] RPC server listening on {host}:{port}\n")
    return server
