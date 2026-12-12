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


def choose_document(docs, active, target):
    """Return the name of the document to save as `target`.

    The document already saved as `target` wins; otherwise the active document
    is used if it was never saved. Anything else raises ValueError.
    """
    match = document_for_file(docs, target)
    if match is not None:
        return match
    files = dict(docs)
    if active is None or active not in files:
        raise ValueError(f"No open document for {target}")
    if files[active] == "":
        return active
    raise ValueError(
        f"Active document is {files[active]}, not {target}. "
        "Open or create the model's document first.")
