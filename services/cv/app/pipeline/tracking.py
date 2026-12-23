"""Shot-local multi-object tracking.

A compact re-implementation of the ByteTrack association strategy
(Zhang et al., 2022; reference code MIT-licensed) - written from the paper,
not copied:

1. Predict every track with a constant-velocity Kalman filter (cv2.KalmanFilter),
   then move the prediction with the camera when the caller says how the picture
   shifted (camera_motion.PictureShift). Without this a fast pan carries every
   player away from their prediction, often onto a team-mate.
2. Match high-confidence detections to tracks with the Hungarian algorithm on
   a buffered-IoU cost (boxes enlarged so sparse 5 FPS sampling still overlaps).
   If the camera moved, tracks still unmatched are tried once more, more strictly,
   where they would be had it not: players who run along with a pan stay put in
   the picture.
3. Match leftover tracks to low-confidence detections (recovers occluded players).
4. Rejoin: before starting a new track, try to hand each unmatched
   high-confidence detection back to a track of the same shot that lost its
   player in the last ~1.6 s (still lost, or already closed). This uses only
   where the player was last seen, their recent motion and box size, plus an
   optional compatibility check from the caller (the runner compares kit
   colour). It fixes the main cause of broken tracks: after a player is hidden
   or crosses another for a moment, the Kalman prediction drifts away and the
   IoU match in steps 2-3 fails. No appearance model or identity is used.
5. Start tracks from the detections still unmatched; close tracks lost for too
   long.

Tracks are reset at every confirmed camera cut. Track IDs are local to a shot
and are NOT player identities.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

from .detection import Detection, footpoint_of


@dataclass
class TrackerConfig:
    high_threshold: float = 0.55
    low_threshold: float = 0.35
    new_track_threshold: float = 0.55
    match_cost_max: float = 0.8  # 1 - buffered IoU
    low_match_cost_max: float = 0.6
    buffer_scale: float = 0.6  # each side enlarged by this fraction of box size
    max_lost_frames: int = 5
    # Rejoining a lost track (step 4). Distances are in multiples of the box height.
    rejoin_enabled: bool = True
    rejoin_max_gap_seconds: float = 1.6
    rejoin_base_distance: float = 0.6  # allowed at a zero-second gap
    rejoin_distance_per_second: float = 0.8  # extra allowance per second of gap
    rejoin_max_distance: float = 1.5
    rejoin_max_height_ratio: float = 1.4  # box heights within this factor of each other
    rejoin_motion_horizon_seconds: float = 0.6  # extrapolate recent motion at most this far


@dataclass
class Observation:
    timestamp_seconds: float
    bbox_xyxy: tuple[float, float, float, float]
    confidence: float
    sample_index: int

    @property
    def footpoint(self) -> tuple[float, float]:
        return footpoint_of(self.bbox_xyxy)


def _make_kalman(box: tuple[float, float, float, float]) -> cv2.KalmanFilter:
    kf = cv2.KalmanFilter(8, 4)
    kf.transitionMatrix = np.eye(8, dtype=np.float32)
    for i in range(4):
        kf.transitionMatrix[i, i + 4] = 1.0
    kf.measurementMatrix = np.eye(4, 8, dtype=np.float32)
    kf.processNoiseCov = np.diag([1, 1, 1, 1, 0.5, 0.5, 0.1, 0.1]).astype(np.float32)
    kf.measurementNoiseCov = np.diag([2, 2, 4, 4]).astype(np.float32)
    kf.errorCovPost = np.diag([10, 10, 10, 10, 100, 100, 100, 100]).astype(np.float32)
    kf.statePost = np.array([*_to_cxcywh(box), 0, 0, 0, 0], dtype=np.float32).reshape(8, 1)
    return kf


def _to_cxcywh(b):
    x1, y1, x2, y2 = b
    return ((x1 + x2) / 2, (y1 + y2) / 2, max(1.0, x2 - x1), max(1.0, y2 - y1))


def _to_xyxy(c):
    cx, cy, w, h = c
    w, h = max(1.0, w), max(1.0, h)
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def buffered_iou_matrix(a: list[tuple], b: list[tuple], scale: float) -> np.ndarray:
    if not a or not b:
        return np.zeros((len(a), len(b)), dtype=np.float32)

    def buf(box):
        x1, y1, x2, y2 = box
        dw, dh = (x2 - x1) * scale, (y2 - y1) * scale
        return np.array([x1 - dw, y1 - dh, x2 + dw, y2 + dh], dtype=np.float32)

    A = np.stack([buf(x) for x in a])
    B = np.stack([buf(x) for x in b])
    ix1 = np.maximum(A[:, None, 0], B[None, :, 0])
    iy1 = np.maximum(A[:, None, 1], B[None, :, 1])
    ix2 = np.minimum(A[:, None, 2], B[None, :, 2])
    iy2 = np.minimum(A[:, None, 3], B[None, :, 3])
    inter = np.clip(ix2 - ix1, 0, None) * np.clip(iy2 - iy1, 0, None)
    area_a = (A[:, 2] - A[:, 0]) * (A[:, 3] - A[:, 1])
    area_b = (B[:, 2] - B[:, 0]) * (B[:, 3] - B[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    return np.where(union > 0, inter / union, 0.0).astype(np.float32)


@dataclass(eq=False)  # tracks are compared by identity
class Track:
    local_id: int
    shot_id: str
    kf: cv2.KalmanFilter
    observations: list[Observation] = field(default_factory=list)
    lost_frames: int = 0
    predicted_box: tuple[float, float, float, float] | None = None
    unmoved_box: tuple[float, float, float, float] | None = None  # the prediction before the camera's movement is added

    rejoins: int = 0
    rejoined_at: list[int] = field(default_factory=list)  # observation indices where a rejoin happened
    # Pieces of a track split at a kit-colour change (pipeline/kit_changes.py): the first keeps the ID,
    # later ones get "b", "c"... so they still match the number shown in the live preview video.
    suffix: str = ""
    split_from: str | None = None

    @property
    def track_id(self) -> str:
        return f"{self.shot_id}_track_{self.local_id:02d}{self.suffix}"

    # The last few footpoints as (time, x, y, box height), kept in the coordinates of the picture now showing.
    recent: list[tuple[float, float, float, float]] = field(default_factory=list)

    def last_motion(self) -> tuple[float, float]:
        """Footpoint velocity in px/s over the last few observations, camera movement removed (0 when unknown)."""
        if len(self.recent) < 2 or self.recent[-1][0] <= self.recent[0][0]:
            return 0.0, 0.0
        (t0, x0, y0, _), (t1, x1, y1, _) = self.recent[0], self.recent[-1]
        return (x1 - x0) / (t1 - t0), (y1 - y0) / (t1 - t0)

    def move_with_camera(self, camera: np.ndarray) -> None:
        """Carry the prediction and the last known places along with the picture (2x3 map, previous -> now)."""
        turn, size = camera[:, :2], float(np.hypot(camera[0, 0], camera[1, 0]))
        s = self.kf.statePost.reshape(-1).astype(np.float64)
        s[:2] = turn @ s[:2] + camera[:, 2]
        s[4:6] = turn @ s[4:6]
        s[[2, 3, 6, 7]] *= size
        self.kf.statePre = s.astype(np.float32).reshape(8, 1)
        self.kf.statePost = s.astype(np.float32).reshape(8, 1)
        self.predicted_box = _to_xyxy(s[:4])
        self.recent = [(t, *(turn @ (x, y) + camera[:, 2]), h * size) for t, x, y, h in self.recent]

    def predict(self) -> tuple[float, float, float, float]:
        state = self.kf.predict().reshape(-1)
        self.predicted_box = self.unmoved_box = _to_xyxy(state[:4])
        return self.predicted_box

    def run_with_camera(self, det: Detection) -> None:
        """Restart the motion model on a player found where the picture had them: they run as fast as the camera pans."""
        was, now = _to_cxcywh(self.predicted_box), _to_cxcywh(det.bbox_xyxy)
        speed = self.kf.statePost.reshape(-1)[4:6] + np.float32([now[0] - was[0], now[1] - was[1]])
        self.kf = _make_kalman(det.bbox_xyxy)
        state = self.kf.statePost.copy()
        state[4:6, 0] = speed
        self.kf.statePost = state

    def update(self, det: Detection, timestamp: float, sample_index: int, correct: bool = True) -> None:
        # A brand-new track has no prior prediction (statePre/errorCovPre are
        # zero), so correcting would wipe the state seeded in _make_kalman.
        if correct:
            self.kf.correct(np.array(_to_cxcywh(det.bbox_xyxy), dtype=np.float32).reshape(4, 1))
        self.observations.append(
            Observation(timestamp, tuple(round(v, 1) for v in det.bbox_xyxy), det.confidence, sample_index)
        )
        x1, y1, x2, y2 = det.bbox_xyxy
        self.recent = [*self.recent[-2:], (timestamp, *footpoint_of(det.bbox_xyxy), y2 - y1)]
        self.lost_frames = 0


Compatible = Callable[[Track, Detection], bool]


def rejoin_cost(track: Track, det: Detection, timestamp: float, cfg: TrackerConfig) -> float | None:
    """Footpoint distance (in box heights) from where the track's player should be now, or None if out of range."""
    if not track.recent:
        return None
    seen, fx, fy, height = track.recent[-1]
    gap = timestamp - seen
    if gap <= 0 or gap > cfg.rejoin_max_gap_seconds + 1e-6:
        return None
    h_last = max(1.0, height)
    h_det = max(1.0, det.bbox_xyxy[3] - det.bbox_xyxy[1])
    if max(h_last, h_det) / min(h_last, h_det) > cfg.rejoin_max_height_ratio:
        return None
    vx, vy = track.last_motion()
    horizon = min(gap, cfg.rejoin_motion_horizon_seconds)
    px, py = fx + vx * horizon, fy + vy * horizon
    dx, dy = footpoint_of(det.bbox_xyxy)
    dist = float(np.hypot(dx - px, dy - py)) / ((h_last + h_det) / 2)
    allowed = min(cfg.rejoin_max_distance, cfg.rejoin_base_distance + cfg.rejoin_distance_per_second * gap)
    return dist if dist <= allowed else None


