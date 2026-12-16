import argparse
import json
import sys

from printbench import __version__
from printbench.catalog import CATALOG, add_own, load_own, lookup, remove_own
from printbench.config import FILAMENTS, Printer, load_config, save_config
from pathlib import Path

from printbench.errors import PrintbenchError
from printbench.freecad_find import find_freecad
from printbench.picker import PickerCancelled, PickerUnavailable, pick_folder
from printbench.install import setup, sync
from printbench.layout import source_dir
from printbench.history import list_projects, list_versions, open_in_slicer
from printbench.reset import describe, reset
from printbench.project import add_model, create_project, find_project
from printbench.terminal import TerminalUnavailable, manual_line, open_session, resolve
from printbench.versions import Version
from printbench.work import commit_turn, discard, restore, save_version, status


def _printer_add(args) -> int:
    cfg = load_config()
    if any(p.name == args.name for p in cfg.printers):
        raise PrintbenchError(f"Printer already exists: {args.name}")
    if args.preset and args.volume:
        raise PrintbenchError("Give --preset or --volume, not both")
    if args.preset:
        volume = lookup(args.preset)
        if volume is None:
            raise PrintbenchError(
                f"Unknown printer preset: {args.preset} (run: printbench printer catalog)")
    elif args.volume:
        volume = args.volume
    else:
        raise PrintbenchError("Give the build volume: --volume or --preset")
    filaments = [f.strip() for f in args.filaments.split(",") if f.strip()]
    printer = Printer(
        name=args.name,
        build_volume_mm=list(volume),
        nozzle_mm=args.nozzle,
        clearance_mm=args.clearance,
        multi_material=args.multi_material,
        filaments=filaments,
    )
    printer.validate()
    cfg.printers.append(printer)
    if args.default or cfg.default_printer is None:
        cfg.default_printer = printer.name
    save_config(cfg)
    print(f"Added printer {printer.name}")
    return 0


def _printer_list(args) -> int:
    cfg = load_config()
    if not cfg.printers:
        print("No printers configured")
        return 0
    for p in cfg.printers:
        x, y, z = p.build_volume_mm
        mark = " (default)" if p.name == cfg.default_printer else ""
        print(f"{p.name}{mark}: {x:g}x{y:g}x{z:g} mm, nozzle {p.nozzle_mm:g} mm, "
              f"clearance {p.clearance_mm:g} mm, filaments: {', '.join(p.filaments)}"
              f"{', multi-material' if p.multi_material else ''}")
    return 0


def _printer_catalog(args) -> int:
    for brand, models in load_own().items():
        for model in models:
            print(f"Your list: {brand} {model}")
    for brand, series in CATALOG.items():
        for title, models in series.items():
            print(f"{brand} / {title}: {', '.join(models)}")
    return 0


def _catalog_add(args) -> int:
    name, replaced = add_own(args.brand, args.model, args.volume)
    print(f"{'Updated' if replaced else 'Added'} {name} {'in' if replaced else 'to'} your printer list")
    return 0


def _catalog_remove(args) -> int:
    print(f"Removed {remove_own(args.brand, args.model)} from your printer list")
    return 0


def _printer_remove(args) -> int:
    cfg = load_config()
    cfg.printer(args.name)  # raises if unknown
    cfg.printers = [p for p in cfg.printers if p.name != args.name]
    was_default = cfg.default_printer == args.name
    if was_default:
        cfg.default_printer = cfg.printers[0].name if cfg.printers else None
    save_config(cfg)
    print(f"Removed printer {args.name}")
    if was_default and cfg.default_printer:
        print(f"The default printer is now {cfg.default_printer}")
    return 0


def add_printer_commands(subparsers) -> None:
    p = subparsers.add_parser("printer", help="manage printer profiles")
    sub = p.add_subparsers(dest="printer_command", required=True)

    add = sub.add_parser("add", help="add a printer profile")
    add.add_argument("name")
    add.add_argument("--volume", nargs=3, type=float, metavar=("X", "Y", "Z"))
    add.add_argument("--preset", metavar="BRAND_MODEL",
                     help="take the build volume from 'printbench printer catalog'")
    add.add_argument("--nozzle", type=float, default=0.4)
    add.add_argument("--clearance", type=float, default=0.2)
    add.add_argument("--filaments", default="PLA",
                     help="comma-separated, from: " + ", ".join(FILAMENTS))
    add.add_argument("--multi-material", action="store_true")
    add.add_argument("--default", action="store_true")
    add.set_defaults(func=_printer_add)

    ls = sub.add_parser("list", help="list printer profiles")
    ls.set_defaults(func=_printer_list)

    cat = sub.add_parser("catalog", help="list known printers, or change your own printer list")
    cat.set_defaults(func=_printer_catalog)
    cat_sub = cat.add_subparsers(dest="catalog_command")

    cat_add = cat_sub.add_parser("add", help="add a printer to your list, or update it")
    cat_add.add_argument("brand")
    cat_add.add_argument("model")
    cat_add.add_argument("--volume", nargs=3, type=float, metavar=("X", "Y", "Z"), required=True)
    cat_add.set_defaults(func=_catalog_add)

    cat_rm = cat_sub.add_parser("remove", help="remove a printer from your list")
    cat_rm.add_argument("brand")
    cat_rm.add_argument("model")
    cat_rm.set_defaults(func=_catalog_remove)

    rm = sub.add_parser("remove", help="remove a printer profile")
    rm.add_argument("name")
    rm.set_defaults(func=_printer_remove)


