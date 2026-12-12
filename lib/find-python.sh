# Sourced by bin/printbench. Defines find_python, which echoes a usable interpreter.

find_python() {
    if [ -n "${PRINTBENCH_PYTHON:-}" ]; then
        echo "$PRINTBENCH_PYTHON"
        return 0
    fi

    _cfg="${PRINTBENCH_CONFIG_DIR:-$HOME/.config/printbench}/config.json"
    _app=""
    if [ -f "$_cfg" ]; then
        _app=$(sed -n 's/.*"freecad_app"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$_cfg" | head -n 1)
    fi
    for _a in "$_app" /Applications/FreeCAD.app; do
        [ -n "$_a" ] || continue
        _cand="$_a/Contents/Resources/bin/python"
        if [ -x "$_cand" ]; then
            echo "$_cand"
            return 0
        fi
    done

    _cand=$(command -v python3 2>/dev/null || true)
    if [ -n "$_cand" ] && "$_cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' 2>/dev/null; then
        echo "$_cand"
        return 0
    fi

    echo "print-bench needs FreeCAD (or Python 3.11+). Install FreeCAD from https://www.freecad.org/downloads.php" >&2
    return 1
}
