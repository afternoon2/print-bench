# Sourced by bin/printbench and mcp/run. Defines find_python, which echoes a usable interpreter.
# The launchers run Python with -P, so every candidate must be Python 3.11 or newer
# (FreeCAD 0.21, for example, bundles 3.10). Older candidates are skipped.

_pb_new_enough() {
    "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' >/dev/null 2>&1
}

find_python() {
    _dir="${PRINTBENCH_CONFIG_DIR:-$HOME/.config/printbench}"
    _cfg="$_dir/config.json"
    _app=""
    if [ -f "$_cfg" ]; then
        _app=$(sed -n 's/.*"freecad_app"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$_cfg" | head -n 1)
    fi
    # 'printbench reset --freecad' keeps the old location here. It can have the only good Python.
    _prev=""
    if [ -f "$_dir/install.json" ]; then
        _prev=$(sed -n 's/.*"previous_freecad_app"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$_dir/install.json" | head -n 1)
    fi
    _py3=$(command -v python3 2>/dev/null || true)
    for _cand in "${PRINTBENCH_PYTHON:-}" \
                 "${_app:+$_app/Contents/Resources/bin/python}" \
                 /Applications/FreeCAD.app/Contents/Resources/bin/python \
                 "$_py3" \
                 "${_prev:+$_prev/Contents/Resources/bin/python}"; do
        [ -n "$_cand" ] || continue
        if _pb_new_enough "$_cand"; then
            echo "$_cand"
            return 0
        fi
    done

    echo "print-bench needs Python 3.11 or newer (FreeCAD's bundled Python or python3). Install a current FreeCAD from https://www.freecad.org/downloads.php" >&2
    return 1
}
