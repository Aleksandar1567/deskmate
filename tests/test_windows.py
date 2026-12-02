"""Read-only checks against the real Windows host. Skipped where there is none (CI)."""

import pytest

from deskmate import powershell, tools

try:
    powershell.find_powershell()
    HAVE_WINDOWS = True
except powershell.DeskmateError:
    HAVE_WINDOWS = False

pytestmark = [
    pytest.mark.windows,
    pytest.mark.skipif(not HAVE_WINDOWS, reason="needs Windows or WSL with interop"),
]


def test_native_helpers_compile():
    assert tools.check()["ok"] is True


def test_status_reads_every_part():
    status = tools.get_status()
    assert set(status) == {"screens", "displays", "audio", "battery", "theme", "keyboard"}
    # A CI machine has no sound card or monitor, so a part may report an error
    # instead of a value; it must not break the rest of the status.
    for part in status.values():
        assert isinstance(part, list) or isinstance(part, dict)
    assert isinstance(status["keyboard"], list) and status["keyboard"]
    if "error" not in status["audio"]:
        assert 0 <= status["audio"]["volume"] <= 100


def test_app_list_is_not_empty():
    assert tools.list_apps()["total"] > 0
