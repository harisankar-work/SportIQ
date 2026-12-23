"""Camera-motion compensation within a shot (OpenCV KLT + RANSAC).

Broadcast cameras pan and zoom, so a pitch calibration made on a shot's first
frame is only valid for later frames if we know how the camera moved. For each
sampled frame we track corners on the pitch (players masked out) with pyramidal
Lucas-Kanade optical flow, keep forward-backward consistent tracks, and fit a
similarity transform (pan, zoom, small roll) with RANSAC. Chaining these gives
``H_ref_from_cur``: a 3x3 map from the current frame to the shot's first frame.

When too few reliable points remain (fast whip pans, close-ups, heavy blur) the
frame is marked ``lost`` and the previous estimate is kept; projections from lost
frames are flagged rather than trusted.

``PictureShift`` is a lighter sibling for the tracker. It only needs to know how
the picture moved since the last one, to within a few pixels, so it works on a
half-size copy of the whole picture (stands and boards included).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .shot_detection import pitch_mask

MIN_INLIERS = 12
_LK = dict(winSize=(21, 21), maxLevel=4, criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))


def _similarity(prev: np.ndarray, cur: np.ndarray, mask: np.ndarray | None, guess: tuple[float, float]) -> np.ndarray | None:
    """2x3 map prev -> cur from corners followed there and back, or None when too few agree."""
    pts = cv2.goodFeaturesToTrack(prev, maxCorners=600, qualityLevel=0.01, minDistance=8, mask=mask, blockSize=5)
    if pts is None or len(pts) < MIN_INLIERS:
        return None
    shift = np.array(guess, np.float32)
    nxt, st, _ = cv2.calcOpticalFlowPyrLK(prev, cur, pts, pts + shift, flags=cv2.OPTFLOW_USE_INITIAL_FLOW, **_LK)
    back, st2, _ = cv2.calcOpticalFlowPyrLK(cur, prev, nxt, nxt - shift, flags=cv2.OPTFLOW_USE_INITIAL_FLOW, **_LK)
    good = (st.reshape(-1) == 1) & (st2.reshape(-1) == 1) & (np.linalg.norm(pts - back, axis=2).reshape(-1) < 1.0)
    if int(good.sum()) < MIN_INLIERS:
        return None
    M, inl = cv2.estimateAffinePartial2D(pts[good], nxt[good], method=cv2.RANSAC, ransacReprojThreshold=2.0, maxIters=2000, confidence=0.995)
    if M is None or inl is None or int(inl.sum()) < MIN_INLIERS:
        return None
    return M if 0.8 <= float(np.hypot(M[0, 0], M[1, 0])) <= 1.25 else None


class PictureShift:
    """How the camera moved the picture since the previous one (pan, zoom, small roll), for the tracker."""

    SCALES = (0.5, 0.25)  # the smaller copy is tried when blur or a big jump defeats the first

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._prev: list[np.ndarray] | None = None
        self._prev_boxes: list = []

    def update(self, frame: np.ndarray, boxes=()) -> np.ndarray | None:
        """2x3 map from the previous picture to this one; None on the first picture of a shot or when unsure."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        cur = [cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) for s in self.SCALES]
        prev, prev_boxes = self._prev, self._prev_boxes
        self._prev, self._prev_boxes = cur, [tuple(b) for b in boxes]
        if prev is None or prev[0].shape != cur[0].shape:
            return None
        small = [im.astype(np.float32) for im in (prev[-1], cur[-1])]
        (dx, dy), _ = cv2.phaseCorrelate(*small, cv2.createHanningWindow(small[0].shape[::-1], cv2.CV_32F))
        for s, a, b in zip(self.SCALES, prev, cur):
            mask = np.full(a.shape, 255, np.uint8)
            for x1, y1, x2, y2 in prev_boxes:  # players move on their own
                cv2.rectangle(mask, (int(x1 * s) - 2, int(y1 * s) - 2), (int(x2 * s) + 2, int(y2 * s) + 2), 0, -1)
            k = s / self.SCALES[-1]
            M = _similarity(a, b, mask, (dx * k, dy * k))
            if M is not None:
                M[:, 2] /= s
                return M
        return None


