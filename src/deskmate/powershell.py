"""Run deskmate's PowerShell functions on the Windows host.

Everything that touches Windows (brightness, volume, keyboard layouts, ...) lives
in the .ps1 files next to this module. Python only builds one script, pipes it
into powershell.exe and reads back a single JSON line. That works the same from
native Windows Python and from WSL, where powershell.exe runs through interop.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from functools import lru_cache
from importlib import resources
from pathlib import PurePosixPath
from typing import Any

MARKER = "@@DESKMATE@@"

# Load order matters only for the prelude; the modules just define functions.
MODULES = ("prelude", "display", "screens", "audio", "keyboard", "system")

# Where powershell.exe lives when C: is mounted the default way in WSL.
WSL_POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"

# powershell.exe reads the whole script from stdin and runs it as one block.
# (Plain "-Command -" runs stdin line by line, which breaks here-strings.)
BOOTSTRAP = "& ([scriptblock]::Create([Console]::In.ReadToEnd()))"


class DeskmateError(RuntimeError):
    """An action failed on the Windows side, or Windows could not be reached."""


def find_powershell() -> str:
    """Return the path of Windows PowerShell.

    DESKMATE_POWERSHELL overrides the search, for unusual WSL mount points.
    """
    override = os.environ.get("DESKMATE_POWERSHELL")
    if override:
        return override
    found = shutil.which("powershell.exe")
    if found:
        return found
    if os.path.exists(WSL_POWERSHELL):
        return WSL_POWERSHELL
    raise DeskmateError(
        "Windows PowerShell was not found. deskmate runs on Windows, "
        "or in WSL with Windows interop enabled."
    )


def _working_dir(powershell: str) -> str | None:
    """Pick a Windows folder to start in when running from WSL.

    Started from a Linux folder, Windows programs see a \\\\wsl$ path, which
    some of them reject. Starting in the drive root (/mnt/c) avoids that.
    """
    parts = PurePosixPath(powershell).parts
    if len(parts) > 3 and parts[1] == "mnt":
        return str(PurePosixPath(*parts[:3]))
    return None


@lru_cache(maxsize=1)
def _library() -> str:
    folder = resources.files("deskmate") / "ps"
    return "\n".join((folder / f"{name}.ps1").read_text(encoding="utf-8") for name in MODULES)


def build_script(function: str, args: dict[str, Any] | None = None) -> str:
    """Build the full script for one call of a PowerShell function.

    The arguments travel as JSON in a single-quoted here-string, so PowerShell
    never interprets them. json.dumps escapes every non-ASCII character and
    newline, so the payload is one ASCII line and cannot end the here-string.
    """
    if not function.replace("-", "").isalnum():
        raise ValueError(f"not a PowerShell function name: {function!r}")
    payload = json.dumps(args or {}, ensure_ascii=True)
    return (
        f"{_library()}\n"
        f"$A = ConvertFrom-Json @'\n{payload}\n'@\n"
        f"Invoke-Deskmate {{ {function} $A }}\n"
    )


def parse_output(stdout: str, stderr: str = "") -> Any:
    """Return the result from powershell.exe output, or raise DeskmateError."""
    lines = [line for line in stdout.splitlines() if line.startswith(MARKER)]
    if not lines:
        detail = (stderr or stdout).strip() or "no output"
        raise DeskmateError(f"PowerShell did not return a result: {detail[-800:]}")
    envelope = json.loads(lines[-1][len(MARKER):])
    if not envelope.get("ok"):
        raise DeskmateError(envelope.get("error") or "unknown PowerShell error")
    return envelope.get("result")


def run(function: str, args: dict[str, Any] | None = None, timeout: float = 30) -> Any:
    """Call one function from the .ps1 modules and return its result."""
    powershell = find_powershell()
    script = build_script(function, args)
    try:
        proc = subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", BOOTSTRAP],
            input=script.encode("ascii"),
            capture_output=True,
            timeout=timeout,
            cwd=_working_dir(powershell),
        )
    except subprocess.TimeoutExpired as exc:
        raise DeskmateError(f"{function} took longer than {timeout:.0f} s") from exc
    except OSError as exc:
        raise DeskmateError(f"could not start PowerShell: {exc}") from exc
    return parse_output(
        proc.stdout.decode("utf-8", errors="replace"),
        proc.stderr.decode("utf-8", errors="replace"),
    )
