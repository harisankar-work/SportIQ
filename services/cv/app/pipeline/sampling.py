"""Timestamp-preserving frame sampling with OpenCV."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import cv2
import numpy as np


@dataclass
class SampledFrame:
    index: int  # sequence number among sampled frames
    source_frame: int  # frame number in the source video
    timestamp_seconds: float  # presentation timestamp in the source
    image: np.ndarray  # BGR, resized to analysis width
    scale: float  # analysis_px = source_px * scale


def frame_timestamp(pos_msec: float, frame_number: int, fps: float) -> float:
    """Prefer the container's presentation timestamp; fall back to index/fps.

    OpenCV reports CAP_PROP_POS_MSEC from stream PTS, which stays correct for
    variable-frame-rate files. Some backends report 0 for every frame, in which
    case we derive the time from the frame index.
    """
    if pos_msec and pos_msec > 0:
        return pos_msec / 1000.0
    if fps > 0:
        return frame_number / fps
    return 0.0


def resize_to_width(image: np.ndarray, width: int) -> tuple[np.ndarray, float]:
    h, w = image.shape[:2]
    if w <= width:
        return image, 1.0
    scale = width / float(w)
    return cv2.resize(image, (width, int(round(h * scale))), interpolation=cv2.INTER_AREA), scale


def sample_frames(
    path: Path, sample_fps: float, analysis_width: int, fps_hint: float = 0.0
) -> Iterator[SampledFrame]:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError("Could not open video for decoding.")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) or fps_hint
    interval = 1.0 / sample_fps
    next_t = 0.0
    frame_no = -1
    seq = 0
    last_t = -1.0
    try:
        while True:
            if not cap.grab():
                break
            frame_no += 1
            t = frame_timestamp(cap.get(cv2.CAP_PROP_POS_MSEC), frame_no, fps)
            # POS_MSEC on some backends is the *next* frame's time; keep monotonic.
            if t <= last_t:
                t = last_t + (1.0 / fps if fps > 0 else 0.001)
            last_t = t
            if t + 1e-6 < next_t:
                continue
            ok, img = cap.retrieve()
            if not ok or img is None:
                continue
            small, scale = resize_to_width(img, analysis_width)
            yield SampledFrame(seq, frame_no, round(t, 4), small, scale)
            seq += 1
            next_t += interval
            while next_t <= t:
                next_t += interval
    finally:
        cap.release()
