"""Camera-shot boundary detection from HSV colour-histogram distances (OpenCV).

Runs in streaming mode so the tracker can be reset the moment a cut is
confirmed. A minimum-shot-duration debounce suppresses noisy micro-shots
(flashes, graphics wipes). Shots are then typed by the fraction of
pitch-green pixels so that only wide pitch views feed spatial metrics.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import cv2
import numpy as np

# OpenCV hue is 0..180. Grass typically sits between ~35 and ~85.
GREEN_LOWER = np.array([35, 60, 40], dtype=np.uint8)
GREEN_UPPER = np.array([85, 255, 255], dtype=np.uint8)


def pitch_mask(bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return cv2.inRange(hsv, GREEN_LOWER, GREEN_UPPER)


def green_ratio(bgr: np.ndarray) -> float:
    m = pitch_mask(bgr)
    return float(cv2.countNonZero(m)) / float(m.size)


def hsv_histogram(bgr: np.ndarray) -> np.ndarray:
    small = cv2.resize(bgr, (160, 90), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [30, 32], [0, 180, 0, 256])
    cv2.normalize(hist, hist, alpha=1.0, norm_type=cv2.NORM_L1)
    return hist


def histogram_distance(a: np.ndarray, b: np.ndarray) -> float:
    return float(cv2.compareHist(a, b, cv2.HISTCMP_BHATTACHARYYA))


@dataclass
class ShotConfig:
    cut_threshold: float = 0.45  # absolute Bhattacharyya distance
    adaptive_factor: float = 3.0  # distance must also exceed factor * recent median
    strong_cut_threshold: float = 0.75  # a jump this large is a cut even inside a flickering shot
    min_shot_seconds: float = 1.0
    wide_green_ratio: float = 0.40
    medium_green_ratio: float = 0.15
    min_usable_seconds: float = 1.5


@dataclass
class Shot:
    index: int
    start_seconds: float
    end_seconds: float = 0.0
    green_ratios: list[float] = field(default_factory=list)
    frame_count: int = 0
    cut_score: float | None = None  # distance that opened this shot (None for first)

    @property
    def shot_id(self) -> str:
        return f"shot_{self.index + 1:03d}"

    @property
    def duration(self) -> float:
        return max(0.0, self.end_seconds - self.start_seconds)

    @property
    def mean_green_ratio(self) -> float:
        return float(np.mean(self.green_ratios)) if self.green_ratios else 0.0


def quality_for(shot_type: str, flags: list[str]) -> str:
    """How a shot of this type is used: good, limited, or unusable (left out)."""
    if shot_type == "close_up_or_non_pitch":
        return "unusable"
    return "good" if shot_type == "wide" and "short_shot" not in flags else "limited"


class ShotSegmenter:
    """Feed sampled frames in order; returns True from ``update`` when a new shot starts."""

    def __init__(self, config: ShotConfig | None = None, sample_interval: float = 0.2):
        self.config = config or ShotConfig()
        self.sample_interval = sample_interval
        self.shots: list[Shot] = []
        self._prev_hist: np.ndarray | None = None
        self._recent: deque[float] = deque(maxlen=25)
        self.distances: list[tuple[float, float]] = []

    @property
    def current(self) -> Shot:
        return self.shots[-1]

    def update(self, timestamp: float, bgr: np.ndarray) -> bool:
        hist = hsv_histogram(bgr)
        g = green_ratio(bgr)
        new_shot = False
        if self._prev_hist is None:
            self.shots.append(Shot(0, timestamp))
            new_shot = True
        else:
            d = histogram_distance(self._prev_hist, hist)
            self.distances.append((timestamp, d))
            baseline = float(np.median(self._recent)) if self._recent else 0.0
            is_cut = d >= self.config.cut_threshold and (d >= self.config.adaptive_factor * baseline or d >= self.config.strong_cut_threshold)
            long_enough = (timestamp - self.current.start_seconds) >= self.config.min_shot_seconds
            if is_cut and long_enough:
                self.current.end_seconds = timestamp
                self.shots.append(Shot(len(self.shots), timestamp, cut_score=round(d, 4)))
                self._recent.clear()
                new_shot = True
            else:
                self._recent.append(d)
        shot = self.current
        shot.green_ratios.append(g)
        shot.frame_count += 1
        shot.end_seconds = timestamp + self.sample_interval
        self._prev_hist = hist
        return new_shot

    def finalize(self, clip_duration: float) -> list[Shot]:
        if self.shots:
            self.shots[-1].end_seconds = min(max(self.shots[-1].end_seconds, 0.0), clip_duration) or clip_duration
        return self.shots

    def classify(self, shot: Shot) -> tuple[str, str, list[str]]:
        """Return (shot_type, quality, flags)."""
        flags: list[str] = []
        g = shot.mean_green_ratio
        if g >= self.config.wide_green_ratio:
            shot_type = "wide"
        elif g >= self.config.medium_green_ratio:
            shot_type = "medium_or_unknown"
        else:
            shot_type = "close_up_or_non_pitch"
        if shot.duration < self.config.min_usable_seconds:
            flags.append("short_shot")
        if shot.duration < 2.5 and shot.cut_score is not None:
            flags.append("possible_replay_or_graphic")
        return shot_type, quality_for(shot_type, flags), flags
