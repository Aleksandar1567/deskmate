"""Find the top YouTube search result, without an API key.

YouTube's search page embeds its results as JSON. The first "videoRenderer" in
it is the top organic result; ads use other renderer names, so they are skipped.
If YouTube changes the page, first_video() returns None and deskmate falls back
to opening the search page itself.
"""

import json
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

_VIDEO = re.compile(r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"')
_TITLE = re.compile(r'"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"')

# Without these, visitors from some countries get a cookie-consent page first.
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko)",
    "Accept-Language": "en-US,en;q=0.9",
    "Cookie": "CONSENT=YES+1; SOCS=CAI",
}


def search_url(query: str) -> str:
    return "https://www.youtube.com/results?" + urlencode({"search_query": query})


def watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def parse_first_video(html: str) -> tuple[str, str | None] | None:
    """Return (video id, title) of the top result in a search page, or None."""
    video = _VIDEO.search(html)
    if not video:
        return None
    title = None
    # The title follows the id inside the same renderer, a few hundred bytes later.
    found = _TITLE.search(html, video.end(), video.end() + 4000)
    if found:
        try:
            title = json.loads(f'"{found.group(1)}"')
        except ValueError:
            title = None
    return video.group(1), title


def first_video(query: str, timeout: float = 8.0) -> tuple[str, str | None] | None:
    """Search YouTube and return (video id, title) of the top result, or None."""
    request = Request(search_url(query), headers=_HEADERS)
    try:
        with urlopen(request, timeout=timeout) as response:
            html = response.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    return parse_first_video(html)
