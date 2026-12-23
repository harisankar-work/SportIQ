"""Person/player detectors behind a swappable ``Detector.predict(frame)`` interface.

All detectors here are open source and run on CPU through OpenCV:

* ``YoloxDetector`` (default when its weights are installed) - YOLOX-S, a learned
  person detector (Apache-2.0, trained on COCO), run with OpenCV's DNN module on the
  part of the frame that holds the pitch. Weights come from OpenCV's model zoo via
  scripts/fetch_models.py and are never committed (see MODEL_CARD).
* ``PitchBlobDetector`` (fallback) - classical football-specific detector:
  segment the pitch by colour, then find compact non-grass blobs inside the
  pitch hull with player-like geometry. No model weights; BSD/Apache OpenCV only.
* ``HogPeopleDetector`` - OpenCV's built-in HOG + linear SVM pedestrian detector
  (weights ship inside OpenCV). Better on close/medium shots with large people.
* ``OnnxDetector`` - any YOLO-format ONNX model loaded with ``cv2.dnn``. You
  supply the weights; check their licence before distributing (see MODEL_CARD).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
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
    duller (trees and shadowed foliage are). Pixels much brighter *and* yellower than the grass are not
    grass either: fluorescent yellow shirts (referees, keepers, yellow kits) sit inside the green hue range,
    and treating them as grass cut players down to their shorts and legs. Sunlit grass is brighter but not
    yellower, so half-shadowed pitches are unaffected. Falls back to the broad mask when the bottom of the
    frame is not mostly grass (e.g. a close-up).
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
    value = hsv[..., 2].astype(np.float32)
    # Measured on the three demo clips: yellow-shirt pixels were >= 1.23x the grass brightness and 4-8 hue
    # steps yellower; at most 0.7% of grass pixels are both more than 1.25x brighter and 4 steps yellower.
    yellow_kit = (value > 1.25 * v0) & (hue <= int(h0) - 4)
    keep = ((np.abs(hue - int(h0)) <= hue_tol) & (hsv[..., 1] >= 0.5 * s0) & (value >= 0.6 * v0) & ~yellow_kit
            & (grass > 0))
    return keep.astype(np.uint8) * 255


def contrast_with_surroundings(lab: np.ndarray, box: tuple[int, int, int, int], grass: np.ndarray,
                               distance: float = 25.0, also_unlike: np.ndarray | None = None) -> float:
    """Share of a box's pixels that clearly differ (Lab distance > `distance`) from the grass around it.

    The reference is the median colour of grass pixels in a ring around the box, so mowing stripes and
    worn patches are compared with the grass next to them rather than with the whole pitch. With
    `also_unlike` (a Lab colour), a pixel counts only if it also differs from that colour.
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
    far = np.linalg.norm(px - ref, axis=1) > distance
    if also_unlike is not None:
        far &= np.linalg.norm(px - also_unlike, axis=1) > distance
    return float(far.mean())


