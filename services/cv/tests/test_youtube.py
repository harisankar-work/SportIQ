import pytest

from app.youtube import YouTubeUrlError, fetch_official_metadata, parse_youtube_url

VID = "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "url,start",
    [
        (f"https://www.youtube.com/watch?v={VID}", None),
        (f"https://youtube.com/watch?v={VID}&t=90", 90),
        (f"http://m.youtube.com/watch?feature=share&v={VID}", None),
        (f"https://youtu.be/{VID}?t=1m30s", 90),
        (f"https://www.youtube.com/shorts/{VID}", None),
        (f"https://www.youtube.com/embed/{VID}?start=12", 12),
        (f"https://www.youtube-nocookie.com/embed/{VID}", None),
        (f"youtube.com/watch?v={VID}", None),
        (f"https://www.youtube.com/watch?v={VID}&list=PL123", None),
    ],
)
def test_accepts_supported_forms(url, start):
    p = parse_youtube_url(url)
    assert p.video_id == VID
    assert p.start_seconds == start
    assert p.embed_url.startswith(f"https://www.youtube-nocookie.com/embed/{VID}")


@pytest.mark.parametrize(
    "url",
    [
        f"https://youtube.com.evil.example/watch?v={VID}",
        f"https://evil.example/youtube.com/watch?v={VID}",
        f"https://notyoutube.com/watch?v={VID}",
        f"https://youtube.com@evil.example/watch?v={VID}",
        f"https://user:pw@www.youtube.com/watch?v={VID}",
        f"javascript:alert(1)//youtube.com/watch?v={VID}",
        f"ftp://www.youtube.com/watch?v={VID}",
        "https://www.youtube.com/playlist?list=PL123",
        f"https://www.youtube.com/live/{VID}",
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/watch?v=<script>alert</script>",
        "https://www.youtube.com/channel/UC123",
        "",
        "   ",
    ],
)
def test_rejects_malicious_or_unsupported(url):
    with pytest.raises(YouTubeUrlError):
        parse_youtube_url(url)


def test_metadata_without_key_makes_no_network_call(monkeypatch):
    import urllib.request

    def boom(*a, **k):
        raise AssertionError("network call attempted")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    meta = fetch_official_metadata(VID, None)
    assert meta.title is None and meta.duration_seconds is None
