"""Tests for scripts/fetch_demo_clips.py. No network: tiny generated videos and a fake downloader."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import re
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "fetch_demo_clips.py"
spec = importlib.util.spec_from_file_location("fetch_demo_clips", SCRIPT)
fdc = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fdc  # dataclasses look the module up while it loads
spec.loader.exec_module(fdc)


def make_clip(path: Path, fps: float, n: int, size=(160, 90)) -> None:
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"VP80"), fps, size)
    assert w.isOpened()
    for i in range(n):
        img = np.full((size[1], size[0], 3), (40, 150 + i % 50, 40), np.uint8)
        cv2.putText(img, str(i), (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (255, 255, 255), 2)
        w.write(img)
    w.release()


def frames_and_fps(path: Path) -> tuple[int, float]:
    cap = cv2.VideoCapture(str(path))
    n = 0
    while cap.grab():
        n += 1
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    return n, fps


def test_manifest_is_commons_only_with_pinned_checksums():
    keys = [c.key for c in fdc.CLIPS]
    assert len(keys) == len(set(keys)) == 3
    for c in fdc.CLIPS:
        assert c.licence in {"CC BY 3.0", "CC BY 4.0", "CC BY-SA 3.0"}
        assert c.page.startswith("https://commons.wikimedia.org/")
        for s in c.sources:
            assert s.url.startswith("https://upload.wikimedia.org/wikipedia/commons/")
            assert re.fullmatch(r"[0-9a-f]{40}", s.sha1) and s.size > 0
            assert "youtube" not in s.url.lower()
    assert len(next(c for c in fdc.CLIPS if c.key == "rmj_joined").sources) == 12


def test_join_timed_keeps_real_duration_of_low_frame_rate_clips(tmp_path):
    a, b = tmp_path / "a.webm", tmp_path / "b.webm"
    make_clip(a, 2.0, 4)  # 4 frames at 2 fps: 2 s of real time
    make_clip(b, 2.0, 6)  # 3 s
    out = tmp_path / "joined.webm"
    secs = fdc.join_timed([a, b], out, fps=25.0, last_hold=0.5)
    # Each clip lasts (frames - 1) / 2 s up to its last frame, plus the 0.5 s hold.
    assert secs == pytest.approx(2.0 + 3.0, abs=0.08)
    n, fps = frames_and_fps(out)
    assert fps == pytest.approx(25.0) and n == pytest.approx(125, abs=2)
    assert (cv2.VideoCapture(str(out)).get(cv2.CAP_PROP_FRAME_WIDTH), ) == (fdc.OUT_SIZE[0],)


def test_join_timed_window_keeps_only_that_part_of_the_timeline(tmp_path):
    a, b = tmp_path / "a.webm", tmp_path / "b.webm"
    make_clip(a, 2.0, 4)  # 0-2 s of the joined timeline
    make_clip(b, 2.0, 6)  # 2-5 s
    out = tmp_path / "joined.webm"
    secs = fdc.join_timed([a, b], out, fps=25.0, last_hold=0.5, window=(1.0, 4.0))
    assert secs == pytest.approx(3.0, abs=0.05)
    assert frames_and_fps(out)[0] == pytest.approx(75, abs=1)
    with pytest.raises(RuntimeError):
        fdc.join_timed([a, b], tmp_path / "none.webm", fps=25.0, window=(30.0, 40.0))


def test_demo_clips_are_single_matches_of_at_most_two_minutes():
    # Compilations and tributes mix matches and kits, which makes kit groups and squad lists misleading.
    assert [c.key for c in fdc.CLIPS] == ["wc22_valencia", "rmj_joined", "nafta_rakoczi"]
    for c in fdc.CLIPS:
        if c.prepare != "copy":
            assert c.cut is not None and c.cut[1] - c.cut[0] <= 120.0


def test_cut_copies_only_the_requested_window(tmp_path):
    src = tmp_path / "src.webm"
    make_clip(src, 25.0, 100)  # 4 s
    out = tmp_path / "cut.webm"
    secs = fdc.cut(src, out, 1.0, 3.0)
    assert secs == pytest.approx(2.0, abs=0.05)
    assert frames_and_fps(out)[0] == pytest.approx(50, abs=1)
    with pytest.raises(RuntimeError):
        fdc.cut(src, tmp_path / "empty.webm", 10.0, 12.0)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def test_fetch_reuses_verified_copy_and_rejects_bad_checksum(tmp_path, monkeypatch):
    data = b"pretend video bytes"
    src = fdc.Source("a/ab/Example.webm", hashlib.sha1(data).hexdigest(), len(data))
    calls = []

    def fake_urlopen(req, timeout=0):
        calls.append(req.full_url)
        return FakeResponse(data)

    monkeypatch.setattr(fdc.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(fdc.time, "sleep", lambda s: None)
    p = fdc.fetch(src, tmp_path)
    assert p.read_bytes() == data and len(calls) == 1
    assert calls[0].startswith("https://upload.wikimedia.org/wikipedia/commons/a/ab/")
    fdc.fetch(src, tmp_path)  # verified copy on disk: no second download
    assert len(calls) == 1

    bad = fdc.Source("a/ab/Other.webm", "0" * 40, len(data))
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        fdc.fetch(bad, tmp_path, retries=2)
    assert not (tmp_path / "Other.webm").exists() and not (tmp_path / "Other.webm.part").exists()


def test_credits_name_every_author_and_licence(tmp_path):
    text = fdc.write_credits(fdc.CLIPS, tmp_path).read_text(encoding="utf-8")
    for c in fdc.CLIPS:
        assert c.licence in text and c.credit in text and c.page in text
    assert "CC BY-SA" in text


def test_rate_limits_back_off_and_honour_retry_after():
    import email.message
    import urllib.error

    def http_error(code, retry_after=None):
        h = email.message.Message()
        if retry_after is not None:
            h["Retry-After"] = retry_after
        return urllib.error.HTTPError("https://upload.wikimedia.org/x", code, "Too many requests", h, None)

    assert fdc._backoff_seconds(http_error(429, "45"), 1) == 45
    assert fdc._backoff_seconds(http_error(429, "9999"), 1) == fdc.MAX_BACKOFF
    assert fdc._backoff_seconds(http_error(429), 1) == 30 and fdc._backoff_seconds(http_error(503), 2) == 60
    assert fdc._backoff_seconds(TimeoutError("slow"), 2) == 10


def test_main_stops_cleanly_and_reports_resume(tmp_path, monkeypatch, capsys):
    def fail(src, dest_dir, retries=5):
        raise RuntimeError(f"could not fetch {src.filename}: HTTP Error 429")

    monkeypatch.setattr(fdc, "fetch", fail)
    assert fdc.main(["--out", str(tmp_path), "--only", "wc22_valencia"]) == 1
    assert "run the same command again later to resume" in capsys.readouterr().err


def _tiny_clip(tmp_path):
    src = tmp_path / "src.webm"
    make_clip(src, 25.0, 30)
    data = src.read_bytes()
    clip = fdc.Clip("tiny", "t", "CC BY 4.0", "a", "https://commons.wikimedia.org/x",
                    [fdc.Source("a/ab/src.webm", hashlib.sha1(data).hexdigest(), len(data))], "copy")
    return clip, src


def test_build_stamp_marks_only_complete_unchanged_current_builds(tmp_path, monkeypatch):
    clip, src = _tiny_clip(tmp_path)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    assert not fdc.is_built(clip, out_dir)
    out = fdc.prepare(clip, [src], out_dir)
    assert fdc.is_built(clip, out_dir) and not list(out_dir.glob("*.part.webm"))
    out.write_bytes(out.read_bytes() + b"x")  # edited or truncated output
    assert not fdc.is_built(clip, out_dir)
    fdc.prepare(clip, [src], out_dir)
    monkeypatch.setattr(fdc, "RECIPE_VERSION", fdc.RECIPE_VERSION + 1)  # recipe changed
    assert not fdc.is_built(clip, out_dir)


def test_failed_build_leaves_no_stamp_or_partial_file(tmp_path):
    clip, src = _tiny_clip(tmp_path)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    fdc.prepare(clip, [src], out_dir)
    broken = fdc.Clip(**{**clip.__dict__, "prepare": "cut", "cut": (50.0, 60.0)})
    with pytest.raises(RuntimeError):
        fdc.prepare(broken, [src], out_dir)
    assert not fdc.is_built(broken, out_dir) and not list(out_dir.glob("*.part.webm"))


def test_main_reuses_built_videos_unless_rebuild(tmp_path, monkeypatch, capsys):
    clip, src = _tiny_clip(tmp_path)
    monkeypatch.setattr(fdc, "CLIPS", [clip])
    monkeypatch.setattr(fdc, "fetch", lambda s, d, retries=5: src)
    builds = []
    real_prepare = fdc.prepare
    monkeypatch.setattr(fdc, "prepare", lambda c, raw, out: builds.append(c.key) or real_prepare(c, raw, out))
    args = ["--out", str(tmp_path / "out")]
    assert fdc.main(args) == 0 and fdc.main(args) == 0
    assert builds == ["tiny"] and "already built, kept" in capsys.readouterr().out
    assert fdc.main(args + ["--rebuild"]) == 0 and builds == ["tiny", "tiny"]


def test_analyse_can_skip_the_broadcast_view(monkeypatch, tmp_path):
    posted = []
    monkeypatch.setattr(fdc, "_post_multipart", lambda url, path, fields: {"video_id": "vid_x"})
    monkeypatch.setattr(fdc, "_post_json", lambda url, payload: posted.append((url, payload)) or {"analysis_id": "an_x"})
    clip = tmp_path / "c.webm"
    assert fdc.analyse("http://api/", clip) == "an_x"
    assert fdc.analyse("http://api", clip, broadcast=False) == "an_x"
    assert posted == [
        ("http://api/api/v1/analyses", {"video_id": "vid_x", "config": {}}),
        ("http://api/api/v1/analyses", {"video_id": "vid_x", "config": {"enable_broadcast_render": False}}),
    ]
