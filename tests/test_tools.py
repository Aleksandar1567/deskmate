from urllib.parse import parse_qs, urlparse

import pytest

from deskmate import tools, youtube
from deskmate.powershell import DeskmateError
from deskmate.tools import App, find_app, normalize_url


def test_every_tool_has_a_unique_name_and_a_description():
    names = [spec.name for spec in tools.TOOLS]
    assert len(names) == len(set(names))
    assert all((spec.function.__doc__ or "").strip() for spec in tools.TOOLS)


def test_brightness_is_clamped_to_0_100(ps):
    tools.set_brightness(150)
    assert ps.last == ("Set-Brightness", {"level": 100, "change": None, "display": "all"})
    tools.change_brightness(-500, display="external")
    assert ps.last == ("Set-Brightness", {"level": None, "change": -100, "display": "external"})


@pytest.mark.parametrize("bad", ["50", True, None])
def test_brightness_rejects_non_numbers(ps, bad):
    with pytest.raises(DeskmateError):
        tools.set_brightness(bad)
    assert not ps.calls


def test_unknown_display_is_rejected(ps):
    with pytest.raises(DeskmateError, match="display"):
        tools.set_brightness(50, display="tv")


def test_volume_change_and_mute(ps):
    tools.change_volume(-10)
    assert ps.last == ("Set-Volume", {"level": None, "change": -10})
    tools.set_mute(True)
    assert ps.last == ("Set-Mute", {"muted": True})
    with pytest.raises(DeskmateError):
        tools.set_mute("yes")


def test_media_action_must_be_known(ps):
    tools.media_control("next")
    assert ps.last == ("Send-MediaKey", {"action": "next"})
    with pytest.raises(DeskmateError):
        tools.media_control("rewind")


@pytest.mark.parametrize("given, expected", [
    ("github.com", "https://github.com"),
    ("http://example.com/a?b=1", "http://example.com/a?b=1"),
    ("HTTPS://Example.com", "HTTPS://Example.com"),
])
def test_urls_are_normalized(given, expected):
    assert normalize_url(given) == expected


@pytest.mark.parametrize("bad", ["file:///C:/Windows/System32", "javascript:alert(1)", "ftp://x.org", "a b.com", ""])
def test_only_web_links_open(bad):
    with pytest.raises(DeskmateError):
        normalize_url(bad)


def test_google_search_encodes_the_query_and_passes_the_screen(ps):
    tools.search_google("vrijeme Banja Luka & sutra", screen="external")
    function, args = ps.last
    assert function == "Open-Url" and args["screen"] == "external"
    url = urlparse(args["url"])
    assert url.netloc == "www.google.com"
    assert parse_qs(url.query)["q"] == ["vrijeme Banja Luka & sutra"]


def test_unknown_screen_is_rejected(ps):
    with pytest.raises(DeskmateError, match="screen"):
        tools.search_google("x", screen="tv")


def test_youtube_plays_the_top_result(ps, monkeypatch):
    monkeypatch.setattr(youtube, "first_video", lambda query: ("dQw4w9WgXcQ", "Some song"))
    ps.results["Open-Url"] = lambda: {"opened": "...", "screen": "current"}
    result = tools.play_youtube("some song")
    assert ps.last[1]["url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert result["title"] == "Some song"


def test_youtube_falls_back_to_the_search_page(ps, monkeypatch):
    monkeypatch.setattr(youtube, "first_video", lambda query: None)
    ps.results["Open-Url"] = lambda: {"opened": "...", "screen": "current"}
    result = tools.play_youtube("lofi")
    assert ps.last[1]["url"] == "https://www.youtube.com/results?search_query=lofi"
    assert "note" in result


APPS = [
    App("Calculator", "calc-id"),
    App("Google Chrome", "chrome-id"),
    App("Visual Studio Code", "vscode-id"),
    App("Visual Studio Installer", "vsi-id"),
    App("Word", "word-id"),
    App("WordPad", "wordpad-id"),
]


@pytest.mark.parametrize("query, expected", [
    ("word", "Word"),                    # exact beats WordPad
    ("calc", "Calculator"),              # prefix
    ("chrome", "Google Chrome"),         # contains
    ("studio code", "Visual Studio Code"),
    ("visual studio", "Visual Studio Code"),  # shortest of the prefix matches
    ("spotify", None),
])
def test_find_app(query, expected):
    found = find_app(APPS, query)
    assert (found.name if found else None) == expected


def test_open_app_refreshes_the_list_when_an_app_is_missing(ps):
    lists = iter([
        {"apps": [{"name": "Calculator", "id": "calc-id"}]},
        {"apps": [{"name": "Calculator", "id": "calc-id"}, {"name": "Spotify", "id": "spotify-id"}]},
    ])
    ps.results["Get-Apps"] = lambda: next(lists)
    assert tools.open_app("spotify") == {"opened": "Spotify"}
    assert ps.last == ("Start-App", {"id": "spotify-id"})


def test_open_app_explains_a_miss(ps):
    ps.results["Get-Apps"] = {"apps": [{"name": "Calculator", "id": "calc-id"}]}
    with pytest.raises(DeskmateError, match="list_apps"):
        tools.open_app("Photoshop")


@pytest.mark.parametrize("tag", ["en-US", "sr-Latn-RS", "de", "zh-Hans-CN"])
def test_language_tags_are_accepted(ps, tag):
    tools.add_keyboard_language(tag)
    assert ps.last == ("Add-KeyboardLanguage", {"tag": tag})


@pytest.mark.parametrize("tag", ["english", "en_US", "en-US; rm -rf /", "e"])
def test_bad_language_tags_are_rejected(ps, tag):
    with pytest.raises(DeskmateError):
        tools.add_keyboard_language(tag)
