"""FreeCAD-independent decisions for the export_model / close_document RPCs.

Imports no FreeCAD modules so it is unit-testable off-GUI. `docs` is a list of
(document name, file name) pairs; an unsaved document has file name "".
"""

import os


def _norm(path):
    return os.path.realpath(os.path.abspath(path))


def document_for_file(docs, target):
    """Return the name of the open document saved as `target`, or None."""
    wanted = _norm(target)
    for name, file_name in docs:
        if file_name and _norm(file_name) == wanted:
            return name
    return None


def choose_document(docs, active, target, target_exists=False):
    """Return the name of the document to save as `target`.

    The document already saved as `target` wins. Otherwise, if `target` does
    not exist on disk yet, the active document is used if it was never saved.
    Anything else raises ValueError, so an existing file is never overwritten
    by another document.
    """
    match = document_for_file(docs, target)
    if match is not None:
        return match
    if target_exists:
        raise ValueError(f"{target} exists but is not open. Open it in FreeCAD first.")
    files = dict(docs)
    if active is None or active not in files:
        raise ValueError(f"No open document for {target}")
    if files[active] == "":
        return active
    raise ValueError(
        f"Active document is {files[active]}, not {target}. "
        "Open or create the model's document first.")


# Objects that only reference or copy another shape; using one does not consume
# it, so a visible original stays exported next to its binder, mirror or clone.
_REFERENCE_TYPES = ("PartDesign::ShapeBinder", "PartDesign::SubShapeBinder", "Part::Mirroring")


def is_reference(type_id, proxy_type):
    """Whether an object with this TypeId and Proxy.Type only references its input."""
    return type_id in _REFERENCE_TYPES or proxy_type == "Clone"


def select_export_objects(objs):
    """Return the names of the objects to write to STL/3MF, in input order.

    `objs` describes every object in the document as a dict:
      "name":         the object's Name
      "visible":      its Visibility
      "has_solids":   it has a Shape with at least one solid
      "users":        names of the objects that use it directly (InList)
      "is_reference": it only references or copies another shape (see
                      is_reference: binders, Part Mirroring, Draft Clone) and
                      does not consume it
      "containers":   names of the groups that hold it, innermost first
                      (the getParentGeoFeatureGroup chain: Body, App::Part)

    An object is a candidate if it is visible, has solids and no container is
    hidden (a hidden Body hides its features). A candidate is dropped if another
    candidate uses it, directly or through other users, so only the outermost
    result is exported: the Body and not its Pad, the Cut and not its inputs.
    The walk never goes through a reference object, so a body that is only
    referenced (by a binder in another body, a mirror or a clone) is still exported.
    """
    by_name = {o["name"]: o for o in objs}
    hidden = {o["name"] for o in objs if not o["visible"]}
    candidates = [o for o in objs
                  if o["visible"] and o["has_solids"]
                  and not hidden.intersection(o["containers"])]
    names = {o["name"] for o in candidates}

    def consumed(start):
        seen = {start["name"]}
        todo = list(start["users"])
        while todo:
            name = todo.pop()
            user = by_name.get(name)
            if name in seen or user is None or user["is_reference"]:
                continue
            seen.add(name)
            if name in names:
                return True
            todo.extend(user["users"])
        return False

    return [o["name"] for o in candidates if not consumed(o)]