class ShotLocalTracker:
    def __init__(self, config: TrackerConfig | None = None):
        self.config = config or TrackerConfig()
        self.shot_id = "shot_000"
        self.active: list[Track] = []
        self.finished: list[Track] = []
        self.recently_closed: list[Track] = []  # closed tracks of the current shot that may still be rejoined
        self._next_id = 1
        self.rejoin_count = 0

    def reset(self, shot_id: str) -> None:
        """Close every track (camera cut) and start a fresh ID space for the new shot."""
        self.finished.extend(self.active)
        self.active = []
        self.recently_closed = []  # never rejoin across a camera cut
        self._next_id = 1
        self.shot_id = shot_id

    def _assign(self, tracks: list[Track], dets: list[Detection], max_cost: float, unmoved: bool = False):
        if not tracks or not dets:
            return [], list(range(len(tracks))), list(range(len(dets)))
        boxes = [t.unmoved_box if unmoved else t.predicted_box for t in tracks]
        cost = 1.0 - buffered_iou_matrix(boxes, [d.bbox_xyxy for d in dets], self.config.buffer_scale)
        rows, cols = linear_sum_assignment(cost)
        matches, ut, ud = [], set(range(len(tracks))), set(range(len(dets)))
        for r, c in zip(rows, cols):
            if cost[r, c] <= max_cost:
                matches.append((r, c))
                ut.discard(r)
                ud.discard(c)
        return matches, sorted(ut), sorted(ud)

    def _rejoin(self, dets: list[Detection], timestamp: float, sample_index: int, compatible: Compatible | None) -> list[int]:
        """Hand unmatched detections back to recently lost tracks of this shot. Returns indices still unmatched."""
        cfg = self.config
        self.recently_closed = [
            t for t in self.recently_closed
            if timestamp - t.observations[-1].timestamp_seconds <= cfg.rejoin_max_gap_seconds + 1e-6
        ]
        candidates = [t for t in self.active if t.lost_frames > 0] + self.recently_closed
        if not dets or not candidates:
            return list(range(len(dets)))
        big = 1e6
        cost = np.full((len(candidates), len(dets)), big, dtype=np.float64)
        for i, t in enumerate(candidates):
            for j, d in enumerate(dets):
                c = rejoin_cost(t, d, timestamp, cfg)
                if c is not None and (compatible is None or compatible(t, d)):
                    cost[i, j] = c
        rows, cols = linear_sum_assignment(cost)
        used: set[int] = set()
        for r, c in zip(rows, cols):
            if cost[r, c] >= big:
                continue
            t, d = candidates[r], dets[c]
            # Restart the motion model at the new position: the old prediction is what drifted.
            t.kf = _make_kalman(d.bbox_xyxy)
            t.predicted_box = d.bbox_xyxy
            t.update(d, timestamp, sample_index, correct=False)
            t.rejoins += 1
            t.rejoined_at.append(len(t.observations) - 1)
            self.rejoin_count += 1
            if t in self.recently_closed:
                self.recently_closed.remove(t)
                self.finished.remove(t)
                self.active.append(t)
            used.add(c)
        return [j for j in range(len(dets)) if j not in used]

    def update(self, detections: list[Detection], timestamp: float, sample_index: int,
               compatible: Compatible | None = None, camera: np.ndarray | None = None) -> list[Track]:
        """Advance one sampled frame.

        `compatible(track, det)` may veto a rejoin (e.g. different kit colour). `camera` is the 2x3 map from the
        previous picture to this one, or None when it isn't known: tracks then stay where the picture was.
        """
        cfg = self.config
        for t in self.active:
            t.predict()
        if camera is not None:
            for t in self.active + self.recently_closed:
                t.move_with_camera(camera)
        high = [d for d in detections if d.confidence >= cfg.high_threshold]
        low = [d for d in detections if cfg.low_threshold <= d.confidence < cfg.high_threshold]

        matches, unmatched_t, unmatched_hd = self._assign(self.active, high, cfg.match_cost_max)
        for ti, di in matches:
            self.active[ti].update(high[di], timestamp, sample_index)
        if camera is not None:
            along, _, _ = self._assign([self.active[i] for i in unmatched_t], [high[i] for i in unmatched_hd],
                                       cfg.low_match_cost_max, unmoved=True)
            pairs = [(unmatched_t[a], unmatched_hd[b]) for a, b in along]
            for ti, di in pairs:
                self.active[ti].run_with_camera(high[di])
                self.active[ti].update(high[di], timestamp, sample_index, correct=False)
            unmatched_t = [i for i in unmatched_t if i not in {t for t, _ in pairs}]
            unmatched_hd = [i for i in unmatched_hd if i not in {d for _, d in pairs}]

        remaining = [self.active[i] for i in unmatched_t]
        m2, unmatched_t2, _ = self._assign(remaining, low, cfg.low_match_cost_max)
        for ti, di in m2:
            remaining[ti].update(low[di], timestamp, sample_index)
        for i in unmatched_t2:
            remaining[i].lost_frames += 1

        if cfg.rejoin_enabled:
            leftover = [high[i] for i in unmatched_hd]
            unmatched_hd = [unmatched_hd[k] for k in self._rejoin(leftover, timestamp, sample_index, compatible)]

        for di in unmatched_hd:
            d = high[di]
            if d.confidence >= cfg.new_track_threshold:
                t = Track(self._next_id, self.shot_id, _make_kalman(d.bbox_xyxy))
                t.predicted_box = d.bbox_xyxy
                t.update(d, timestamp, sample_index, correct=False)
                self._next_id += 1
                self.active.append(t)

        still = []
        for t in self.active:
            if t.lost_frames > cfg.max_lost_frames:
                self.finished.append(t)
                self.recently_closed.append(t)
            else:
                still.append(t)
        self.active = still
        return [t for t in self.active if t.lost_frames == 0]

    def all_tracks(self) -> list[Track]:
        return self.finished + self.active


def split_track(track: Track, starts: list[int]) -> list[Track]:
    """Cut a finished track into pieces that start at the given observation indices.

    The first piece keeps the track's ID; the others get the suffixes "b", "c"... and record the ID they
    were split from. A piece's rejoin count covers only rejoins inside it.
    """
    cuts = sorted({i for i in starts if 0 < i < len(track.observations)})
    if not cuts:
        return [track]
    bounds = [0, *cuts, len(track.observations)]
    pieces = []
    for n, (a, b) in enumerate(zip(bounds, bounds[1:])):
        rejoined = [i - a for i in track.rejoined_at if a < i < b]
        pieces.append(Track(track.local_id, track.shot_id, track.kf, observations=track.observations[a:b],
                            rejoins=len(rejoined), rejoined_at=rejoined,
                            suffix=track.suffix + ("" if n == 0 else chr(ord("a") + n)),
                            split_from=None if n == 0 else track.track_id))
    return pieces