class PitchBlobDetector:
    """Find player-shaped non-grass blobs inside the visible pitch area."""

    name = "opencv-pitch-blob"
    # 0.2.0: pitch found from the playing surface's own colour (playing_surface_mask).
    # 0.3.0: blobs that barely differ from the grass around them (mowing stripes, worn patches) are dropped.
    # 0.4.0: players joined to a strip wider than a person (worn run-off, touchline) are split back out,
    #        bright yellow shirts are no longer taken for grass, and boxes far taller than the others in the
    #        frame are dropped.
    version = "0.4.0"

    def __init__(self, min_area_frac: float = 0.00012, max_area_frac: float = 0.02, min_contrast: float = 0.08,
                 split_run_frac: float = 0.022, split_min_contrast: float = 0.18, max_height_ratio: float = 4.5):
        self.min_area_frac = min_area_frac
        self.max_area_frac = max_area_frac
        # Hand check on the NK Nafta clip (docs/EVALUATION.md): grass patches had <= 3% of pixels clearly
        # unlike the surrounding grass; real players, including small and blurred ones, had >= 18%.
        self.min_contrast = min_contrast
        # Splitting merged blobs (see _split_off_people): a person is a vertical run of at least
        # `split_run_frac` of the frame height; a piece split off must also differ from what it was joined to.
        # Hand check on the three demo clips (docs/EVALUATION.md): 30 of 32 split-off pieces were people.
        self.split_run_frac = split_run_frac
        self.split_min_contrast = split_min_contrast
        # A box far taller than the other boxes in the same frame is not one person: advertising boards
        # and photographers inside the pitch outline, goal frames. On the demo clips real single players
        # reached 4.4x the frame's median box height; board boxes were 5.3-9.4x, goal frames 2-9x.
        self.max_height_ratio = max_height_ratio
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
        n, labels, stats, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
        area_total = float(h * w)
        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB).astype(np.float32)
        any_grass = pitch_mask(frame)  # grass of any shade, as the reference around each blob
        dets: list[Detection] = []
        for i in range(1, n):
            x, y, bw, bh, area = (int(v) for v in stats[i])
            det = self._blob(lab, any_grass, x, y, bw, bh, area, area_total)
            if det is not None:
                dets.append(det)
            elif area >= self.min_area_frac * area_total and (area > self.max_area_frac * area_total or bh < 0.9 * bw):
                # Too big or too wide for one person: often players joined by a strip of non-grass.
                dets.extend(self._split_off_people(labels[y:y + bh, x:x + bw] == i, x, y, lab, any_grass, area_total))
        return self._drop_oversized(nms(dets, 0.4))

    def _drop_oversized(self, dets: list[Detection], min_boxes: int = 6) -> list[Detection]:
        """Drop boxes more than `max_height_ratio` times the median box height of the frame."""
        if len(dets) < min_boxes:
            return dets
        median_h = float(np.median([d.bbox_xyxy[3] - d.bbox_xyxy[1] for d in dets]))
        return [d for d in dets if d.bbox_xyxy[3] - d.bbox_xyxy[1] <= self.max_height_ratio * median_h]

    def _blob(self, lab: np.ndarray, any_grass: np.ndarray, x: int, y: int, bw: int, bh: int, area: int,
              area_total: float, also_unlike: np.ndarray | None = None,
              min_contrast: float | None = None) -> Detection | None:
        """The detection for a player-shaped blob, or None."""
        if area < self.min_area_frac * area_total or area > self.max_area_frac * area_total:
            return None
        aspect = bh / float(max(bw, 1))
        if not 0.9 <= aspect <= 4.5:
            return None
        fill = area / float(bw * bh)
        if fill < 0.25:
            return None
        threshold = self.min_contrast if min_contrast is None else min_contrast
        if contrast_with_surroundings(lab, (x, y, bw, bh), any_grass, also_unlike=also_unlike) < threshold:
            return None  # a lighter or darker patch of grass (or of what it was joined to), not a person
        # Geometry-based score in [0,1]: upright, reasonably filled blobs score higher.
        aspect_score = float(np.exp(-((aspect - 2.2) ** 2) / 2.0))
        fill_score = min(1.0, fill / 0.6)
        conf = round(0.35 + 0.6 * aspect_score * fill_score, 4)
        return Detection((float(x), float(y), float(x + bw), float(y + bh)), conf)

    def _split_off_people(self, blob: np.ndarray, x0: int, y0: int, lab: np.ndarray, any_grass: np.ndarray,
                          area_total: float) -> list[Detection]:
        """Split upright people out of a blob that is too wide or too big to be one person.

        Players running along the far touchline stand in the worn run-off behind it, and that strip joins
        them all into one wide blob. A vertical opening keeps only pixels on vertical runs at least as
        long as a small, distant player is tall, which removes strips and arms but not bodies. Each piece
        must still pass the usual player tests, be clearly upright, and differ from the material it was
        joined to as well as from the grass, which rejects pieces of the strip itself, fences and crowd.
        Blobs rejected for being sparse (goal nets) are not split: their pieces are rarely people.
        """
        h = lab.shape[0]
        run = max(7, int(round(self.split_run_frac * h)))
        mask = blob.astype(np.uint8) * 255
        opened = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, run)))
        removed = (mask > 0) & (opened == 0)
        joined_to = None
        if int(removed.sum()) >= 8:
            bh, bw = blob.shape
            joined_to = np.median(lab[y0:y0 + bh, x0:x0 + bw][removed], axis=0)
        n, _, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)
        out: list[Detection] = []
        for j in range(1, n):
            x, y, bw, bh, area = (int(v) for v in stats[j])
            if bh < 1.8 * run or bh < 1.2 * bw:
                continue  # leftover bits of the strip, or a ball: not an upright person
            det = self._blob(lab, any_grass, x0 + x, y0 + y, bw, bh, area, area_total,
                             also_unlike=joined_to, min_contrast=self.split_min_contrast)
            if det is not None:
                out.append(det)
        return out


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


YOLOX_STRIDES = (8, 16, 32)


def yolox_grids(height: int, width: int) -> tuple[np.ndarray, np.ndarray]:
    """Cell offsets and strides for every YOLOX output row, for an input of `height` x `width` pixels."""
    grids, strides = [], []
    for s in YOLOX_STRIDES:
        gh, gw = height // s, width // s
        xv, yv = np.meshgrid(np.arange(gw), np.arange(gh))
        grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
        strides.append(np.full((gh * gw, 1), s))
    return np.concatenate(grids).astype(np.float32), np.concatenate(strides).astype(np.float32)


def decode_yolox(raw: np.ndarray, grids: np.ndarray, strides: np.ndarray, class_index: int = 0,
                 min_score: float = 0.1) -> tuple[np.ndarray, np.ndarray]:
    """YOLOX head output rows [x, y, log w, log h, objectness, class scores...] (objectness and classes
    already through a sigmoid in the exported model) -> boxes (x1, y1, x2, y2) in input pixels and
    scores (objectness x class score), keeping rows scoring at least `min_score`."""
    score = raw[:, 4] * raw[:, 5 + class_index]
    keep = score >= min_score
    rows, g, st = raw[keep], grids[keep], strides[keep]
    xy = (rows[:, :2] + g) * st
    wh = np.exp(np.minimum(rows[:, 2:4], 10.0)) * st
    return np.concatenate([xy - wh / 2, xy + wh / 2], axis=1), score[keep]


