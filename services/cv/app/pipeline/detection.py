"""Person/player detectors behind a swappable ``Detector.predict(frame)`` interface.

All detectors here are open source and run on CPU through OpenCV:

* ``PitchBlobDetector`` (default) - classical football-specific detector:
  segment the pitch by colour, then find compact non-grass blobs inside the
  pitch hull with player-like geometry. No model weights; BSD/Apache OpenCV only.
* ``HogPeopleDetector`` - OpenCV's built-in HOG + linear SVM pedestrian detector
  (weights ship inside OpenCV). Better on close/medium shots with large people.
* ``OnnxDetector`` - any YOLO-format ONNX model loaded with ``cv2.dnn``. You
  supply the weights; check their licence before distributing (see MODEL_CARD).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import cv2
import numpy as np

from .shot_detection import pitch_mask


@dataclass
class Detection:
    bbox_xyxy: tuple[float, float, float, float]
    confidence: float
    label: str = "person"

    @property
    def footpoint(self) -> tuple[float, float]:
        return footpoint_of(self.bbox_xyxy)

    @property
    def area(self) -> float:
        x1, y1, x2, y2 = self.bbox_xyxy
        return max(0.0, x2 - x1) * max(0.0, y2 - y1)


def footpoint_of(bbox: tuple[float, float, float, float]) -> tuple[float, float]:
    """Bottom-centre of a box: where the player touches the ground."""
    x1, _, x2, y2 = bbox
    return ((x1 + x2) / 2.0, y2)


class Detector(Protocol):
    name: str
    version: str

    def predict(self, frame: np.ndarray) -> list[Detection]: ...


def nms(dets: list[Detection], iou_threshold: float = 0.5) -> list[Detection]:
    if not dets:
        return []
    boxes = [[d.bbox_xyxy[0], d.bbox_xyxy[1], d.bbox_xyxy[2] - d.bbox_xyxy[0], d.bbox_xyxy[3] - d.bbox_xyxy[1]] for d in dets]
    scores = [float(d.confidence) for d in dets]
    keep = cv2.dnn.NMSBoxes(boxes, scores, 0.0, iou_threshold)
    keep = np.array(keep).reshape(-1).tolist() if len(keep) else []
    return [dets[i] for i in keep]


def filter_detections(dets: list[Detection], min_confidence: float, min_area: float) -> list[Detection]:
    return [d for d in dets if d.confidence >= min_confidence and d.area >= min_area]


def playing_surface_mask(frame: np.ndarray, band_from: float = 0.6, hue_tol: int = 12) -> np.ndarray:
    """Grass pixels that match the colour of the pitch itself, not every green thing in the frame.

    The broad green mask also catches trees, hedges and grass banks behind the pitch; joined to the pitch
    they put non-grass gaps (sky, branches) inside the pitch outline, which became false players. The
    pitch is almost always what fills the bottom of a broadcast or raised-camera frame, so its median
    colour there is the reference: keep green pixels within `hue_tol` of that hue and not much darker or
    duller (trees and shadowed foliage are). Falls back to the broad mask when the bottom of the frame is
    not mostly grass (e.g. a close-up).
    """
    grass = pitch_mask(frame)
    h = frame.shape[0]
    y0 = int(h * band_from)
    band = grass[y0:] > 0
    if band.size == 0 or band.mean() < 0.3:
        return grass
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    h0, s0, v0 = np.median(hsv[y0:][band], axis=0)
    hue = hsv[..., 0].astype(np.int16)
    keep = (np.abs(hue - int(h0)) <= hue_tol) & (hsv[..., 1] >= 0.5 * s0) & (hsv[..., 2] >= 0.6 * v0) & (grass > 0)
    return keep.astype(np.uint8) * 255


def contrast_with_surroundings(lab: np.ndarray, box: tuple[int, int, int, int], grass: np.ndarray,
                               distance: float = 25.0) -> float:
    """Share of a box's pixels that clearly differ (Lab distance > `distance`) from the grass around it.

    The reference is the median colour of grass pixels in a ring around the box, so mowing stripes and
    worn patches are compared with the grass next to them rather than with the whole pitch.
    """
    x, y, bw, bh = box
    h, w = grass.shape
    m = max(bw, bh) // 2 + 2
    X1, Y1, X2, Y2 = max(0, x - m), max(0, y - m), min(w, x + bw + m), min(h, y + bh + m)
    ring = grass[Y1:Y2, X1:X2] > 0
    ring[y - Y1:y - Y1 + bh, x - X1:x - X1 + bw] = False
    if int(ring.sum()) < 8:
        return 1.0  # no grass around it to compare with: do not reject on this test
    ref = np.median(lab[Y1:Y2, X1:X2][ring], axis=0)
    px = lab[y:y + bh, x:x + bw].reshape(-1, 3)
    return float((np.linalg.norm(px - ref, axis=1) > distance).mean())


class PitchBlobDetector:
    """Find player-shaped non-grass blobs inside the visible pitch area."""

    name = "opencv-pitch-blob"
    # 0.2.0: pitch found from the playing surface's own colour (playing_surface_mask).
    # 0.3.0: blobs that barely differ from the grass around them (mowing stripes, worn patches) are dropped.
    version = "0.3.0"

    def __init__(self, min_area_frac: float = 0.00012, max_area_frac: float = 0.02, min_contrast: float = 0.08):
        self.min_area_frac = min_area_frac
        self.max_area_frac = max_area_frac
        # Hand check on the NK Nafta clip (docs/EVALUATION.md): grass patches had <= 3% of pixels clearly
        # unlike the surrounding grass; real players, including small and blurred ones, had >= 18%.
        self.min_contrast = min_contrast
        self._k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        self._k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 7))

    def pitch_region(self, grass: np.ndarray) -> np.ndarray | None:
        h, w = grass.shape
        closed = cv2.morphologyEx(grass, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (25, 25)))
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None
        largest = max(contours, key=cv2.contourArea)
        if cv2.contourArea(largest) < 0.15 * h * w:
            return None  # not enough pitch visible: likely a close-up or crowd shot
        region = np.zeros_like(grass)
        cv2.drawContours(region, [cv2.convexHull(largest)], -1, 255, thickness=cv2.FILLED)
        return region

    def predict(self, frame: np.ndarray) -> list[Detection]:
        h, w = frame.shape[:2]
        grass = playing_surface_mask(frame)
        region = self.pitch_region(grass)
        if region is None:
            return []
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        # Pitch markings are bright and unsaturated: exclude them from candidates.
        lines = cv2.inRange(hsv, np.array([0, 0, 170], np.uint8), np.array([180, 45, 255], np.uint8))
        lines = cv2.morphologyEx(lines, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 1)))
        cand = cv2.bitwise_and(cv2.bitwise_not(grass), region)
        thin_lines = cv2.subtract(lines, cv2.erode(lines, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))))
        cand = cv2.subtract(cand, thin_lines)
        cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, self._k3)
        cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, self._k_close)
        n, _, stats, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
        area_total = float(h * w)
        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB).astype(np.float32)
        any_grass = pitch_mask(frame)  # grass of any shade, as the reference around each blob
        dets: list[Detection] = []
        for i in range(1, n):
            x, y, bw, bh, area = stats[i]
            if area < self.min_area_frac * area_total or area > self.max_area_frac * area_total:
                continue
            aspect = bh / float(max(bw, 1))
            if not 0.9 <= aspect <= 4.5:
                continue
            fill = area / float(bw * bh)
            if fill < 0.25:
                continue
            if contrast_with_surroundings(lab, (int(x), int(y), int(bw), int(bh)), any_grass) < self.min_contrast:
                continue  # a lighter or darker patch of grass, not a person
            # Geometry-based score in [0,1]: upright, reasonably filled blobs score higher.
            aspect_score = float(np.exp(-((aspect - 2.2) ** 2) / 2.0))
            fill_score = min(1.0, fill / 0.6)
            conf = round(0.35 + 0.6 * aspect_score * fill_score, 4)
            dets.append(Detection((float(x), float(y), float(x + bw), float(y + bh)), conf))
        return nms(dets, 0.4)


class HogPeopleDetector:
    """OpenCV's default HOG people detector (Dalal-Triggs). Weights ship with OpenCV."""

    name = "opencv-hog-people"
    version = cv2.__version__

    def __init__(self, upscale_small_frames: bool = True):
        self.hog = cv2.HOGDescriptor()
        self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
        self.upscale = upscale_small_frames

    def predict(self, frame: np.ndarray) -> list[Detection]:
        scale = 1.0
        img = frame
        if self.upscale and frame.shape[1] < 960:
            scale = 960.0 / frame.shape[1]
            img = cv2.resize(frame, None, fx=scale, fy=scale)
        rects, weights = self.hog.detectMultiScale(img, winStride=(8, 8), padding=(8, 8), scale=1.05)
        dets = []
        for (x, y, bw, bh), wgt in zip(rects, np.array(weights).reshape(-1)):
            conf = float(1.0 / (1.0 + np.exp(-float(wgt))))  # squash SVM margin to (0,1)
            dets.append(Detection((x / scale, y / scale, (x + bw) / scale, (y + bh) / scale), round(conf, 4)))
        return nms(dets, 0.45)


