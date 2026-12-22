"""Experimental shirt-number reading, OpenCV only.

How it works
------------
1. Crop the upper-back/chest region of a player box. Crops shorter than
   ``MIN_TORSO_PX`` are reported as ``too_small`` and never guessed.
2. Estimate the kit colour (median Lab of non-grass pixels) and mark pixels that
   differ strongly from it (Otsu on the Lab distance). Shirt numbers contrast
   with the shirt by design.
3. Keep at most two digit-shaped connected components of similar height that
   sit side by side. Anything else (sponsor text, stripes, logos) is rejected.
4. Classify each glyph with ``cv2.ml.KNearest`` on HOG features. The classifier
   is trained at start-up on digits rendered with OpenCV's Hershey fonts plus
   augmentation, and a "not a digit" class (letters, blobs, strokes). No
   external weights or datasets are used, so there is nothing to licence.
5. A track only gets a number when several independent reads agree
   (``aggregate_reads``). Otherwise it is ``ambiguous`` / ``unreadable`` /
   ``too_small`` and the value stays ``None``.

Numbers are shirt numbers, not identities: nothing here maps a number to a name.
Accuracy on real broadcast footage has NOT been evaluated (docs/EVALUATION.md).
"""

from __future__ import annotations

import threading
from collections import Counter, defaultdict
from dataclasses import dataclass

import cv2
import numpy as np

from .shot_detection import pitch_mask

READER_NAME = "sportiq-opencv-digit-knn"
READER_VERSION = "0.2.0"  # 0.2.0: bold/condensed training glyphs; hole count must fit the digit

MIN_TORSO_PX = 24  # crop height in analysis pixels below which numbers are not attempted
MIN_DIGIT_PX = 10  # digit height in analysis pixels below which a glyph is not trusted
MIN_BOX_ASPECT, MAX_BOX_ASPECT = 1.6, 4.5  # player boxes outside this h/w are likely merged players
WORK_H = 72  # crops are rescaled to this height before segmentation
GLYPH = 28
NONE_CLASS = 10
K = 9
MIN_DIGIT_CONFIDENCE = 0.6
MAX_READS_PER_TRACK = 40
# Enclosed holes each digit can have. A glyph whose holes contradict its class is not trusted: blurred
# two-digit numbers merge into a solid blob that the classifier calls "8" but that has no two loops.
# 4 is drawn open or closed. A 6, 8, 9 or 0 whose loops have filled in cannot be told from a blob.
EXPECTED_HOLES = {0: {1}, 1: {0}, 2: {0}, 3: {0}, 4: {0, 1}, 5: {0}, 6: {1}, 7: {0}, 8: {2}, 9: {1}}

_HOG = cv2.HOGDescriptor((GLYPH, GLYPH), (14, 14), (7, 7), (7, 7), 9)
_FONTS = [
    cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_COMPLEX,
    cv2.FONT_HERSHEY_TRIPLEX, cv2.FONT_HERSHEY_PLAIN, cv2.FONT_HERSHEY_COMPLEX_SMALL,
]
# Letters that are not easily confused with digits (no O, I, S, Z, B, G, L, Q, D).
_NON_DIGIT_TEXT = "ACEFHKMNPRTUVWXY"


@dataclass(frozen=True)
class NumberRead:
    status: str  # "read" | "too_small" | "no_digits" | "unreadable"
    value: int | None = None
    confidence: float | None = None


# ---------------------------------------------------------------- glyphs
def normalise_glyph(mask: np.ndarray) -> np.ndarray | None:
    """Binary glyph -> 28x28 uint8, longest side scaled to 20 px, centred."""
    ys, xs = np.nonzero(mask)
    if len(xs) < 4:
        return None
    g = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.uint8) * 255
    h, w = g.shape
    s = 20.0 / max(h, w)
    nh, nw = max(1, int(round(h * s))), max(1, int(round(w * s)))
    g = cv2.resize(g, (nw, nh), interpolation=cv2.INTER_AREA)
    out = np.zeros((GLYPH, GLYPH), np.uint8)
    y0, x0 = (GLYPH - nh) // 2, (GLYPH - nw) // 2
    out[y0:y0 + nh, x0:x0 + nw] = g
    return np.where(out > 100, 255, 0).astype(np.uint8)