def _new(args) -> int:
    cfg = load_config()
    if not cfg.printers:
        raise PrintbenchError("No printers configured. Run: printbench printer add ...")
    project = create_project(cfg, args.name, args.printer)
    print(project.root)
    return 0


def _model_add(args) -> int:
    project = find_project(Path.cwd())
    if project is None:
        raise PrintbenchError("Not inside a print-bench project")
    model = add_model(project, args.name, args.filament)
    print(f"Added model {model.name} in {project.root / source_dir(project.meta.format, model.folder)}")
    return 0


def add_project_commands(subparsers) -> None:
    new = subparsers.add_parser("new", help="create a project")
    new.add_argument("name")
    new.add_argument("--printer")
    new.set_defaults(func=_new)

    model = subparsers.add_parser("model", help="manage models in a project")
    sub = model.add_subparsers(dest="model_command", required=True)
    add = sub.add_parser("add", help="add a model")
    add.add_argument("name")
    add.add_argument("--filament", default="PLA")
    add.set_defaults(func=_model_add)


def _commit_turn(args) -> int:
    project = find_project(Path.cwd())
    prompt = None
    if args.prompt_file:
        f = Path(args.prompt_file)
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        try:
            f.unlink()
        except OSError:
            pass
        prompt = next((l.strip() for l in text.splitlines() if l.strip()), None)
    if project is None:
        return 0
    commit_turn(project, prompt)
    return 0


def _status(args) -> int:
    project = find_project(Path.cwd())
    if project is None:
        raise PrintbenchError("Not inside a print-bench project")
    st = status(project)
    if st.latest is not None:
        print(f"Latest version: {st.latest}")
    if st.wip is not None:
        turns = f"{st.turns} turn{'' if st.turns == 1 else 's'}"
        changed = f", changed: {', '.join(st.changed_models)}" if st.changed_models else ""
        print(f"Work in progress: {turns}{changed}")
    elif not st.unsaved:
        print("No work in progress.")
    if st.unsaved:
        print(f"Unsaved changes not yet in a turn: {', '.join(st.unsaved)}")
    if st.suggested is not None:
        print(f"Suggested next version: {st.suggested}")
    if st.history_off:
        print(f"Warning: automatic history is off here: {st.history_off}.")
    return 0


def _require_project():
    project = find_project(Path.cwd())
    if project is None:
        raise PrintbenchError("Not inside a print-bench project")
    return project


def _save_version(args) -> int:
    project = _require_project()
    version = Version.parse(args.version) if args.version else None
    saved = save_version(project, version, args.note)
    print(f"Saved version {saved}")
    return 0


def _discard(args) -> int:
    discard(_require_project())
    print("Discarded work in progress.")
    return 0


def _restore(args) -> int:
    project = _require_project()
    version = Version.parse(args.version)
    restore(project, args.model, version)
    print(f"Restored {args.model} from {version} (work in progress).")
    return 0


def add_work_commands(subparsers) -> None:
    ct = subparsers.add_parser("commit-turn", help="commit the current turn's changes")
    ct.add_argument("--prompt-file")
    ct.set_defaults(func=_commit_turn)

    st = subparsers.add_parser("status", help="show version and work in progress")
    st.set_defaults(func=_status)

    sv = subparsers.add_parser("save-version", help="save the work in progress as a version")
    sv.add_argument("version", nargs="?", metavar="X.Y.Z")
    sv.add_argument("--note")
    sv.set_defaults(func=_save_version)

    dc = subparsers.add_parser("discard", help="throw away the work in progress")
    dc.set_defaults(func=_discard)

    rs = subparsers.add_parser("restore", help="bring back one model from a saved version")
    rs.add_argument("model")
    rs.add_argument("version", metavar="X.Y.Z")
    rs.set_defaults(func=_restore)


def _versions(args) -> int:
    infos = list_versions(_require_project())
    if not infos:
        print("No saved versions yet.")
    for i in infos:
        line = f"{i.version}  {i.date}"
        if i.added:
            line += f"  added {', '.join(i.added)}"
        if i.note:
            line += f"  \u2014 {i.note}"
        print(line)
    return 0