def _to3(m: np.ndarray) -> np.ndarray:
    return np.vstack([m, [0.0, 0.0, 1.0]])


@dataclass
class MotionStep:
    H_ref_from_cur: np.ndarray
    status: str  # "reference" | "tracked" | "lost"
    inliers: int


@dataclass
class ShotMotionSummary:
    frames: int = 0
    lost: int = 0
    inliers: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        tracked = self.frames - self.lost
        return {
            "status": "not_applicable" if self.frames <= 1 else ("tracked" if self.lost == 0 else ("partially_lost" if tracked > self.lost else "lost")),
            "frames": self.frames,
            "lost_frames": self.lost,
            "median_inliers": int(np.median(self.inliers)) if self.inliers else None,
        }


class CameraMotionEstimator:
    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._prev: np.ndarray | None = None
        self._prev_mask: np.ndarray | None = None
        self._H = np.eye(3)  # ref <- current

    @staticmethod
    def feature_mask(frame: np.ndarray, boxes) -> np.ndarray:
        grass = pitch_mask(frame)
        closed = cv2.morphologyEx(grass, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (25, 25)))
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        mask = np.zeros(grass.shape, np.uint8)
        if contours:
            largest = max(contours, key=cv2.contourArea)
            cv2.drawContours(mask, [cv2.convexHull(largest)], -1, 255, cv2.FILLED)
        h, w = mask.shape
        for x1, y1, x2, y2 in boxes:  # moving players are not part of the static scene
            pad = 0.25 * (x2 - x1) + 4
            cv2.rectangle(mask, (int(x1 - pad), int(y1 - pad)), (int(x2 + pad), int(y2 + pad)), 0, -1)
        return mask

    def update(self, frame: np.ndarray, boxes=()) -> MotionStep:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mask = self.feature_mask(frame, boxes)
        if self._prev is None:
            self._prev, self._prev_mask = gray, mask
            return MotionStep(self._H.copy(), "reference", 0)
        step = self._estimate(self._prev, gray, self._prev_mask)
        self._prev, self._prev_mask = gray, mask
        if step is None:
            return MotionStep(self._H.copy(), "lost", 0)
        M_cur_prev, inliers = step
        # ref <- cur = (ref <- prev) @ (prev <- cur)
        self._H = self._H @ np.linalg.inv(M_cur_prev)
        self._H /= self._H[2, 2]
        return MotionStep(self._H.copy(), "tracked", inliers)

    @staticmethod
    def _estimate(prev: np.ndarray, cur: np.ndarray, mask: np.ndarray):
        pts = cv2.goodFeaturesToTrack(prev, maxCorners=800, qualityLevel=0.01, minDistance=7, mask=mask, blockSize=7)
        if pts is None or len(pts) < MIN_INLIERS:
            return None
        nxt, st, _ = cv2.calcOpticalFlowPyrLK(prev, cur, pts, None, **_LK)
        back, st2, _ = cv2.calcOpticalFlowPyrLK(cur, prev, nxt, None, **_LK)
        fb = np.linalg.norm(pts - back, axis=2).reshape(-1)
        good = (st.reshape(-1) == 1) & (st2.reshape(-1) == 1) & (fb < 1.0)
        if int(good.sum()) < MIN_INLIERS:
            return None
        src, dst = pts[good].reshape(-1, 2), nxt[good].reshape(-1, 2)
        M, inl = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=1.5, maxIters=2000, confidence=0.995)
        if M is None or inl is None or int(inl.sum()) < MIN_INLIERS:
            return None
        scale = float(np.hypot(M[0, 0], M[1, 0]))
        if not 0.8 <= scale <= 1.25:  # implausible zoom between samples: treat as lost
            return None
        return _to3(M), int(inl.sum())
