"""Media inspection and validation.

Uploaded files are untrusted. We check the container signature (not the file
extension), probe streams with ffprobe when it is installed (falling back to
OpenCV), and enforce size/duration/dimension limits.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2

MAX_DIMENSION = 4096


class MediaValidationError(ValueError):
    """The file is not a supported, decodable video."""


@dataclass
class MediaInfo:
    container: str
    duration_seconds: float
    width: int
    height: int
    fps: float
    frame_count: int
    video_codec: str | None
    size_bytes: int
    variable_frame_rate: bool | None
    probe: str  # "ffprobe" or "opencv"

    def to_dict(self) -> dict:
        return asdict(self)


def sniff_container(head: bytes) -> str | None:
    """Identify the container from the first bytes of the file."""
    if len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12]
        return "mov" if brand == b"qt  " else "mp4"
    # Some MOV files start with other atoms before ftyp.
    if len(head) >= 8 and head[4:8] in {b"moov", b"mdat", b"wide", b"free"}:
        return "mov"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    return None


def _probe_ffprobe(path: Path) -> dict | None:
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    # Arguments passed as a list: no shell, no user string interpolation.
    cmd = [
        exe, "-v", "error", "-print_format", "json",
        "-show_streams", "-show_format", str(path),
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=30, check=True)
    except (subprocess.SubprocessError, OSError):
        return None
    try:
        return json.loads(out.stdout.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None


def _ratio(raw: str | None) -> float:
    if not raw or raw in {"0/0", "N/A"}:
        return 0.0
    if "/" in raw:
        num, den = raw.split("/", 1)
        try:
            return float(num) / float(den) if float(den) else 0.0
        except ValueError:
            return 0.0
    try:
        return float(raw)
    except ValueError:
        return 0.0


def inspect_media(path: Path) -> MediaInfo:
    path = Path(path)
    size = path.stat().st_size
    if size == 0:
        raise MediaValidationError("The file is empty.")
    with path.open("rb") as fh:
        head = fh.read(64)
    container = sniff_container(head)
    if container is None:
        raise MediaValidationError("Unsupported file type. Upload an MP4, MOV or WebM video.")

    probe = _probe_ffprobe(path)
    if probe is not None:
        vstreams = [s for s in probe.get("streams", []) if s.get("codec_type") == "video"]
        if not vstreams:
            raise MediaValidationError("The file contains no video stream.")
        vs = vstreams[0]
        avg = _ratio(vs.get("avg_frame_rate"))
        real = _ratio(vs.get("r_frame_rate"))
        duration = float(probe.get("format", {}).get("duration") or vs.get("duration") or 0.0)
        info = MediaInfo(
            container=container,
            duration_seconds=duration,
            width=int(vs.get("width") or 0),
            height=int(vs.get("height") or 0),
            fps=avg or real,
            frame_count=int(vs.get("nb_frames") or 0) or int(round(duration * (avg or real))),
            video_codec=vs.get("codec_name"),
            size_bytes=size,
            variable_frame_rate=(abs(avg - real) > 0.01) if avg and real else None,
            probe="ffprobe",
        )
    else:
        cap = cv2.VideoCapture(str(path))
        try:
            if not cap.isOpened():
                raise MediaValidationError("The video could not be decoded.")
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            fourcc_int = int(cap.get(cv2.CAP_PROP_FOURCC) or 0)
            codec = "".join(chr((fourcc_int >> 8 * i) & 0xFF) for i in range(4)).strip("\x00 ") or None
            ok, _ = cap.read()
            if not ok:
                raise MediaValidationError("The video has no decodable frames.")
            duration = frames / fps if fps > 0 and frames > 0 else 0.0
            if duration <= 0:
                # Containers without an index (e.g. some WebM) report no frame
                # count: walk the stream once, bounded, and use the last PTS.
                counted, last_ms = 1, 0.0
                while counted < 240 * 4 * 3600 and cap.grab():
                    counted += 1
                    last_ms = cap.get(cv2.CAP_PROP_POS_MSEC) or last_ms
                frames = counted
                duration = (last_ms / 1000.0) if last_ms > 0 else (counted / fps if fps > 0 else 0.0)
                if duration > 0 and fps <= 0:
                    fps = counted / duration
        finally:
            cap.release()
        info = MediaInfo(
            container=container,
            duration_seconds=duration,
            width=width,
            height=height,
            fps=fps,
            frame_count=frames,
            video_codec=codec,
            size_bytes=size,
            variable_frame_rate=None,  # OpenCV cannot tell reliably
            probe="opencv",
        )
    return info


def validate_media(info: MediaInfo, max_bytes: int, max_duration: float) -> None:
    if info.size_bytes > max_bytes:
        raise MediaValidationError(
            f"File is too large ({info.size_bytes / 1e6:.0f} MB). Limit is {max_bytes / 1e6:.0f} MB."
        )
    if info.duration_seconds <= 0:
        raise MediaValidationError("The video has zero duration.")
    if info.duration_seconds > max_duration:
        raise MediaValidationError(
            f"Video is too long ({info.duration_seconds:.0f}s). Limit is {max_duration:.0f}s."
        )
    if not (16 <= info.width <= MAX_DIMENSION and 16 <= info.height <= MAX_DIMENSION):
        raise MediaValidationError(f"Unsupported frame size {info.width}x{info.height}.")
    if info.fps <= 0 or info.fps > 240:
        raise MediaValidationError("Could not determine a valid frame rate.")
