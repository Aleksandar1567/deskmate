"""Everything deskmate can do, as plain Python functions.

The MCP server and the CLI are thin wrappers around TOOLS. Each function checks
its arguments, then calls one PowerShell function on the Windows host. The
docstrings double as the tool descriptions an AI model reads, so they say when
to use each tool, not how it works.

(No `from __future__ import annotations` here: the MCP SDK reads these type
hints at runtime to build each tool's input schema.)
"""

import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Literal
from urllib.parse import urlencode, urlparse

from . import powershell, youtube
from .powershell import DeskmateError

Display = Literal["all", "laptop", "external"]
Screen = Literal["current", "laptop", "external"]
MediaAction = Literal["play_pause", "next", "previous", "stop"]


@dataclass(frozen=True)
class ToolSpec:
    function: Callable[..., Any]
    read_only: bool = False
    destructive: bool = False
    idempotent: bool = False
    open_world: bool = False

    @property
    def name(self) -> str:
        return self.function.__name__


TOOLS: list[ToolSpec] = []


def tool(**hints: bool) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register a function as a deskmate tool. hints: read_only, destructive, ..."""

    def register(function: Callable[..., Any]) -> Callable[..., Any]:
        TOOLS.append(ToolSpec(function, **hints))
        return function

    return register


# --- argument checks --------------------------------------------------------


def _int(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DeskmateError(f"{name} must be a number, got {value!r}")
    return max(low, min(high, round(value)))


def _choice(value: Any, name: str, options: tuple[str, ...]) -> str:
    if value not in options:
        raise DeskmateError(f"{name} must be one of {', '.join(options)}; got {value!r}")
    return value


def _text(value: Any, name: str, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DeskmateError(f"{name} must be a non-empty string")
    value = value.strip()
    if len(value) > max_length:
        raise DeskmateError(f"{name} is longer than {max_length} characters")
    if any(ord(c) < 32 for c in value):
        raise DeskmateError(f"{name} must not contain control characters")
    return value


_LANGUAGE_TAG = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}$")
_SCREENS = ("current", "laptop", "external")


def normalize_url(url: Any) -> str:
    """Return url as an http(s) address; "example.com" becomes "https://example.com"."""
    url = _text(url, "url", 2000)
    if any(c.isspace() for c in url):
        raise DeskmateError("url must not contain spaces")
    if not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", url):
        url = "https://" + url
    parsed = urlparse(url)
    try:
        parsed.port  # raises for "javascript:alert(1)" read as host:port
    except ValueError:
        parsed = None
    if parsed is None or parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise DeskmateError(f"only http and https links can be opened, got {url!r}")
    return url


def _open(url: str, screen: str) -> dict[str, Any]:
    return powershell.run("Open-Url", {"url": url, "screen": _choice(screen, "screen", _SCREENS)})


# --- status -----------------------------------------------------------------


@tool(read_only=True, idempotent=True)
def get_status() -> dict[str, Any]:
    """Read the current state of the PC: connected screens, brightness of each
    display, volume and mute, battery, dark mode, and the installed keyboard
    languages (with the active one marked). Call this when you need a current
    value, for example "how bright is the screen" or "which keyboard is on"."""
    return powershell.run("Get-Status")


# --- brightness -------------------------------------------------------------


@tool(idempotent=True)
def set_brightness(level: int, display: Display = "all") -> dict[str, Any]:
    """Set screen brightness to an exact percentage (0-100).
    display: "laptop" (built-in panel), "external" (monitors), or "all".
    For "brighter"/"darker" without a number, use change_brightness instead."""
    return powershell.run("Set-Brightness", {
        "level": _int(level, "level", 0, 100),
        "change": None,
        "display": _choice(display, "display", ("all", "laptop", "external")),
    })


@tool()
def change_brightness(by: int, display: Display = "all") -> dict[str, Any]:
    """Make the screen brighter (positive `by`) or darker (negative `by`), in
    percentage points. A normal step is 10-20; "a lot" is about 30-40.
    display: "laptop", "external", or "all"."""
    return powershell.run("Set-Brightness", {
        "level": None,
        "change": _int(by, "by", -100, 100),
        "display": _choice(display, "display", ("all", "laptop", "external")),
    })


# --- sound and media --------------------------------------------------------


@tool(idempotent=True)
def set_volume(level: int) -> dict[str, Any]:
    """Set the master volume to an exact percentage (0-100). Setting it above 0
    also unmutes. For "louder"/"quieter" without a number, use change_volume."""
    return powershell.run("Set-Volume", {"level": _int(level, "level", 0, 100), "change": None})


@tool()
def change_volume(by: int) -> dict[str, Any]:
    """Turn the master volume up (positive `by`) or down (negative `by`), in
    percentage points. A normal step is 10; "a lot" is about 25. Turning it up
    also unmutes."""
    return powershell.run("Set-Volume", {"level": None, "change": _int(by, "by", -100, 100)})


@tool(idempotent=True)
def set_mute(muted: bool) -> dict[str, Any]:
    """Mute (muted=true) or unmute (muted=false) all sound."""
    if not isinstance(muted, bool):
        raise DeskmateError("muted must be true or false")
    return powershell.run("Set-Mute", {"muted": muted})


@tool()
def media_control(action: MediaAction) -> dict[str, Any]:
    """Press a media key, which controls whatever is playing (Spotify, YouTube
    in the browser, VLC, ...). action: "play_pause" (also for pause/resume),
    "next", "previous", or "stop"."""
    return powershell.run("Send-MediaKey", {
        "action": _choice(action, "action", ("play_pause", "next", "previous", "stop")),
    })


# --- web --------------------------------------------------------------------


@tool(open_world=True)
def play_youtube(query: str, screen: Screen = "current") -> dict[str, Any]:
    """Search YouTube and play the top result in the browser, e.g. a song,
    an artist, or a video topic. screen: "current" (wherever the browser is),
    "laptop", or "external" to show it full-size on that screen."""
    query = _text(query, "query", 200)
    found = youtube.first_video(query)
    if found:
        video_id, title = found
        result = _open(youtube.watch_url(video_id), screen)
        result["title"] = title
    else:
        result = _open(youtube.search_url(query), screen)
        result["note"] = "No video found directly, so the YouTube search page was opened."
    return result


@tool(open_world=True)
def search_google(query: str, screen: Screen = "current") -> dict[str, Any]:
    """Open a Google search for `query` in the browser. screen: "current",
    "laptop", or "external" to show the results full-size on that screen."""
    query = _text(query, "query", 500)
    return _open("https://www.google.com/search?" + urlencode({"q": query}), screen)


@tool(open_world=True)
def open_website(url: str, screen: Screen = "current") -> dict[str, Any]:
    """Open a website in the default browser, e.g. "github.com". screen:
    "current", "laptop", or "external" to show it full-size on that screen."""
    return _open(normalize_url(url), screen)


# --- apps -------------------------------------------------------------------


@dataclass(frozen=True)
class App:
    name: str
    id: str


_APP_CACHE_SECONDS = 600
_app_cache: tuple[float, list[App]] | None = None


def _apps(refresh: bool = False) -> list[App]:
    """Start menu apps. Listing them takes a few seconds, so keep them a while."""
    global _app_cache
    if refresh or _app_cache is None or time.monotonic() - _app_cache[0] > _APP_CACHE_SECONDS:
        listed = powershell.run("Get-Apps", timeout=60)["apps"]
        _app_cache = (time.monotonic(), [App(a["name"], a["id"]) for a in listed])
    return _app_cache[1]


def find_app(apps: list[App], query: str) -> App | None:
    """Pick the app a person most likely means by `query`.

    Exact name first, then the shortest name that starts with the query, then
    the shortest that contains it, then one that contains every word of it.
    """
    wanted = query.casefold().strip()
    names = [(app, app.name.casefold()) for app in apps]
    for name_matches in (
        lambda name: name == wanted,
        lambda name: name.startswith(wanted),
        lambda name: wanted in name,
        lambda name: all(word in name for word in wanted.split()),
    ):
        hits = [app for app, name in names if name_matches(name)]
        if hits:
            return min(hits, key=lambda app: len(app.name))
    return None


@tool(read_only=True, idempotent=True)
def list_apps(search: str = "") -> dict[str, Any]:
    """List the apps installed in the Start menu, optionally only those whose
    name contains `search`. Use it when open_app cannot find an app."""
    wanted = search.casefold().strip()
    names = sorted({app.name for app in _apps() if wanted in app.name.casefold()})
    return {"apps": names[:150], "total": len(names)}


@tool()
def open_app(name: str) -> dict[str, Any]:
    """Open an installed app by its name in English as it appears in the Start
    menu, e.g. "Spotify", "Calculator", "Word", "Visual Studio Code"."""
    name = _text(name, "name", 100)
    app = find_app(_apps(), name) or find_app(_apps(refresh=True), name)
    if app is None:
        raise DeskmateError(f"no app called {name!r} is in the Start menu; call list_apps to see what is installed")
    powershell.run("Start-App", {"id": app.id})
    return {"opened": app.name}


# --- keyboard languages -----------------------------------------------------


@tool(idempotent=True)
def add_keyboard_language(tag: str) -> dict[str, Any]:
    """Install a keyboard language, given as a language tag: "en-US" (English,
    US), "en-GB", "de-DE", "sr-Latn-RS" (Serbian Latin), "sr-Cyrl-RS", "hr-HR",
    ... Windows may take a moment to download it."""
    tag = _text(tag, "tag", 35)
    if not _LANGUAGE_TAG.match(tag):
        raise DeskmateError(f"{tag!r} is not a language tag like en-US or sr-Latn-RS")
    return powershell.run("Add-KeyboardLanguage", {"tag": tag})


@tool(destructive=True)
def remove_keyboard_language(language: str) -> dict[str, Any]:
    """Remove an installed keyboard language, given by tag ("de-DE") or name
    ("German"). Only do this when the user clearly asks to remove one."""
    return powershell.run("Remove-KeyboardLanguage", {"tag": _text(language, "language", 60)})


@tool()
def switch_keyboard_language(language: str) -> dict[str, Any]:
    """Switch the keyboard to an installed language in the window the user is
    typing in, like Win+Space does. language: tag ("en-US"), tag prefix ("en"),
    or English name ("English", "Serbian")."""
    return powershell.run("Switch-KeyboardLanguage", {"tag": _text(language, "language", 60)})


# --- system -----------------------------------------------------------------


@tool(idempotent=True)
def set_dark_mode(enabled: bool) -> dict[str, Any]:
    """Switch Windows to dark mode (enabled=true) or light mode (enabled=false)."""
    if not isinstance(enabled, bool):
        raise DeskmateError("enabled must be true or false")
    return powershell.run("Set-DarkMode", {"enabled": enabled})


@tool()
def lock_screen() -> dict[str, Any]:
    """Lock the PC (like Win+L). Only when the user asks for it."""
    return powershell.run("Lock-Screen")


def check() -> dict[str, Any]:
    """Compile every native helper without changing anything (for `deskmate check`)."""
    return powershell.run("Test-Deskmate", timeout=120)
