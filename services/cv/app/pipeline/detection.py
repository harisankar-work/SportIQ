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


class PitchBlobDetector:
    """Find player-shaped non-grass blobs inside the visible pitch area."""

    name = "opencv-pitch-blob"
    version = "0.1.0"

    def __init__(self, min_area_frac: float = 0.00012, max_area_frac: float = 0.02):
        self.min_area_frac = min_area_frac
        self.max_area_frac = max_area_frac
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
        grass = pitch_mask(frame)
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
