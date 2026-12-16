import re
from dataclasses import dataclass

from printbench.errors import PrintbenchError

_VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")


@dataclass(frozen=True, order=True)
class Version:
    major: int
    minor: int
    patch: int

    @classmethod
    def parse(cls, s: str) -> "Version":
        if not isinstance(s, str) or not _VERSION_RE.fullmatch(s):
            raise PrintbenchError("Version must look like 1.2.0")
        return cls(*(int(p) for p in s.split(".")))

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


def suggest(latest, model_added: bool) -> Version:
    if latest is None:
        return Version(1, 0, 0)
    if model_added:
        return Version(latest.major + 1, 0, 0)
    return Version(latest.major, latest.minor + 1, 0)


def latest_version(project):
    found = []
    for tag in project.git.tags():
        try:
            found.append(Version.parse(tag))
        except PrintbenchError:
            pass
    return max(found) if found else None