class OnnxDetector:
    """YOLO-format ONNX model via cv2.dnn (output [1, 4+num_classes, N]). Person = class 0."""

    name = "opencv-dnn-onnx"

    def __init__(self, model_path: str, input_size: int = 640, person_class: int = 0):
        self.net = cv2.dnn.readNetFromONNX(model_path)
        self.input_size = input_size
        self.person_class = person_class
        self.version = model_path.replace("\\", "/").rsplit("/", 1)[-1]

    def predict(self, frame: np.ndarray) -> list[Detection]:
        h, w = frame.shape[:2]
        side = max(h, w)
        padded = np.zeros((side, side, 3), dtype=np.uint8)
        padded[:h, :w] = frame
        blob = cv2.dnn.blobFromImage(padded, 1 / 255.0, (self.input_size, self.input_size), swapRB=True)
        self.net.setInput(blob)
        out = np.squeeze(self.net.forward())
        if out.ndim != 2:
            return []
        if out.shape[0] < out.shape[1]:
            out = out.T
        factor = side / float(self.input_size)
        dets = []
        for row in out:
            scores = row[4:]
            if scores.size == 0 or int(np.argmax(scores)) != self.person_class:
                continue
            conf = float(scores[self.person_class])
            if conf < 0.1:
                continue
            cx, cy, bw, bh = (float(v) * factor for v in row[:4])
            dets.append(Detection((cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2), round(conf, 4)))
        return nms(dets, 0.5)


def build_detector(kind: str, onnx_model_path: str | None = None) -> Detector:
    if kind == "pitch_blob":
        return PitchBlobDetector()
    if kind == "hog":
        return HogPeopleDetector()
    if kind == "onnx":
        if not onnx_model_path:
            raise ValueError("ONNX detector requires a model path")
        return OnnxDetector(onnx_model_path)
    raise ValueError(f"Unknown detector {kind!r}")