def _list(args) -> int:
    cfg = load_config()
    summaries = list_projects(cfg)
    if not summaries:
        print(f"No projects yet in {Path(cfg.projects_dir).expanduser()}.")
        return 0
    width = max(len(s.name) for s in summaries)
    for s in summaries:
        if s.error:
            print(f"{s.name}  (unreadable: {s.error})")
            continue
        flag = "  \u25cf work in progress" if s.wip else ""
        latest = str(s.latest) if s.latest else "\u2014"
        print(f"{s.name.ljust(width)}  {latest:<8}  {', '.join(s.models)}{flag}".rstrip())
    return 0


def _open_in_slicer(args) -> int:
    version = Version.parse(args.version) if args.version else None
    print(f"Opened {open_in_slicer(_require_project(), args.model, version)}")
    return 0


def add_history_commands(subparsers) -> None:
    vs = subparsers.add_parser("versions", help="list saved versions")
    vs.set_defaults(func=_versions)

    ls = subparsers.add_parser("list", help="list all projects")
    ls.set_defaults(func=_list)

    op = subparsers.add_parser("open-in-slicer", help="open a model's .3mf in the slicer")
    op.add_argument("model")
    op.add_argument("version", nargs="?", metavar="X.Y.Z")
    op.set_defaults(func=_open_in_slicer)


def _plugin_root() -> Path:
    import printbench
    return Path(printbench.__file__).resolve().parent.parent


def _setup(args) -> int:
    for line in setup(_plugin_root(), args.projects_dir, args.freecad_app, args.agent_command):
        print(line)
    return 0


def _reset(args) -> int:
    parts = dict(printers=args.printers, freecad=args.freecad, projects_dir=args.projects_dir)
    for line in reset(**parts) if any(parts.values()) else describe():
        print(line)
    return 0


def _find_freecad(args) -> int:
    found = find_freecad()
    if found is None:
        print("FreeCAD not found, please install it")
        return 1
    print(f"FreeCAD found in {found}")
    return 0


def _pick_folder(args) -> int:
    """Exit 0 with the path, 2 when no dialog can be shown, 3 when the user cancels."""
    try:
        print(pick_folder(args.prompt))
    except PickerUnavailable as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except PickerCancelled as e:
        print(f"error: {e}", file=sys.stderr)
        return 3
    return 0


def _open_session(args) -> int:
    """Exit 0 when a terminal opened; 2 when none can, after printing the line to run by hand."""
    folder, agent = resolve(args.folder, args.agent)
    try:
        where = open_session(folder, agent)
    except TerminalUnavailable as e:
        print(f"error: {e}", file=sys.stderr)
        print(manual_line(folder, agent))
        return 2
    print(f"Opened {where} in {folder} running {agent}")
    return 0


def _sync(args) -> int:
    for line in sync(_plugin_root()):
        print(line)
    return 0


def _hook_prompt(args) -> int:
    try:
        data = json.loads(sys.stdin.read())
    except ValueError:
        return 0
    prompt = data.get("prompt") if isinstance(data, dict) else None
    project = find_project(Path.cwd())
    if not isinstance(prompt, str) or project is None:
        return 0
    project.git.git_path("printbench-prompt").write_text(prompt, encoding="utf-8")
    return 0


def add_install_commands(subparsers) -> None:
    st = subparsers.add_parser("setup", help="install the FreeCAD bridge and the printbench command")
    st.add_argument("--projects-dir")
    st.add_argument("--freecad-app")
    st.add_argument("--agent-command", help="the coding agent printbench open-session starts, e.g. claude; an empty value clears it")
    st.set_defaults(func=_setup)

    rs = subparsers.add_parser(
        "reset", help="undo parts of the setup; without options, show the current setup")
    rs.add_argument("--printers", action="store_true", help="remove all printer profiles")
    rs.add_argument("--freecad", action="store_true", help="forget the FreeCAD location")
    rs.add_argument("--projects-dir", action="store_true",
                    help="use the default projects folder again; keeps all files")
    rs.set_defaults(func=_reset)

    ff = subparsers.add_parser("find-freecad", help="look for FreeCAD in the usual places")
    ff.set_defaults(func=_find_freecad)

    pf = subparsers.add_parser("pick-folder", help="choose a folder in the system dialog")
    pf.add_argument("--prompt", default="Choose the folder for your print-bench projects")
    pf.set_defaults(func=_pick_folder)

    os_ = subparsers.add_parser("open-session",
                                help="open a terminal in a project folder running your coding agent")
    os_.add_argument("folder")
    os_.add_argument("--agent", help="the command to run (default: the agent set in setup)")
    os_.set_defaults(func=_open_session)

    sy = subparsers.add_parser("sync", help="refresh the installed bridge and command")
    sy.set_defaults(func=_sync)

    hp = subparsers.add_parser("hook-prompt", help="(hook) remember the user's prompt")
    hp.set_defaults(func=_hook_prompt)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="printbench")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_printer_commands(subparsers)
    add_project_commands(subparsers)
    add_work_commands(subparsers)
    add_history_commands(subparsers)
    add_install_commands(subparsers)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except PrintbenchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
