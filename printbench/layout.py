"""Where a project keeps its files, by the "format" in its project.json.

Format 1: each model's files are together in <model>/.
Format 2: the user's input is in in/, each model's working files are in src/<model>/ and
its exports in out/<model>/. mcp/freecad_mcp/tools.py has the same rule for the MCP server.
"""

FORMAT = 2
INPUT, SOURCE, OUTPUT = "in", "src", "out"


def source_dir(fmt: int, folder: str) -> str:
    return folder if fmt < 2 else f"{SOURCE}/{folder}"


def output_dir(fmt: int, folder: str) -> str:
    return folder if fmt < 2 else f"{OUTPUT}/{folder}"


def model_dirs(fmt: int, folder: str) -> list:
    """Every folder that holds files of this model."""
    return list(dict.fromkeys([source_dir(fmt, folder), output_dir(fmt, folder)]))
