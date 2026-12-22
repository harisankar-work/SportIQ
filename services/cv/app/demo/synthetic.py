"""Procedurally generated, rights-cleared football clip with ground truth.

Everything is drawn with OpenCV, so the clip can be redistributed freely and
used for demos, integration tests and the synthetic evaluation report. It is
NOT representative of real broadcast footage; results on it say nothing about
real-world accuracy (see docs/EVALUATION.md).

Structure (default 24 s @ 25 fps, 1280x720):
  shot 1  0-9 s    wide view, slow camera pan, 2 kits + referee
  shot 2  9-12 s   close-up / crowd cutaway (no usable pitch)
  shot 3  12-24 s  wide view from a different camera position
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

W, H, FPS = 1280, 720, 25
KIT_A = (40, 40, 210)  # red shirts (BGR)
KIT_B = (210, 120, 30)  # blue shirts
REF = (20, 20, 20)
SHORTS = {"A": (240, 240, 240), "B": (30, 30, 30), "R": (20, 20, 20)}
SKIN = (120, 160, 205)
GENERATOR_VERSION = "1.0"


@dataclass
class Shot:
    start: float
    end: float
    kind: str  # "wide" | "closeup"
    seed: int
    pan: float  # pixels per second


SHOTS = [Shot(0.0, 9.0, "wide", 1, 18.0), Shot(9.0, 12.0, "closeup", 2, 0.0), Shot(12.0, 24.0, "wide", 3, -12.0)]


def _pitch_background(offset_x: float) -> np.ndarray:
    img = np.zeros((H, W, 3), np.uint8)
    # crowd band
    rng = np.random.default_rng(99)
    crowd = rng.integers(20, 90, (110, W, 3), dtype=np.uint8)
    img[:110] = crowd
    img[100:110] = (60, 60, 60)
    # mown stripes
    stripe_w = 90
    for i in range(-2, W // stripe_w + 3):
        x0 = int(i * stripe_w + offset_x % (2 * stripe_w)) - 2 * stripe_w
        shade = (40, 140, 50) if i % 2 == 0 else (45, 155, 60)
        cv2.rectangle(img, (x0, 110), (x0 + stripe_w, H), shade, -1)
    # markings
    white = (235, 235, 235)
    cx = int(W / 2 + offset_x)
    cv2.line(img, (cx, 120), (cx, H - 10), white, 2, cv2.LINE_AA)
    cv2.ellipse(img, (cx, 420), (150, 90), 0, 0, 360, white, 2, cv2.LINE_AA)
    cv2.line(img, (0, 125), (W, 125), white, 2, cv2.LINE_AA)
    cv2.line(img, (0, H - 15), (W, H - 15), white, 2, cv2.LINE_AA)
    bx = int(offset_x - 380)
    cv2.rectangle(img, (bx, 260), (bx + 180, 580), white, 2, cv2.LINE_AA)
    return img


def _draw_player(img, x, y, kit, team, scale=1.0, phase=0.0):
    """Draw a simple figure whose feet touch (x, y). Returns its bbox."""
    h = int(44 * scale)
    w = int(16 * scale)
    head_r = max(3, int(4 * scale))
    top = y - h
    cv2.circle(img, (int(x), int(top + head_r)), head_r, SKIN, -1, cv2.LINE_AA)
    torso_top = top + 2 * head_r
    torso_bot = torso_top + int(0.42 * h)
    cv2.rectangle(img, (int(x - w / 2), int(torso_top)), (int(x + w / 2), int(torso_bot)), kit, -1)
    shorts_bot = torso_bot + int(0.16 * h)
    cv2.rectangle(img, (int(x - w / 2), int(torso_bot)), (int(x + w / 2), int(shorts_bot)), SHORTS[team], -1)
    stride = math.sin(phase) * w * 0.35
    leg = (25, 25, 25) if team != "B" else (200, 200, 200)
    cv2.line(img, (int(x - w / 4), int(shorts_bot)), (int(x - w / 4 + stride), int(y)), leg, max(2, int(3 * scale)))
    cv2.line(img, (int(x + w / 4), int(shorts_bot)), (int(x + w / 4 - stride), int(y)), leg, max(2, int(3 * scale)))
    return [float(x - w / 2), float(top), float(x + w / 2), float(y)]


def _players_for_shot(seed: int):
    rng = np.random.default_rng(seed)
    players = []
    for team, kit, n in (("A", KIT_A, 9), ("B", KIT_B, 9), ("R", REF, 1)):
        for k in range(n):
            players.append({
                "gt_id": f"s{seed}_{team}{k}",
                "team": team,
                "kit": kit,
                "x0": float(rng.uniform(120, W - 120)),
                "y0": float(rng.uniform(230, H - 40)),
                "vx": float(rng.uniform(-40, 40)),
                "vy": float(rng.uniform(-12, 12)),
                "amp": float(rng.uniform(10, 40)),
                "freq": float(rng.uniform(0.2, 0.6)),
                "phase": float(rng.uniform(0, 6.28)),
            })
    return players


def _closeup_frame(t: float) -> np.ndarray:
    rng = np.random.default_rng(int(t * 10))
    img = cv2.GaussianBlur(rng.integers(30, 120, (H, W, 3), dtype=np.uint8), (0, 0), 6)
    _draw_player(img, W / 2 + 30 * math.sin(t), H - 20, KIT_A, "A", scale=13.0, phase=t * 3)
    cv2.putText(img, "REPLAY", (40, 80), cv2.FONT_HERSHEY_DUPLEX, 2.0, (255, 255, 255), 3, cv2.LINE_AA)
    return img


def render(out_path: Path, duration: float = 24.0) -> dict:
    """Render the clip (VP8 WebM, browser-playable) and return ground truth."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"VP80"), FPS, (W, H))
    if not writer.isOpened():
        raise RuntimeError("OpenCV could not open a VP8 writer")
    gt_frames = []
    shot_players = {s.seed: _players_for_shot(s.seed) for s in SHOTS if s.kind == "wide"}
    n_frames = int(duration * FPS)
    for i in range(n_frames):
        t = i / FPS
        shot = next(s for s in SHOTS if s.start <= t < s.end) if t < SHOTS[-1].end else SHOTS[-1]
        lt = t - shot.start
        boxes = []
        if shot.kind == "closeup":
            img = _closeup_frame(t)
        else:
            offset = shot.pan * lt + (0 if shot.seed == 1 else 260)
            img = _pitch_background(offset)
            for p in shot_players[shot.seed]:
                x = p["x0"] + p["vx"] * lt + p["amp"] * math.sin(p["freq"] * lt * 6.28 + p["phase"]) + shot.pan * lt * 0.3
                y = p["y0"] + p["vy"] * lt
                x = min(max(x, 30), W - 30)
                y = min(max(y, 200), H - 25)
                scale = 0.75 + 0.5 * (y - 200) / (H - 200)  # perspective: nearer = larger
                bb = _draw_player(img, x, y, p["kit"], p["team"], scale=scale, phase=lt * 8 + p["phase"])
                boxes.append({"gt_id": p["gt_id"], "team": p["team"], "bbox_xyxy": [round(v, 1) for v in bb]})
        writer.write(img)
        gt_frames.append({"frame": i, "timestamp_seconds": round(t, 4), "shot": SHOTS.index(shot) + 1, "boxes": boxes})
    writer.release()
    return {
        "generator_version": GENERATOR_VERSION,
        "width": W, "height": H, "fps": FPS, "duration_seconds": duration,
        "cuts_seconds": [s.start for s in SHOTS[1:]],
        "shots": [{"start": s.start, "end": s.end, "kind": s.kind} for s in SHOTS],
        "frames": gt_frames,
    }


def ensure_demo_clip(directory: Path) -> Path:
    directory = Path(directory)
    clip = directory / f"sportiq_synthetic_demo_v{GENERATOR_VERSION}.webm"
    gt = directory / f"sportiq_synthetic_demo_v{GENERATOR_VERSION}.groundtruth.json"
    if not clip.exists() or not gt.exists():
        truth = render(clip)
        gt.write_text(json.dumps(truth), encoding="utf-8")
    return clip
