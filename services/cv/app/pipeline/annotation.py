"""OpenCV rendering: annotated preview video, heatmap images, shot thumbnails."""

from __future__ import annotations

import queue
import threading
from pathlib import Path

import cv2
import numpy as np

UNRESOLVED_BGR = (200, 200, 200)
TEXT_BGR = (255, 255, 255)


class AnnotatedVideoWriter:
    """Writes sampled, annotated frames. Tries browser-friendly codecs first."""

    CANDIDATES = (("VP80", ".webm"), ("mp4v", ".mp4"))

    def __init__(self, out_stem: Path, fps: float, size: tuple[int, int], threaded: bool = False):
        self.writer = None
        self._queue: queue.Queue | None = None
        self._thread: threading.Thread | None = None
        self._error: BaseException | None = None
        self.path: Path | None = None
        self.codec: str | None = None
        for fourcc, ext in self.CANDIDATES:
            path = out_stem.with_suffix(ext)
            w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*fourcc), fps, size)
            if w.isOpened():
                self.writer, self.path, self.codec = w, path, fourcc
                break
            w.release()
            path.unlink(missing_ok=True)
        self.size = size
        if threaded and self.writer is not None:
            # Encoding (VP8 is slow) overlaps with drawing the next frames.
            self._queue = queue.Queue(maxsize=16)
            self._thread = threading.Thread(target=self._drain, name="sportiq-video-writer", daemon=True)
            self._thread.start()

    def _drain(self) -> None:
        while True:
            frame = self._queue.get()
            if frame is None:
                return
            try:
                self.writer.write(frame)
            except BaseException as exc:  # surfaced on close()
                self._error = exc

    def write(self, frame: np.ndarray) -> None:
        if self.writer is None:
            return
        if (frame.shape[1], frame.shape[0]) != self.size:
            frame = cv2.resize(frame, self.size)
        if self._queue is not None:
            self._queue.put(frame)
        else:
            self.writer.write(frame)

    def close(self) -> None:
        if self._thread is not None:
            self._queue.put(None)
            self._thread.join()
            self._thread = None
        if self.writer is not None:
            self.writer.release()
            self.writer = None
        if self._error is not None:
            raise RuntimeError("video encoding failed") from self._error


def draw_annotations(
    frame: np.ndarray,
    boxes: list[tuple[str, tuple[float, float, float, float], float]],
    team_of: dict[str, str],
    team_colours: dict[str, tuple[int, int, int]],
    trails: dict[str, list[tuple[float, float]]],
    timestamp: float,
    shot_label: str,
) -> np.ndarray:
    out = frame.copy()
    for tid, pts in trails.items():
        colour = team_colours.get(team_of.get(tid, ""), UNRESOLVED_BGR)
        if len(pts) >= 2:
            cv2.polylines(out, [np.array(pts, dtype=np.int32).reshape(-1, 1, 2)], False, colour, 1, cv2.LINE_AA)
    for tid, (x1, y1, x2, y2), conf in boxes:
        colour = team_colours.get(team_of.get(tid, ""), UNRESOLVED_BGR)
        cv2.rectangle(out, (int(x1), int(y1)), (int(x2), int(y2)), colour, 2, cv2.LINE_AA)
        label = f"T{tid.rsplit('_', 1)[-1]} {conf:.2f}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.4, 1)
        cv2.rectangle(out, (int(x1), int(y1) - th - 4), (int(x1) + tw + 4, int(y1)), colour, -1)
        cv2.putText(out, label, (int(x1) + 2, int(y1) - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (20, 20, 20), 1, cv2.LINE_AA)
    banner = f"{timestamp:6.2f}s  {shot_label}  |  IDs are shot-local, not player identities"
    cv2.rectangle(out, (0, 0), (out.shape[1], 22), (24, 18, 12), -1)
    cv2.putText(out, banner, (8, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45, TEXT_BGR, 1, cv2.LINE_AA)
    return out


def render_heatmap(hm: np.ndarray, background: np.ndarray | None, out_path: Path, size=(640, 360)) -> Path:
    peak = float(hm.max()) if hm.size else 0.0
    norm = (hm / peak * 255.0) if peak > 0 else hm * 0
    heat = cv2.resize(norm.astype(np.uint8), size, interpolation=cv2.INTER_CUBIC)
    coloured = cv2.applyColorMap(heat, cv2.COLORMAP_INFERNO)
    if background is not None:
        bg = cv2.resize(background, size)
        bg = cv2.addWeighted(bg, 0.45, np.zeros_like(bg), 0.55, 0)
        alpha = (heat.astype(np.float32) / 255.0)[..., None] * 0.85
        coloured = (bg * (1 - alpha) + coloured * alpha).astype(np.uint8)
    cv2.imwrite(str(out_path), coloured)
    return out_path


def save_thumbnail(frame: np.ndarray, out_path: Path, width: int = 320) -> Path:
    h, w = frame.shape[:2]
    thumb = cv2.resize(frame, (width, int(h * width / w)), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(out_path), thumb, [cv2.IMWRITE_JPEG_QUALITY, 82])
    return out_path
