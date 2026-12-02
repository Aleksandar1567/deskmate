import pytest

from deskmate import powershell, tools


class FakePowerShell:
    """Stands in for powershell.run: records calls and returns canned results."""

    def __init__(self):
        self.calls = []
        self.results = {}

    def __call__(self, function, args=None, timeout=30):
        self.calls.append((function, args))
        result = self.results.get(function, {"ok": True})
        return result() if callable(result) else result

    @property
    def last(self):
        return self.calls[-1]


@pytest.fixture
def ps(monkeypatch):
    fake = FakePowerShell()
    monkeypatch.setattr(powershell, "run", fake)
    monkeypatch.setattr(tools, "_app_cache", None)
    return fake
