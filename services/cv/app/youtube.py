"""YouTube URL parsing and official metadata lookup.

COMPLIANCE: this module never downloads, scrapes or extracts YouTube audiovisual
content. It only parses a video ID out of a URL, builds the official embed URL,
and (optionally) calls the documented YouTube Data API v3 ``videos.list``
endpoint for public metadata. See docs/PRIVACY_AND_RIGHTS.md.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

_WATCH_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}
_SHORT_HOSTS = {"youtu.be", "www.youtu.be"}
_NOCOOKIE_HOSTS = {"youtube-nocookie.com", "www.youtube-nocookie.com"}

PREVIEW_MESSAGE = (
    "YouTube preview is available. To run computer-vision analysis, upload a copy "
    "you are authorised to process or provide an authorised direct video source."
)


class YouTubeUrlError(ValueError):
    """Raised for a URL we refuse to treat as a supported YouTube video."""


@dataclass
class ParsedYouTubeUrl:
    video_id: str
    start_seconds: int | None = None

    @property
    def embed_url(self) -> str:
        base = f"https://www.youtube-nocookie.com/embed/{self.video_id}"
        return f"{base}?start={self.start_seconds}" if self.start_seconds else base

    @property
    def watch_url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"


@dataclass
class YouTubeMetadata:
    title: str | None = None
    channel_title: str | None = None
    duration_seconds: int | None = None
    thumbnail_url: str | None = None
    live_broadcast_content: str | None = field(default=None, repr=False)


def _parse_timestamp(raw: str | None) -> int | None:
    if not raw:
        return None
    raw = raw.strip().lower()
    if raw.isdigit():
        return int(raw)
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?", raw)
    if not m or not any(m.groups()):
        return None
    h, mi, s = (int(g) if g else 0 for g in m.groups())
    return h * 3600 + mi * 60 + s


def parse_youtube_url(url: str) -> ParsedYouTubeUrl:
    """Return the video ID (and preview start time) for a supported YouTube URL.

    Accepts watch, youtu.be, shorts and embed forms. Rejects lookalike domains,
    non-http(s) schemes, playlists and live URLs.
    """
    if not isinstance(url, str):
        raise YouTubeUrlError("URL must be a string.")
    url = url.strip()
    if not url or len(url) > 2048:
        raise YouTubeUrlError("Enter a YouTube video URL.")
    if "://" not in url:
        url = "https://" + url
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError as exc:
        raise YouTubeUrlError("That does not look like a valid URL.") from exc

    if parts.scheme not in {"http", "https"}:
        raise YouTubeUrlError("Only http(s) YouTube links are supported.")
    if parts.username or parts.password:
        raise YouTubeUrlError("That does not look like a YouTube link.")
    host = (parts.hostname or "").lower().rstrip(".")
    query = urllib.parse.parse_qs(parts.query)
    path_parts = [p for p in parts.path.split("/") if p]
    start = _parse_timestamp((query.get("t") or query.get("start") or [None])[0])

    video_id: str | None = None
    if host in _SHORT_HOSTS:
        video_id = path_parts[0] if path_parts else None
    elif host in _WATCH_HOSTS or host in _NOCOOKIE_HOSTS:
        head = path_parts[0] if path_parts else ""
        if head == "watch" and host in _WATCH_HOSTS:
            video_id = (query.get("v") or [None])[0]
        elif head in {"shorts", "embed"} and len(path_parts) >= 2:
            video_id = path_parts[1]
        elif head == "live":
            raise YouTubeUrlError("Live streams are not supported in this version.")
        elif head == "playlist":
            raise YouTubeUrlError("Playlists are not supported. Paste a single video link.")
        else:
            raise YouTubeUrlError("Unsupported YouTube link. Paste a single video link.")
    else:
        raise YouTubeUrlError("Only youtube.com and youtu.be links are supported.")

    if not video_id or not VIDEO_ID_RE.fullmatch(video_id):
        raise YouTubeUrlError("Could not find a valid YouTube video ID in that link.")
    return ParsedYouTubeUrl(video_id=video_id, start_seconds=start)


def _iso8601_duration_to_seconds(raw: str | None) -> int | None:
    if not raw:
        return None
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", raw)
    if not m:
        return None
    d, h, mi, s = (int(g) if g else 0 for g in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def fetch_official_metadata(video_id: str, api_key: str | None, timeout: float = 5.0) -> YouTubeMetadata:
    """Look up public metadata via the documented YouTube Data API v3 (videos.list).

    Returns empty metadata when no key is configured or the call fails. Never
    scrapes the watch page.
    """
    if not api_key or not VIDEO_ID_RE.fullmatch(video_id):
        return YouTubeMetadata()
    params = urllib.parse.urlencode(
        {"part": "snippet,contentDetails", "id": video_id, "key": api_key}
    )
    req = urllib.request.Request(
        f"https://www.googleapis.com/youtube/v3/videos?{params}",
        headers={"User-Agent": "SportIQ/0.1"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https host
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return YouTubeMetadata()
    items = payload.get("items") or []
    if not items:
        return YouTubeMetadata()
    snippet = items[0].get("snippet", {})
    details = items[0].get("contentDetails", {})
    thumbs = snippet.get("thumbnails", {})
    thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url")
    return YouTubeMetadata(
        title=snippet.get("title"),
        channel_title=snippet.get("channelTitle"),
        duration_seconds=_iso8601_duration_to_seconds(details.get("duration")),
        thumbnail_url=thumb,
        live_broadcast_content=snippet.get("liveBroadcastContent"),
    )