def count_holes(mask: np.ndarray, min_area: float = 2.0) -> int:
    """Number of enclosed background regions in a binary glyph."""
    contours, hierarchy = cv2.findContours(np.pad(mask.astype(np.uint8), 2), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return 0
    return sum(1 for i, c in enumerate(contours) if hierarchy[0][i][3] >= 0 and cv2.contourArea(c) >= min_area)


def glyph_features(glyph: np.ndarray) -> np.ndarray:
    return _HOG.compute(glyph).reshape(-1).astype(np.float32)


def _augment_render(text: str, rng: np.random.Generator) -> np.ndarray:
    """Render text small, distort, upscale and binarise: mimics distant shirts.

    Shirt numbers are bold, often condensed block type: on real clips their strokes measured 0.27-0.39
    of the digit height, against at most ~0.17 for the Hershey fonts drawn thin (reader 0.1.0 read a
    bold, narrow "3" as "1"). So strokes go up to ~0.29 of the height, widths are squeezed or
    stretched, and some masks are dilated further.
    """
    font = _FONTS[int(rng.integers(len(_FONTS)))] | (cv2.FONT_ITALIC if rng.random() < 0.15 else 0)
    target_h = float(rng.uniform(10, 30))
    (tw, th), _ = cv2.getTextSize(text, font, 1.0, 1)
    scale = target_h / max(th, 1)
    thick = int(rng.integers(1, max(2, int(target_h / 3.5)) + 1))
    canvas = np.zeros((int(target_h * 2.2) + 8, int(tw * scale * 1.4) + 16 + 2 * thick), np.uint8)
    cv2.putText(canvas, text, (8, int(target_h * 1.6)), font, scale, 255, thick, cv2.LINE_AA)
    squeeze = float(rng.uniform(0.7, 1.15))  # condensed to slightly wide lettering
    canvas = cv2.resize(canvas, (max(8, int(canvas.shape[1] * squeeze)), canvas.shape[0]))
    h, w = canvas.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), float(rng.uniform(-10, 10)), float(rng.uniform(0.9, 1.1)))
    m[0, 1] += float(rng.uniform(-0.15, 0.15))
    canvas = cv2.warpAffine(canvas, m, (w, h))
    if rng.random() < 0.7:
        canvas = cv2.GaussianBlur(canvas, (0, 0), float(rng.uniform(0.3, 1.2)))
    up = float(rng.uniform(1.5, 3.0))
    canvas = cv2.resize(canvas, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
    mask = canvas > int(rng.integers(70, 170))
    r = rng.random()
    if r < 0.2:
        mask = cv2.erode(mask.astype(np.uint8), np.ones((2, 2), np.uint8)).astype(bool)
    elif r < 0.45:
        k = int(rng.integers(2, 4))
        mask = cv2.dilate(mask.astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool)
    return mask


def _random_clutter(rng: np.random.Generator) -> np.ndarray:
    c = np.zeros((48, 48), np.uint8)
    kind = rng.integers(5)
    if kind == 0:
        cv2.ellipse(c, (24, 24), (int(rng.integers(4, 20)), int(rng.integers(4, 20))), float(rng.uniform(0, 180)), 0, 360, 255, -1)
    elif kind == 1:
        x0, y0 = rng.integers(2, 20, 2)
        cv2.rectangle(c, (int(x0), int(y0)), (int(x0 + rng.integers(6, 26)), int(y0 + rng.integers(6, 26))), 255, -1)
    elif kind == 2:
        for _ in range(int(rng.integers(1, 4))):
            p1, p2 = rng.integers(0, 48, 2), rng.integers(0, 48, 2)
            cv2.line(c, (int(p1[0]), int(p1[1])), (int(p2[0]), int(p2[1])), 255, int(rng.integers(2, 7)))
    elif kind == 3:
        noise = (rng.random((48, 48)) > 0.6).astype(np.uint8) * 255
        c = cv2.morphologyEx(noise, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    else:  # half of a digit: partial strokes must not read as a whole digit
        m = _augment_render(str(int(rng.integers(10))), rng).astype(np.uint8) * 255
        hh, ww = m.shape
        m = m[: hh // 2] if rng.random() < 0.5 else m[:, : ww // 2]
        return m > 0
    return c > 0


class DigitClassifier:
    def __init__(self, per_digit: int = 400, per_none: int = 1400, seed: int = 11):
        rng = np.random.default_rng(seed)
        feats, labels = [], []

        def add(mask, label):
            g = normalise_glyph(mask)
            if g is not None:
                feats.append(glyph_features(g))
                labels.append(label)

        for d in range(10):
            for _ in range(per_digit):
                add(_augment_render(str(d), rng), d)
        for i in range(per_none):
            if i % 3 == 0:
                add(_augment_render(_NON_DIGIT_TEXT[int(rng.integers(len(_NON_DIGIT_TEXT)))], rng), NONE_CLASS)
            else:
                add(_random_clutter(rng), NONE_CLASS)
        self.knn = cv2.ml.KNearest_create()
        self.knn.setDefaultK(K)
        self.knn.train(np.stack(feats), cv2.ml.ROW_SAMPLE, np.array(labels, np.int32))
        self.training_samples = len(labels)

    def classify(self, glyph: np.ndarray) -> tuple[int, float]:
        _, res, neigh, _ = self.knn.findNearest(glyph_features(glyph).reshape(1, -1), K)
        label = int(res[0, 0])
        conf = float(np.sum(neigh[0] == label)) / K
        return label, conf


_classifier: DigitClassifier | None = None
_lock = threading.Lock()


def get_classifier() -> DigitClassifier:
    global _classifier
    with _lock:
        if _classifier is None:
            _classifier = DigitClassifier()
        return _classifier


# ---------------------------------------------------------------- reading
def number_crop(frame: np.ndarray, bbox) -> np.ndarray | None:
    x1, y1, x2, y2 = (float(v) for v in bbox)
    bw, bh = x2 - x1, y2 - y1
    h, w = frame.shape[:2]
    cx1, cx2 = int(max(0, x1 + 0.06 * bw)), int(min(w, x2 - 0.06 * bw))
    cy1, cy2 = int(max(0, y1 + 0.19 * bh)), int(min(h, y1 + 0.60 * bh))
    if cx2 - cx1 < 4 or cy2 - cy1 < 4:
        return None
    return frame[cy1:cy2, cx1:cx2]


def _digit_components(mask: np.ndarray) -> list[tuple[int, int, int, int, np.ndarray]] | None:
    """Return up to two digit-shaped components (x, y, w, h, glyph mask), left to right.

    None means the layout is ambiguous (e.g. several glyphs: sponsor text).
    """
    H, W = mask.shape
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    cands = []
    clipped_top = []  # digit-sized shapes cut off by the top of the crop
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if not (0.25 * H <= h <= 0.92 * H) or w < 2:
            continue
        if y <= 0 and x > 0 and x + w < W:
            clipped_top.append((x, w, area))
        if x <= 0 or y <= 0 or x + w >= W or y + h >= H:
            continue  # touches the crop edge: arm, collar, shorts or background
        aspect = h / float(w)
        if not 0.9 <= aspect <= 7.0:
            continue
        if area / float(w * h) < 0.12:
            continue
        cands.append((x, y, w, h, labels[y:y + h, x:x + w] == i))
    if not cands:
        return []
    cands.sort(key=lambda c: -c[3])
    lead = cands[0]
    partners = []
    for c in cands[1:]:
        similar = c[3] >= 0.75 * lead[3]
        overlap = min(lead[1] + lead[3], c[1] + c[3]) - max(lead[1], c[1])
        gap = max(c[0] - (lead[0] + lead[2]), lead[0] - (c[0] + c[2]))
        if similar and overlap >= 0.6 * lead[3] and gap <= 0.6 * lead[3]:
            partners.append(c)
    if len(partners) > 1:
        return None
    chosen = sorted([lead, *partners], key=lambda c: c[0])
    left, right = chosen[0][0], chosen[-1][0] + chosen[-1][2]
    lead_area = int(lead[4].sum())
    for x, w, area in clipped_top:
        if area >= 0.5 * lead_area and min(right, x + w) > max(left, x):
            # The print continues above the crop, so the shape below it is probably the lower part of
            # the shirt or the shorts, not the number (reader 0.1.0 read a clipped "32" as "3").
            return None
    return chosen


def read_number(frame: np.ndarray, bbox, classifier: DigitClassifier | None = None) -> NumberRead:
    crop = number_crop(frame, bbox)
    if crop is None or crop.shape[0] < MIN_TORSO_PX:
        return NumberRead("too_small")
    bw, bh = float(bbox[2]) - float(bbox[0]), float(bbox[3]) - float(bbox[1])
    if not MIN_BOX_ASPECT <= bh / max(bw, 1.0) <= MAX_BOX_ASPECT:
        return NumberRead("unreadable")  # probably two players merged into one box
    s = WORK_H / crop.shape[0]
    crop = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
    grass = pitch_mask(crop) > 0
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).astype(np.float32)
    shirt = lab[~grass]
    if len(shirt) < 0.3 * lab.shape[0] * lab.shape[1]:
        return NumberRead("no_digits")
    kit = np.median(shirt, axis=0)
    dist = np.linalg.norm(lab - kit, axis=2)
    dist[grass] = 0
    d8 = np.clip(dist, 0, 255).astype(np.uint8)
    otsu, _ = cv2.threshold(d8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = d8 > max(45.0, otsu)
    mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)) > 0
    comps = _digit_components(mask)
    if comps is None:
        return NumberRead("unreadable")
    if not comps:
        return NumberRead("no_digits")
    if max(c[3] for c in comps) / s < MIN_DIGIT_PX:
        return NumberRead("too_small")
    # Shirt numbers are printed centred. A lone glyph far off-centre usually means
    # its partner was clipped at the crop edge ("11" -> "1"), so do not guess.
    left = min(c[0] for c in comps)
    right = max(c[0] + c[2] for c in comps)
    centre = (left + right) / 2.0 / mask.shape[1]
    if not 0.3 <= centre <= 0.7:
        return NumberRead("unreadable")
    clf = classifier or get_classifier()
    digits, confs = [], []
    for _, _, _, _, g in comps:
        glyph = normalise_glyph(g)
        if glyph is None:
            return NumberRead("unreadable")
        label, conf = clf.classify(glyph)
        if label == NONE_CLASS or conf < MIN_DIGIT_CONFIDENCE:
            return NumberRead("unreadable")
        if count_holes(g) not in EXPECTED_HOLES[label]:
            return NumberRead("unreadable")  # shape contradicts the digit (e.g. a solid blob read as 8)
        digits.append(label)
        confs.append(conf)
    if len(digits) == 2 and digits[0] == 0:
        return NumberRead("unreadable")
    value = int("".join(map(str, digits)))
    if value == 0:
        return NumberRead("unreadable")
    return NumberRead("read", value, round(min(confs), 3))


# ---------------------------------------------------------------- per track
# Minimum number of frames that must agree on a shirt number. Raised from 3 to 4
# after a hand check on three freely licensed real clips (docs/EVALUATION.md,
# "Real footage spot check"): all 5 wrong reads there had exactly 3 agreeing
# frames, and only 1 of 8 correct reads did. Small sample: a pointer, not proof.
MIN_AGREEING_READS = 4

# A lone "1" is one vertical stroke, and so are arms, goalposts, shirt seams and the edge of a
# torso crop. In a hand check after detector 0.2.0 (docs/EVALUATION.md), 5 of 7 wrong numbers on
# three real clips were a lone 1, each with 4-8 agreeing frames, so agreement cannot rescue it.
# It is reported as unreadable; the cost is that a goalkeeper wearing 1 is never numbered.
UNREPORTABLE_NUMBERS = frozenset({1})


def aggregate_reads(reads: list[NumberRead], min_reads: int = MIN_AGREEING_READS, min_share: float = 0.6) -> dict:
    """Combine per-frame reads of one track. A number is reported only on agreement."""
    attempts = len(reads)
    ok = [r for r in reads if r.status == "read"]
    base = {"value": None, "confidence": None, "reads": len(ok), "attempts": attempts, "candidates": []}
    if attempts == 0:
        return {**base, "status": "not_attempted"}
    counts = Counter(r.value for r in ok)
    base["candidates"] = [{"value": v, "count": c} for v, c in counts.most_common(3)]
    if not ok:
        too_small = sum(r.status == "too_small" for r in reads)
        return {**base, "status": "too_small" if too_small >= 0.5 * attempts else "unreadable"}
    weight: dict[int, float] = defaultdict(float)
    for r in ok:
        weight[r.value] += r.confidence or 0.0
    winner = max(weight, key=lambda v: (weight[v], counts[v]))
    share = weight[winner] / sum(weight.values())
    if winner in UNREPORTABLE_NUMBERS:
        return {**base, "status": "unreadable", "reason": "lone_one_indistinguishable_from_strokes"}
    if counts[winner] >= min_reads and share >= min_share:
        mean_conf = float(np.mean([r.confidence for r in ok if r.value == winner]))
        return {**base, "status": "read", "value": int(winner), "confidence": round(share * mean_conf, 3)}
    if len(counts) > 1 and counts[winner] >= min_reads:
        return {**base, "status": "ambiguous"}
    return {**base, "status": "unreadable"}


def link_numbers(track_rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Group stable tracks that share a kit group and a read shirt number, across shots.

    Tracks whose kit group is unresolved are not linked (two teams can share a
    number). A group is flagged as a conflict when two of its tracks overlap in
    time inside one shot, which a single shirt cannot do.
    """
    groups: dict[tuple[str, int], list[dict]] = defaultdict(list)
    unlinked: list[str] = []
    for t in track_rows:
        jn = t.get("jersey_number") or {}
        if not t.get("stable") or jn.get("status") != "read":
            continue
        if t.get("team_cluster") in ("team_a", "team_b"):
            groups[(t["team_cluster"], jn["value"])].append(t)
        else:
            unlinked.append(t["track_id"])
    out = []
    for (kit, number), ts in sorted(groups.items()):
        spans = [(t["shot_id"], t["observations"][0]["timestamp_seconds"], t["observations"][-1]["timestamp_seconds"]) for t in ts]
        conflict = any(
            a[0] == b[0] and min(a[2], b[2]) > max(a[1], b[1])
            for i, a in enumerate(spans) for b in spans[i + 1:]
        )
        out.append({
            "kit_group": kit,
            "number": number,
            "track_ids": [t["track_id"] for t in ts],
            "shot_ids": sorted({t["shot_id"] for t in ts}),
            "observed_seconds": round(sum(t["observed_duration_seconds"] for t in ts), 2),
            "first_seen_seconds": min(s[1] for s in spans),
            "conflict": conflict,
        })
    return out, unlinked
