import json
import re
from pathlib import Path

import pytest

from deskmate import powershell
from deskmate.powershell import MARKER, DeskmateError, build_script, parse_output


def payload_of(script: str) -> dict:
    """Pull the JSON arguments back out of a built script."""
    match = re.search(r"^\$A = ConvertFrom-Json @'\n(.*)\n'@$", script, re.MULTILINE)
    assert match, "arguments here-string not found"
    return json.loads(match.group(1))


def test_arguments_survive_the_trip_unchanged():
    args = {"query": "it's \"quoted\"\n'@\nWrite-Host pwned", "name": "Đorđe Balašević"}
    script = build_script("Open-Url", args)
    assert payload_of(script) == args


def test_script_is_ascii_and_the_here_string_closes_once():
    script = build_script("Open-Url", {"query": "x\n'@\n", "name": "ćevapi"})
    script.encode("ascii")  # raises if not
    # The only line that ends the arguments here-string is the real one.
    closing = [line for line in script.splitlines() if line == "'@"]
    library_closings = powershell._library().splitlines().count("'@")
    assert len(closing) == library_closings + 1


def test_function_name_is_checked():
    with pytest.raises(ValueError):
        build_script("Get-Status; Remove-Item C:\\", None)


def test_every_function_python_calls_exists_in_the_scripts():
    source = (Path(powershell.__file__).parent / "tools.py").read_text(encoding="utf-8")
    called = set(re.findall(r'powershell\.run\(\s*"([A-Za-z-]+)"', source))
    called.add("Get-Status")
    library = powershell._library()
    missing = [name for name in called if f"function {name}" not in library]
    assert called and not missing


def test_powershell_scripts_are_ascii():
    # Scripts are piped to powershell.exe, which reads stdin in the OEM code page.
    powershell._library().encode("ascii")


def test_parse_output_returns_the_result_and_skips_noise():
    out = "WARNING: something\n" + MARKER + json.dumps({"ok": True, "result": {"volume": 40}}) + "\n"
    assert parse_output(out) == {"volume": 40}


def test_parse_output_raises_the_windows_error_message():
    out = MARKER + json.dumps({"ok": False, "error": "No external monitor answered"})
    with pytest.raises(DeskmateError, match="No external monitor"):
        parse_output(out)


def test_parse_output_without_result_reports_stderr():
    with pytest.raises(DeskmateError, match="syntax error"):
        parse_output("", "At line:3 char:1 syntax error")


def test_wsl_calls_start_in_the_windows_drive():
    assert powershell._working_dir(powershell.WSL_POWERSHELL) == "/mnt/c"
    assert powershell._working_dir(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe") is None


def test_powershell_path_can_be_overridden(monkeypatch):
    monkeypatch.setenv("DESKMATE_POWERSHELL", "/mnt/d/Windows/powershell.exe")
    assert powershell.find_powershell() == "/mnt/d/Windows/powershell.exe"
