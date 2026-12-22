"""Procedurally generated, rights-cleared football clip with ground truth.

Everything is drawn with OpenCV, so the clip can be redistributed freely and
used for demos, integration tests and the synthetic evaluation report. It is
NOT representative of real broadcast footage; results on it say nothing about
real-world accuracy (see docs/EVALUATION.md).

Geometry: a regulation 105 x 68 m pitch is rendered top-down and warped into
each frame through a known perspective homography, so camera pans and zooms
are physically consistent and every player has a true pitch position.

Structure (default 40 s @ 25 fps, 1280x720):
  shot 1  0-9 s    wide camera, team A builds an attack, camera pans right
  shot 2  9-12 s   replay cutaway (no usable pitch)
  shot 3  12-24 s  wide camera, team B presses high, camera pans left
  shot 4  24-26 s  replay cutaway
  shot 5  26-32 s  closer camera on midfield: numbers are readable
  shot 6  32-34 s  replay cutaway
  shot 7  34-40 s  closer camera again; some of the same numbers reappear

Every outfield player wears a shirt number (white digits). In the wide shots
the digits are only a few pixels tall, so a correct reader must abstain there.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

W, H, FPS = 1280, 720, 25
L, WD = 105.0, 68.0
KIT_A = (40, 40, 210)  # red shirts (BGR)
KIT_B = (210, 120, 30)  # blue shirts
GK_A = (0, 190, 250)  # amber
GK_B = (170, 60, 170)  # purple
REF = (20, 20, 20)
SHORTS = {"A": (240, 240, 240), "B": (30, 30, 30), "R": (20, 20, 20)}
SKIN = (120, 160, 205)
GENERATOR_VERSION = "2.0"

# 4-3-3 for A (attacking towards x = 105) and 4-4-2 for B, in metres.
FORMATION_A = [(5, 34), (22, 9), (19, 26), (19, 42), (22, 59), (36, 20), (33, 34), (36, 48), (49, 12), (51, 34), (49, 56)]
FORMATION_B = [(100, 34), (86, 11), (88, 27), (88, 41), (86, 57), (73, 9), (71, 26), (71, 42), (73, 59), (60, 27), (60, 41)]
SQUAD = {"A": [1, 2, 5, 4, 14, 8, 10, 6, 7, 9, 11], "B": [1, 2, 3, 13, 21, 17, 6, 23, 19, 22, 27]}
MEDIUM_LINEUPS = {5: {"A": [7, 10, 4, 9], "B": [6, 17, 23, 3]}, 7: {"A": [10, 8, 7, 11], "B": [17, 21, 6, 13]}}

# Pitch landmarks (metres) used for calibration; y = 0 is the far touchline.
LANDMARKS = {
    "centre_spot": (52.5, 34.0),
    "centre_circle_far": (52.5, 24.85),
    "centre_circle_near": (52.5, 43.15),
    "centre_circle_left": (43.35, 34.0),
    "centre_circle_right": (61.65, 34.0),
    "halfway_far": (52.5, 0.0),
    "halfway_near": (52.5, 68.0),
    "left_box_far_corner": (16.5, 13.84),
    "left_box_near_corner": (16.5, 54.16),
    "right_box_far_corner": (88.5, 13.84),
    "right_box_near_corner": (88.5, 54.16),
    "left_penalty_spot": (11.0, 34.0),
    "right_penalty_spot": (94.0, 34.0),
    "corner_far_left": (0.0, 0.0),
    "corner_far_right": (105.0, 0.0),
    "corner_near_left": (0.0, 68.0),
    "corner_near_right": (105.0, 68.0),
}


@dataclass
class Shot:
    start: float
    end: float
    kind: str  # "wide" | "medium" | "closeup"
    seed: int


SHOTS = [
    Shot(0.0, 9.0, "wide", 1),
    Shot(9.0, 12.0, "closeup", 2),
    Shot(12.0, 24.0, "wide", 3),
    Shot(24.0, 26.0, "closeup", 4),
    Shot(26.0, 32.0, "medium", 5),
    Shot(32.0, 34.0, "closeup", 6),
    Shot(34.0, 40.0, "medium", 7),
]

# ---------------------------------------------------------------- camera
# Base perspective: the whole pitch as seen from a high main camera, centred on halfway.
_BASE = cv2.getPerspectiveTransform(
    np.float32([[0, 0], [L, 0], [0, WD], [L, WD]]),
    np.float32([[640 - 750, 125], [640 + 750, 125], [640 - 1000, 705], [640 + 1000, 705]]),
).astype(np.float64)


def _translate(dx: float, dy: float = 0.0) -> np.ndarray:
    return np.array([[1, 0, dx], [0, 1, dy], [0, 0, 1]], dtype=np.float64)


def project(Hc: np.ndarray, pts) -> np.ndarray:
    p = np.asarray(pts, dtype=np.float64).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(p, Hc).reshape(-1, 2)


def _ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def shot_at(t: float) -> Shot:
    for s in SHOTS:
        if s.start <= t < s.end:
            return s
    return SHOTS[-1]


def camera_at(t: float) -> np.ndarray:
    """Pitch (metres) -> image (pixels) homography for time t."""
    shot = shot_at(t)
    lt = t - shot.start
    if shot.kind == "wide":
        # Pan to keep the play centred: x of the pitch point shown at image centre.
        cx = 50 + 12 * _ease(lt / 9) if shot.seed == 1 else 47 - 9 * _ease(lt / 12)
        cxp = project(_BASE, [(cx, 34)])[0, 0]
        return _translate(640 - cxp) @ _BASE
    if shot.kind == "medium":
        tx, ty = (52.5 + 1.2 * lt, 34.0) if shot.seed == 5 else (57.0 + 0.8 * lt, 31.0)
        q = project(_BASE, [(tx, ty)])[0]
        z = 2.4
        return np.array([[z, 0, 640 - z * q[0]], [0, z, 360 - z * q[1]], [0, 0, 1]]) @ _BASE
    return _BASE


def calibration_for(t: float) -> dict | None:
    """Known landmark correspondences for the frame at time t (demo only)."""
    if shot_at(t).kind == "closeup":
        return None
    Hc = camera_at(t)
    img, pit = [], []
    for p in LANDMARKS.values():
        x, y = project(Hc, [p])[0]
        if 15 <= x <= W - 15 and 120 <= y <= H - 10:
            img.append([round(float(x), 2), round(float(y), 2)])
            pit.append([p[0], p[1]])
    return {"t": round(t, 3), "image_points": img, "pitch_points": pit} if len(img) >= 4 else None


def demo_analysis_config() -> dict:
    """Analysis config for the demo: calibrations come from the clip generator."""
    calibs = [c for s in SHOTS if s.kind != "closeup" for c in [calibration_for(s.start)] if c]
    return {"enable_pitch_calibration": True, "pitch_calibrations_by_time": calibs, "calibration_source": "demo_generator"}


# ---------------------------------------------------------------- pitch texture
PPM = 20  # texture pixels per metre
MARGIN = 6.0  # grass margin around the pitch, metres
_TEX: np.ndarray | None = None
_CROWD: np.ndarray | None = None


def _tex_point(x: float, y: float) -> tuple[int, int]:
    return int(round((x + MARGIN) * PPM)), int(round((y + MARGIN) * PPM))


def _pitch_texture() -> np.ndarray:
    global _TEX
    if _TEX is not None:
        return _TEX
    tw, th = int((L + 2 * MARGIN) * PPM), int((WD + 2 * MARGIN) * PPM)
    tex = np.zeros((th, tw, 3), np.uint8)
    tex[:] = (42, 135, 52)
    for i in range(20):  # mown stripes, 5.25 m wide
        x0, _ = _tex_point(i * 5.25, 0)
        x1, _ = _tex_point((i + 1) * 5.25, 0)
        if i % 2 == 0:
            cv2.rectangle(tex, (x0, 0), (x1, th), (48, 152, 60), -1)
    lw = max(2, int(0.12 * PPM))
    white = (235, 235, 235)

    def line(a, b):
        cv2.line(tex, _tex_point(*a), _tex_point(*b), white, lw, cv2.LINE_AA)

    def rect(x0, y0, x1, y1):
        cv2.rectangle(tex, _tex_point(x0, y0), _tex_point(x1, y1), white, lw, cv2.LINE_AA)

    rect(0, 0, L, WD)
    line((L / 2, 0), (L / 2, WD))
    cv2.circle(tex, _tex_point(L / 2, WD / 2), int(9.15 * PPM), white, lw, cv2.LINE_AA)
    for x in (L / 2, 11.0, L - 11.0):
        cv2.circle(tex, _tex_point(x, WD / 2), max(3, int(0.2 * PPM)), white, -1, cv2.LINE_AA)
    rect(0, WD / 2 - 20.16, 16.5, WD / 2 + 20.16)
    rect(L - 16.5, WD / 2 - 20.16, L, WD / 2 + 20.16)
    rect(0, WD / 2 - 9.16, 5.5, WD / 2 + 9.16)
    rect(L - 5.5, WD / 2 - 9.16, L, WD / 2 + 9.16)
    # penalty arcs: part of the 9.15 m circle around each spot outside the box
    for cx, a0, a1 in ((11.0, -53, 53), (L - 11.0, 127, 233)):
        cv2.ellipse(tex, _tex_point(cx, WD / 2), (int(9.15 * PPM), int(9.15 * PPM)), 0, a0, a1, white, lw, cv2.LINE_AA)
    # goals behind the goal lines
    rect(-2.0, WD / 2 - 3.66, 0, WD / 2 + 3.66)
    rect(L, WD / 2 - 3.66, L + 2.0, WD / 2 + 3.66)
    _TEX = tex
    return tex


def _crowd() -> np.ndarray:
    global _CROWD
    if _CROWD is None:
        rng = np.random.default_rng(99)
        base = rng.integers(25, 95, (60, 900, 3), dtype=np.uint8)
        _CROWD = cv2.resize(base, (3600, 240), interpolation=cv2.INTER_NEAREST)
    return _CROWD


def render_pitch(Hc: np.ndarray) -> np.ndarray:
    """Frame background for camera homography Hc (pitch metres -> image)."""
    tex = _pitch_texture()
    S = np.array([[PPM, 0, MARGIN * PPM], [0, PPM, MARGIN * PPM], [0, 0, 1]], dtype=np.float64)
    Ht = Hc @ np.linalg.inv(S)
    frame = cv2.warpPerspective(tex, Ht, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    mask = cv2.warpPerspective(np.full(tex.shape[:2], 255, np.uint8), Ht, (W, H), flags=cv2.INTER_NEAREST)
    # stands: a band above the far edge of the grass, panning with the camera
    pan = int(Hc[0, 2] - _BASE[0, 2])
    crowd = _crowd()
    x0 = int(np.clip(1100 - pan, 0, crowd.shape[1] - W))
    stands = cv2.resize(crowd[:, x0:x0 + W], (W, H), interpolation=cv2.INTER_NEAREST)
    stands[np.arange(H) % 37 == 0] = (60, 60, 60)
    frame[mask == 0] = stands[mask == 0]
    return frame


def _pitch_background(pan_px: float = 0.0) -> np.ndarray:
    """Wide-camera background, shifted by pan_px (kept for tests and tools)."""
    return render_pitch(_translate(pan_px) @ _BASE)


# ---------------------------------------------------------------- players
def _draw_number(img, number, x0, y0, x1, y1):
    text = str(number)
    font = cv2.FONT_HERSHEY_DUPLEX
    (tw, th), _ = cv2.getTextSize(text, font, 1.0, 1)
    s = min(0.8 * (x1 - x0) / tw, 0.5 * (y1 - y0) / th)
    if s <= 0.05:
        return
    thick = max(1, int(round(s * 1.8)))
    (tw, th), _ = cv2.getTextSize(text, font, s, thick)
    org = (int((x0 + x1) / 2 - tw / 2), int((y0 + y1) / 2 + th / 2))
    cv2.putText(img, text, org, font, s, (245, 245, 245), thick, cv2.LINE_AA)


def _draw_player(img, x, y, kit, team, scale=1.0, phase=0.0, number=None):
    """Draw a simple figure whose feet touch (x, y). Returns its bbox."""
    h = int(44 * scale)
    w = int(16 * scale)
    head_r = max(3, int(4 * scale))
    top = y - h
    cv2.circle(img, (int(x), int(top + head_r)), head_r, SKIN, -1, cv2.LINE_AA)
    torso_top = top + 2 * head_r
    torso_bot = torso_top + int(0.42 * h)
    cv2.rectangle(img, (int(x - w / 2), int(torso_top)), (int(x + w / 2), int(torso_bot)), kit, -1)
    if number is not None:
        _draw_number(img, number, x - w / 2, torso_top, x + w / 2, torso_bot)
    shorts_bot = torso_bot + int(0.16 * h)
    cv2.rectangle(img, (int(x - w / 2), int(torso_bot)), (int(x + w / 2), int(shorts_bot)), SHORTS[team], -1)
    stride = math.sin(phase) * w * 0.35
    leg = (25, 25, 25) if team != "B" else (200, 200, 200)
    cv2.line(img, (int(x - w / 4), int(shorts_bot)), (int(x - w / 4 + stride), int(y)), leg, max(2, int(3 * scale)))
    cv2.line(img, (int(x + w / 4), int(shorts_bot)), (int(x + w / 4 - stride), int(y)), leg, max(2, int(3 * scale)))
    return [float(x - w / 2), float(top), float(x + w / 2), float(y)]


def _wide_players(seed: int) -> list[dict]:
    rng = np.random.default_rng(seed)
    players = []
    for team, form in (("A", FORMATION_A), ("B", FORMATION_B)):
        for k, (fx, fy) in enumerate(form):
            players.append({
                "gt_id": f"s{seed}_{team}{SQUAD[team][k]}", "team": team, "number": SQUAD[team][k],
                "kit": (GK_A if team == "A" else GK_B) if k == 0 else (KIT_A if team == "A" else KIT_B),
                "fx": fx, "fy": fy, "role": "gk" if k == 0 else ("def" if k <= 4 else ("mid" if k <= 7 else "fwd")),
                "amp": float(rng.uniform(0.8, 2.5)), "freq": float(rng.uniform(0.15, 0.45)), "phase": float(rng.uniform(0, 6.28)),
            })
    players.append({"gt_id": f"s{seed}_R", "team": "R", "number": None, "kit": REF, "fx": 52.0, "fy": 30.0, "role": "ref",
                    "amp": 1.5, "freq": 0.3, "phase": 1.0})
    return players


def _medium_players(seed: int) -> list[dict]:
    rng = np.random.default_rng(seed)
    lineup = MEDIUM_LINEUPS[seed]
    cx, cy = (55.0, 34.0) if seed == 5 else (60.0, 31.0)
    spots = [(-9, -10), (-4, 6), (2, -4), (7, 10), (-7, 13), (0, 15), (5, -12), (10, 1)]
    order = rng.permutation(8)
    slots = [("A", n) for n in lineup["A"]] + [("B", n) for n in lineup["B"]]
    players = []
    for (dx, dy), k in zip(spots, order):
        team, number = slots[int(k)]
        players.append({
            "gt_id": f"s{seed}_{team}{number}", "team": team, "number": number, "kit": KIT_A if team == "A" else KIT_B,
            "fx": cx + dx, "fy": cy + dy, "role": "mid",
            "amp": float(rng.uniform(0.4, 1.2)), "freq": float(rng.uniform(0.15, 0.35)), "phase": float(rng.uniform(0, 6.28)),
        })
    return players


def _position(p: dict, shot: Shot, lt: float) -> tuple[float, float]:
    """Pitch position (metres) of a player: formation + coordinated team movement + jitter."""
    x, y = p["fx"], p["fy"]
    if shot.kind == "wide" and shot.seed == 1:  # A builds an attack, B drops off
        k = _ease(lt / 9)
        if p["team"] == "A":
            x += {"gk": 6, "def": 12, "mid": 15, "fwd": 16}[p["role"]] * k
            y += ((6 if p["fy"] > 34 else -6) * k) if p["role"] == "fwd" else 0  # forwards stretch wide
        elif p["team"] == "B":
            x += {"gk": 1, "def": 4, "mid": 6, "fwd": 9}[p["role"]] * k
            y += (34 - p["fy"]) * 0.18 * k  # compact centrally
        else:
            x += 14 * k
    elif shot.kind == "wide":  # B presses high, A plays out from the back
        k = _ease(lt / 12)
        if p["team"] == "B":
            x -= {"gk": 6, "def": 16, "mid": 20, "fwd": 22}[p["role"]] * k
        elif p["team"] == "A":
            x -= {"gk": 0, "def": 4, "mid": 6, "fwd": 4}[p["role"]] * k
            y += (p["fy"] - 34) * 0.15 * k  # A spreads out to escape the press
        else:
            x -= 14 * k
    else:
        x += 1.2 * lt if shot.seed == 5 else 0.8 * lt
    x += p["amp"] * math.sin(p["freq"] * lt * 6.28 + p["phase"])
    y += 0.6 * p["amp"] * math.cos(p["freq"] * lt * 5.1 + p["phase"])
    return min(max(x, 1.0), L - 1.0), min(max(y, 1.0), WD - 1.0)


def _player_scale(Hc: np.ndarray, x: float, y: float) -> float:
    a, b = project(Hc, [(x, y), (x + 1.0, y)])
    return float(np.linalg.norm(b - a)) / 16.5


def _ball_position(shot: Shot, lt: float, players: list[dict]) -> tuple[float, float]:
    """The ball moves between a few players of the team in possession."""
    carriers = [p for p in players if p["team"] == "A" and p["role"] != "gk"]
    if not carriers:
        return 52.5, 34.0
    seg = 1.6
    i = int(lt // seg)
    f = _ease((lt % seg) / seg)

    def pick(j):
        return carriers[int(np.random.default_rng(shot.seed * 100 + j).integers(len(carriers)))] if j >= 0 else carriers[0]

    ax, ay = _position(pick(i - 1), shot, i * seg)
    bx, by = _position(pick(i), shot, (i + 1) * seg)
    return ax + (bx - ax) * f, ay + (by - ay) * f


def _closeup_frame(t: float, shot: Shot) -> np.ndarray:
    rng = np.random.default_rng(shot.seed)
    base = cv2.resize(rng.integers(30, 110, (18, 32, 3), dtype=np.uint8), (W, H), interpolation=cv2.INTER_CUBIC)
    img = cv2.GaussianBlur(base, (0, 0), 3)
    lt = t - shot.start
    _draw_player(img, W / 2 + 40 * math.sin(lt * 0.8), H - 20, KIT_A, "A", scale=13.0, phase=lt * 2, number=10)
    cv2.rectangle(img, (0, 40), (330, 110), (20, 20, 20), -1)
    cv2.putText(img, "REPLAY", (30, 95), cv2.FONT_HERSHEY_DUPLEX, 2.0, (255, 255, 255), 3, cv2.LINE_AA)
    return img


def render(out_path: Path, duration: float = 40.0) -> dict:
    """Render the clip (VP8 WebM, browser-playable) and return ground truth."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"VP80"), FPS, (W, H))
    if not writer.isOpened():
        raise RuntimeError("OpenCV could not open a VP8 writer")
    rosters = {s.seed: (_wide_players(s.seed) if s.kind == "wide" else _medium_players(s.seed)) for s in SHOTS if s.kind != "closeup"}
    gt_frames = []
    for i in range(int(duration * FPS)):
        t = i / FPS
        shot = shot_at(t)
        lt = t - shot.start
        boxes = []
        if shot.kind == "closeup":
            img = _closeup_frame(t, shot)
        else:
            Hc = camera_at(t)
            img = render_pitch(Hc)
            players = rosters[shot.seed]
            placed = []
            for p in players:
                x, y = _position(p, shot, lt)
                u, v = project(Hc, [(x, y)])[0]
                placed.append((v, p, x, y, u))
            for v, p, x, y, u in sorted(placed, key=lambda r: r[0]):  # far players first
                if not (-20 <= u <= W + 20 and 100 <= v <= H + 60):
                    continue
                scale = _player_scale(Hc, x, y)
                bb = _draw_player(img, u, v, p["kit"], p["team"], scale=scale, phase=lt * 7 + p["phase"], number=p["number"])
                if bb[2] < 0 or bb[0] > W or bb[3] > H + 2:
                    continue
                boxes.append({"gt_id": p["gt_id"], "team": p["team"], "number": p["number"],
                              "bbox_xyxy": [round(c, 1) for c in bb], "pitch_xy_m": [round(x, 2), round(y, 2)]})
            bx, by = _ball_position(shot, lt, players)
            bu, bv = project(Hc, [(bx, by)])[0]
            r = max(2, int(round(0.22 * _player_scale(Hc, bx, by) * 16.5)))
            cv2.circle(img, (int(bu), int(bv)), r, (250, 250, 250), -1, cv2.LINE_AA)
        writer.write(img)
        gt_frames.append({"frame": i, "timestamp_seconds": round(t, 4), "shot": SHOTS.index(shot) + 1, "boxes": boxes})
    writer.release()
    return {
        "generator_version": GENERATOR_VERSION,
        "width": W, "height": H, "fps": FPS, "duration_seconds": duration,
        "cuts_seconds": [s.start for s in SHOTS[1:] if s.start < duration],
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
