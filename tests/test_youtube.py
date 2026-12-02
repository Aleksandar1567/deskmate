from deskmate.youtube import parse_first_video, search_url

# Trimmed shape of the JSON inside a YouTube search page: an ad first, then the
# top organic result.
PAGE = (
    'var ytInitialData = {"contents":[{"adSlotRenderer":{"videoId":"AAAAAAAAAAA"}},'
    '{"videoRenderer":{"videoId":"abcDEF123_-","thumbnail":{"thumbnails":[]},'
    '"title":{"runs":[{"text":"Bajaga \\"Moji drugovi\\" \\u0161 live"}]}}},'
    '{"videoRenderer":{"videoId":"ZZZZZZZZZZZ","title":{"runs":[{"text":"second"}]}}}]}'
)


def test_top_organic_result_is_picked_and_ads_skipped():
    assert parse_first_video(PAGE) == ("abcDEF123_-", 'Bajaga "Moji drugovi" š live')


def test_page_without_results():
    assert parse_first_video("<html>consent.youtube.com</html>") is None


def test_search_url_encodes_the_query():
    assert search_url("Bajaga & Instruktori") == (
        "https://www.youtube.com/results?search_query=Bajaga+%26+Instruktori"
    )