class YoloxDetector:
    """YOLOX-S person detector (COCO-trained, Apache-2.0, from OpenCV's model zoo) run with cv2.dnn.

    The visible pitch is found as in PitchBlobDetector. The model runs once on the band of the frame
    from a little above the pitch down to the bottom, scaled by `scale` (sides rounded up to multiples
    of 32 and padded with grey), so distant players keep enough pixels; the whole frame squeezed into
    the model's usual 640 x 640 missed most players in wide shots on the demo clips. People whose feet
    are off the pitch (crowd, benches) are dropped, and with no pitch in view there are no boxes, as
    with the blob detector. Input is BGR, 0-255, as the YOLOX 0.1.1 weights expect.
    """

    name = "opencv-dnn-yolox-s"
    version = "0.1.0"

    def __init__(self, model_path: str | Path, scale: float = 0.75, min_score: float = 0.1, nms_iou: float = 0.5,
                 head_room: float = 0.1, feet_margin_px: int = 7, net=None):
        path = Path(model_path)
        if net is None:  # tests pass a stand-in network
            if not path.is_file():
                raise FileNotFoundError(f"YOLOX weights not found at {path}; run scripts/fetch_models.py")
            net = cv2.dnn.readNetFromONNX(str(path))
        self.net = net
        self.model_file = path.name
        self.scale = scale
        self.min_score = min_score
        self.nms_iou = nms_iou
        self.head_room = head_room  # rows kept above the pitch's top edge, as a fraction of frame height
        self._feet_kernel = np.ones((2 * feet_margin_px + 1, 2 * feet_margin_px + 1), np.uint8)
        self._pitch = PitchBlobDetector()
        self._grids: dict[tuple[int, int], tuple[np.ndarray, np.ndarray]] = {}

    def predict(self, frame: np.ndarray) -> list[Detection]:
        h, w = frame.shape[:2]
        region = self._pitch.pitch_region(playing_surface_mask(frame))
        if region is None:
            return []
        top = max(0, int(np.flatnonzero(region.any(axis=1))[0] - self.head_room * h))
        boxes, scores = self._infer(frame[top:])
        feet_ok = cv2.dilate(region, self._feet_kernel)
        dets: list[Detection] = []
        for (x1, y1, x2, y2), score in zip(boxes, scores):
            x1, x2 = max(0.0, float(x1)), min(float(w), float(x2))
            y1, y2 = max(0.0, float(y1) + top), min(float(h), float(y2) + top)
            if x2 - x1 < 2 or y2 - y1 < 2:
                continue
            if not feet_ok[min(h - 1, int(y2)), min(w - 1, int((x1 + x2) / 2))]:
                continue
            dets.append(Detection((x1, y1, x2, y2), round(float(score), 4)))
        return nms(dets, self.nms_iou)

    def _infer(self, img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        h, w = img.shape[:2]
        rh, rw = max(1, round(h * self.scale)), max(1, round(w * self.scale))
        H, W = 32 * math.ceil(rh / 32), 32 * math.ceil(rw / 32)
        canvas = np.full((H, W, 3), 114, np.uint8)
        canvas[:rh, :rw] = cv2.resize(img, (rw, rh), interpolation=cv2.INTER_AREA if self.scale < 1 else cv2.INTER_LINEAR)
        self.net.setInput(canvas.transpose(2, 0, 1)[None].astype(np.float32))
        raw = self.net.forward()
        raw = raw.reshape(-1, raw.shape[-1])
        if (H, W) not in self._grids:
            self._grids[(H, W)] = yolox_grids(H, W)
        grids, strides = self._grids[(H, W)]
        if raw.shape[0] != grids.shape[0]:
            raise RuntimeError(f"YOLOX output has {raw.shape[0]} rows, expected {grids.shape[0]} for a {W}x{H} input")
        boxes, scores = decode_yolox(raw, grids, strides, 0, self.min_score)
        return boxes / np.array([rw / w, rh / h, rw / w, rh / h], dtype=np.float32), scores


def build_detector(kind: str, onnx_model_path: str | None = None, yolox_model_path: str | None = None,
                   yolox_scale: float = 0.75) -> Detector:
    if kind == "yolox":
        if not yolox_model_path:
            raise ValueError("YOLOX detector requires its weights; run scripts/fetch_models.py")
        return YoloxDetector(yolox_model_path, scale=yolox_scale)
    if kind == "pitch_blob":
        return PitchBlobDetector()
    if kind == "hog":
        return HogPeopleDetector()
    if kind == "onnx":
        if not onnx_model_path:
            raise ValueError("ONNX detector requires a model path")
        return OnnxDetector(onnx_model_path)
    raise ValueError(f"Unknown detector {kind!r}")
