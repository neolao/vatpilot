"""External programs and bundled profiles: vatpilot-slicer, UVtools, Blender."""

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

PROFILES = Path(__file__).resolve().parents[2] / "profiles"
DEFAULT_UVTOOLS = Path.home() / ".local/opt/uvtools/UVtoolsCmd"


class ToolError(Exception):
    """An external program is missing or failed."""


@dataclass(frozen=True)
class Profiles:
    """Profiles: the name of a bundled one (a file of profiles/<kind>/) or the path of a .ini file."""

    printer: str = "elegoo-mars-4-ultra"
    supports: str = "light"
    resin: str = "elegoo-water-washable-2-yellow"

    def paths(self) -> list[Path]:
        paths = [_profile("printer", self.printer), _profile("supports", self.supports), _profile("resin", self.resin)]
        for path in paths:
            if not path.is_file():
                raise ToolError(f"no such profile: {path}")
        return paths

    def arguments(self) -> list[str]:
        arguments = []
        for path in self.paths():
            arguments += ["--profile", str(path)]
        return arguments


def _profile(kind: str, name: str) -> Path:
    if name.endswith(".ini"):
        return Path(name)
    return PROFILES / kind / f"{name}.ini"


def find(name: str, environment: str, fallback: Path | None = None) -> str:
    """A program from its environment variable, the PATH, then its usual place."""
    explicit = os.environ.get(environment)
    if explicit:
        return explicit
    found = shutil.which(name)
    if found:
        return found
    if fallback is not None and fallback.exists():
        return str(fallback)
    raise ToolError(f"{name} not found: install it or set {environment}")


def run(command: list[str], quiet: bool = False) -> str:
    """Runs a program and returns its output; raises ToolError with its error output on failure."""
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise ToolError(f"{Path(command[0]).name} failed ({result.returncode}):\n{result.stderr or result.stdout}")
    if not quiet and result.stderr:
        print(result.stderr, end="")
    return result.stdout


def slicer() -> str:
    return find("vatpilot-slicer", "VATPILOT_SLICER")


def uvtools() -> str:
    return find("UVtoolsCmd", "VATPILOT_UVTOOLS", DEFAULT_UVTOOLS)


def blender() -> str:
    return find("blender", "VATPILOT_BLENDER")
