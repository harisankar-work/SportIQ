import numpy as np
import pytest

from app.pipeline.media import MediaInfo, MediaValidationError, inspect_media, sniff_container, validate_media
from app.pipeline.sampling import frame_timestamp, sample_frames


def test_sniff_by_signature_not_extension():
    assert sniff_container(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 8) == "mp4"
    assert sniff_container(b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 8) == "mov"
    assert sniff_container(b"\x1a\x45\xdf\xa3" + b"\x00" * 8) == "webm"
    assert sniff_container(b"GIF89a" + b"\x00" * 10) is None
    assert sniff_container(b"%PDF-1.7") is None


def test_rejects_empty_and_garbage(tmp_path):
    empty = tmp_path / "e.mp4"
    empty.write_bytes(b"")
    with pytest.raises(MediaValidationError):
        inspect_media(empty)
    fake = tmp_path / "fake.mp4"  # right extension, wrong content
    fake.write_bytes(b"this is not a video" * 10)
    with pytest.raises(MediaValidationError):
        inspect_media(fake)
    corrupt = tmp_path / "corrupt.mp4"  # right signature, no decodable stream
    corrupt.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 500)
    with pytest.raises(MediaValidationError):
        inspect_media(corrupt)


def test_inspects_real_clip(short_clip):
    info = inspect_media(short_clip)
    assert info.container == "webm"
    assert (info.width, info.height) == (1280, 720)
    assert info.fps == pytest.approx(25, abs=0.5)
    assert info.duration_seconds == pytest.approx(6.0, abs=0.2)


def _info(**kw):
    base = dict(container="mp4", duration_seconds=10, width=1280, height=720, fps=25, frame_count=250,
                video_codec="h264", size_bytes=1000, variable_frame_rate=False, probe="opencv")
    base.update(kw)
    return MediaInfo(**base)


@pytest.mark.parametrize(
    "kw",
    [dict(size_bytes=10_000_000), dict(duration_seconds=0), dict(duration_seconds=5000),
     dict(width=8000), dict(fps=0)],
)
def test_limits(kw):
    with pytest.raises(MediaValidationError):
        validate_media(_info(**kw), max_bytes=5_000_000, max_duration=1200)


def test_valid_limits_pass():
    validate_media(_info(), max_bytes=5_000_000, max_duration=1200)


def test_timestamp_prefers_pts_and_falls_back_to_index():
    assert frame_timestamp(1234.0, 10, 25.0) == pytest.approx(1.234)  # VFR-safe: uses PTS
    assert frame_timestamp(0.0, 50, 25.0) == pytest.approx(2.0)  # constant-rate fallback
    assert frame_timestamp(0.0, 50, 0.0) == 0.0


def test_sampling_rate_and_monotonic_timestamps(short_clip):
    frames = list(sample_frames(short_clip, 5.0, 640))
    ts = [f.timestamp_seconds for f in frames]
    assert len(frames) == pytest.approx(30, abs=2)
    assert all(b > a for a, b in zip(ts, ts[1:]))
    assert np.allclose(np.diff(ts), 0.2, atol=0.05)
    assert frames[0].image.shape[1] == 640 and frames[0].scale == pytest.approx(0.5)
