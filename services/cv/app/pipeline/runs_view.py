"""The runs view: the pitch goes dark, the players stay lit, and their runs are painted on the grass (Amendment 23).

A second pass over the uploaded video (never a YouTube stream), only for shots with a validated pitch calibration.
Everything drawn comes from the stored results: rings and paths from the tracked positions, speeds from
``runs.find_runs``. A person the detector missed stays lit but gets no ring and no path. Paths are cut where the
positions jump further than a person can run, because the box has then moved to somebody else.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .annotation import AnnotatedVideoWriter
from .broadcast import FONT, INK, LIME, MAX_GAP_S, NEUTRAL, WHITE, ShotCamera, build_timelines, pill, team_palette, text_colour_for
from .moments import MIN_COUNT, count_timelines
from .pitch_calibration import PITCH_LENGTH_M as PL, PITCH_WIDTH_M as PW
from .runs import MAX_STEP_MPS, WINDOW_S, usable_shots
from .sampling import sample_frames

RENDER_VERSION = "1.1.0"  # 1.1.0 adds the metres of a run and the live "at least" numbers
WORKERS = max(1, min(4, (os.cpu_count() or 2) - 1))
GRID_S = 0.04
SMOOTH_S = 0.24  # paths are averaged this far to each side, so detector jitter doesn't draw a zigzag
PATH_S = 2.4  # how much of a path is shown behind a player
MIN_PATH_M = 3.0  # someone standing still gets a ring only
LABEL_AFTER_S = 0.8
RING_M = 0.85
DARK = np.array([0.42, 0.40, 0.36], np.float32)  # what is left of blue, green and red on the darkened pitch


@dataclass
class Path2D:
    track_id: str
    team: str
    ts: np.ndarray
    xy: np.ndarray  # metres on the pitch

    def index(self, t: float) -> int | None:
        if t < self.ts[0] - GRID_S or t > self.ts[-1] + GRID_S:
            return None
        return int(np.clip(round((t - self.ts[0]) / GRID_S), 0, len(self.ts) - 1))


def build_paths(track_rows: list[dict]) -> dict[str, list[Path2D]]:
    """Smooth paths per shot. A track is cut into several where positions are missing or jump."""
    out: dict[str, list[Path2D]] = {}
    for shot_id, timelines in build_timelines(track_rows).items():
        for tl in timelines:
            ok = np.all(np.isfinite(tl.pitch), axis=1)
            ts, xy = tl.ts[ok], tl.pitch[ok]
            if len(ts) < 2:
                continue
            dt = np.diff(ts)
            broken = (dt > MAX_GAP_S) | (np.linalg.norm(np.diff(xy, axis=0), axis=1) > MAX_STEP_MPS * dt)
            for part in np.split(np.arange(len(ts)), np.nonzero(broken)[0] + 1):
                if len(part) < 2:
                    continue
                grid = np.arange(ts[part[0]], ts[part[-1]] + 1e-6, GRID_S)
                dense = np.stack([np.interp(grid, ts[part], xy[part, i]) for i in (0, 1)], 1)
                n = int(round(SMOOTH_S / GRID_S))
                total = np.vstack([[0, 0], np.cumsum(dense, axis=0)])
                i = np.arange(len(grid))
                reach = np.minimum(np.minimum(i, len(grid) - 1 - i), n)  # shorter at the ends, so they stay in place
                smooth = (total[i + reach + 1] - total[i - reach]) / (2 * reach + 1)[:, None]
                out.setdefault(shot_id, []).append(Path2D(tl.track_id, tl.team, grid, smooth))
    return out


def lit_people(img: np.ndarray, pitch_mask: np.ndarray, boxes: list[np.ndarray]) -> np.ndarray:
    """0 for grass and painted lines, 1 for people and anything else standing on the pitch (float32, soft edges)."""
    h, w = img.shape[:2]
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    small = cv2.resize(lab, (w // 8, h // 8), interpolation=cv2.INTER_AREA)
    inside = cv2.resize(pitch_mask, (w // 8, h // 8), interpolation=cv2.INTER_NEAREST) > 0
    if not inside.any():
        return np.ones((h, w), np.float32)
    # Local grass colour, so mown stripes and shade don't count. Off the pitch it is filled in from the nearest grass.
    known = inside.astype(np.float32)
    near = cv2.GaussianBlur(small.astype(np.float32) * known[..., None], (0, 0), 6) / np.maximum(cv2.GaussianBlur(known, (0, 0), 6), 1e-4)[..., None]
    middle = np.median(small[inside], axis=0)
    small[~inside] = np.where(cv2.GaussianBlur(known, (0, 0), 6)[~inside][:, None] > 1e-3, near[~inside], middle).astype(np.uint8)
    grass = cv2.resize(cv2.medianBlur(small, 15), (w, h), interpolation=cv2.INTER_LINEAR)
    d = lab.astype(np.float32) - grass.astype(np.float32)
    far = np.sqrt((0.55 * d[..., 0]) ** 2 + (1.5 * d[..., 1]) ** 2 + (1.1 * d[..., 2]) ** 2)
    lit = np.clip((far - 16) / 16, 0, 1)
    # Painted lines are brighter and greyer than grass. White shirts are too, so people SportIQ found are left alone.
    grey = np.abs(lab[..., 1].astype(np.float32) - 128) + np.abs(lab[..., 2].astype(np.float32) - 128)
    line = (d[..., 0] > 12) & (grey < np.abs(grass[..., 1].astype(np.float32) - 128) + np.abs(grass[..., 2].astype(np.float32) - 128) - 8)
    line = cv2.dilate(line.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0  # and their soft edges
    for b in boxes:
        x0, y0, x1, y1 = (int(v) for v in b)
        line[max(0, y0 - 2):y1 + 1, max(0, x0 - 2):x1 + 3] = False
    lit[line] = 0
    # The rim of a person is mixed with grass, which would glow around them once the pitch is dark.
    rim = 2 * max(1, round(w / 960)) + 1
    core = cv2.erode(lit, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (rim, rim)))
    lit = np.maximum(core, np.minimum(lit, np.clip((far - 16) / 60, 0, 1)))
    return cv2.GaussianBlur(lit, (0, 0), 0.8)


class RunsRenderer:
    def __init__(self, results: dict, palette: dict, out_size: tuple[int, int], source_size: tuple[int, int],
                 cameras: dict[str, ShotCamera]):
        self.palette, self.cameras, self.shots = palette, cameras, results["shots"]
        self.w, self.h = out_size
        self.k = out_size[0] / float(source_size[0])
        self.timelines = build_timelines(results["tracks"])
        self.paths = build_paths(results["tracks"])
        self.runs = {r["track_id"]: r for r in ((results.get("metrics") or {}).get("runs") or {}).get("value") or []}
        fps = float((results.get("analysis") or {}).get("sample_fps") or 0)
        self.counts = count_timelines(results["tracks"], usable_shots(self.shots, fps)[0], source_size, fps) if fps else {}

    def counts_at(self, shot_id: str, t: float) -> list[tuple[str, str]]:
        """(kit, words) for the numbers at the analysed picture nearest to t; only kits with something to say."""
        rows = []
        for team in ("team_a", "team_b"):
            words = []
            for kind, what in (("running_together", "running"), ("in_penalty_area", "in the box")):
                series = (self.counts.get((team, shot_id)) or {}).get(kind) or []
                near = min(series, key=lambda c: abs(c[0] - t), default=None)
                if near and abs(near[0] - t) <= MAX_GAP_S / 2 and near[1] >= MIN_COUNT:
                    words.append(f"{near[1]}+ {what}")
            if words:
                rows.append((team, "   ".join(words)))
        return rows

    def camera_at(self, t: float):
        """(shot id, output pixels <- pitch) or None where the shot has no calibration at this moment."""
        shot = next((s for s in self.shots if s["start_seconds"] - 1e-6 <= t < s["end_seconds"]), None)
        cam = self.cameras.get(shot["shot_id"]) if shot else None
        H = cam.at(t) if cam else None
        if H is None:
            return None
        try:
            return shot["shot_id"], np.diag([self.k, self.k, 1.0]) @ np.linalg.inv(H)
        except np.linalg.LinAlgError:
            return None

    def draw(self, frame: np.ndarray, t: float, strength: float = 1.0, hud: bool = True) -> np.ndarray | None:
        """The frame with the runs painted on it, or None when nothing can be placed. strength fades the look in."""
        view = self.camera_at(t)
        if view is None:
            return None
        shot_id, G = view
        project = lambda p: cv2.perspectiveTransform(np.asarray(p, float).reshape(-1, 1, 2), G).reshape(-1, 2)  # noqa: E731
        h, w, px = self.h, self.w, self.w / 1280
        mask = np.zeros((h, w), np.uint8)
        cv2.fillPoly(mask, [np.round(np.clip(self._outline(G), -20000, 20000)).astype(np.int32)], 1)
        boxes = [st[0] * self.k for tl in self.timelines.get(shot_id, []) if (st := tl.at(t)) is not None]
        ground = (mask * (1 - lit_people(frame, mask, boxes)))[..., None] * strength
        out = frame.astype(np.float32)
        out *= 1 - ground * (1 - DARK)

        colour, cover = np.zeros((h, w, 3), np.float32), np.zeros((h, w), np.float32)

        def stroke(points, c, thick, alpha, closed=False):
            p = np.clip(points, -4000, 8000)
            x0, y0 = np.maximum(np.floor(p.min(0) - thick - 3), 0).astype(int)
            x1, y1 = np.minimum(np.ceil(p.max(0) + thick + 3), (w, h)).astype(int)
            if x1 <= x0 or y1 <= y0:
                return
            m = np.zeros((y1 - y0, x1 - x0), np.uint8)
            cv2.polylines(m, [np.round((p - (x0, y0)) * 8).astype(np.int32)], closed, 255, max(1, int(round(thick))), cv2.LINE_AA, 3)
            v = m * (alpha / 255.0)
            part = cover[y0:y1, x0:x1]
            colour[y0:y1, x0:x1][v > part] = c
            np.maximum(part, v, out=part)

        around = np.linspace(0, 2 * np.pi, 40, endpoint=False)
        ring = RING_M * np.stack([np.cos(around), np.sin(around)], 1)
        labels = []
        for path in self.paths.get(shot_id, []):
            i = path.index(t)
            if i is None:
                continue
            c = self.palette.get(path.team, NEUTRAL)
            back = path.xy[max(0, i - int(PATH_S / GRID_S)):i + 1]
            if len(back) > 10 and np.linalg.norm(back[-1] - back[0]) >= MIN_PATH_M:
                p, n = project(back), len(back)
                for a in range(0, n - 1, 3):
                    stroke(p[a:a + 4], c, (2 + 4 * a / n) * px, 0.15 + 0.85 * a / n)
            stroke(project(path.xy[i] + ring), c, 2.6 * px, 1.0, True)
            run = self.runs.get(path.track_id)
            if run and run["start_seconds"] <= t <= run["end_seconds"] + LABEL_AFTER_S:
                labels.append((project(path.xy[i:i + 1])[0], f"{run['speed_kmh']} km/h" + (f"  {run['moved_m']} m" if run.get("moved_m") else ""), c))
        small = (max(1, w // 4), max(1, h // 4))
        glow = cv2.resize(colour * cover[..., None], small, interpolation=cv2.INTER_AREA)
        glow = cv2.resize(cv2.GaussianBlur(glow, (0, 0), 1.6 * px), (w, h), interpolation=cv2.INTER_LINEAR)
        paint = cover[..., None] * ground
        out = (out + glow * 0.9 * ground) * (1 - paint) + colour * paint
        out = np.clip(out, 0, 255).astype(np.uint8)
        if strength > 0.6:
            taken: list[tuple[float, float, float]] = []  # centre, half width and bottom of the labels already drawn
            for (x, y), text, c in sorted(labels, key=lambda label: label[0][1]):
                half, y = cv2.getTextSize(text, FONT, 0.55 * px, 1)[0][0] / 2 + 6 * px, y + 34 * px
                for x0, half0, y0 in taken:  # top to bottom, so a label only has to move down
                    if abs(x - x0) < half + half0 and abs(y - y0) < 27 * px:
                        y = y0 + 27 * px
                taken.append((x, half, y))
                pill(out, text, x, y, c, text_colour_for(c), scale=0.55 * px,
                     thick=max(1, int(round(px))), pad=int(5 * px), pointer=False)
        if hud:
            self._hud(out, self.counts_at(shot_id, t))
        return out

    def _outline(self, G: np.ndarray) -> np.ndarray:
        """The pitch outline in the picture, leaving out what lies behind the camera."""
        side = np.linspace(0, 1, 60)[:, None]
        corners = np.array([(0, 0), (PL, 0), (PL, PW), (0, PW), (0, 0)], float)
        edge = np.vstack([a + side * (b - a) for a, b in zip(corners[:-1], corners[1:])])
        q = np.hstack([edge, np.ones((len(edge), 1))]) @ G.T
        # The bottom middle of the picture is grass in front of the camera; points on its side of the horizon count.
        ahead = float(np.linalg.inv(G)[2] @ np.array([self.w / 2, self.h - 1, 1.0]))
        front = q[:, 2] * ahead > 0
        return q[front, :2] / q[front, 2:3] if front.sum() >= 3 else np.zeros((3, 2))

    def _hud(self, out: np.ndarray, counts: list[tuple[str, str]] = ()) -> None:
        text = f"RUNS VIEW   speeds are averages over {WINDOW_S} s" if self.runs else "RUNS VIEW"
        (tw, _), _ = cv2.getTextSize(text, FONT, 0.5, 1)
        cv2.rectangle(out, (22, 22), (22 + tw + 28, 54), INK, -1)
        cv2.rectangle(out, (22, 22), (28, 54), LIME, -1)
        cv2.putText(out, text, (38, 43), FONT, 0.5, WHITE, 1, cv2.LINE_AA)
        for i, (team, words) in enumerate(counts):
            y = 60 + 32 * i
            words = f"KIT {team[-1].upper()}   {words}"
            (tw, _), _ = cv2.getTextSize(words, FONT, 0.5, 1)
            cv2.rectangle(out, (22, y), (22 + tw + 28, y + 28), INK, -1)
            cv2.rectangle(out, (22, y), (28, y + 28), self.palette.get(team, NEUTRAL), -1)
            cv2.putText(out, words, (38, y + 19), FONT, 0.5, WHITE, 1, cv2.LINE_AA)


def render_runs(source: Path, out_dir: Path, results: dict, team_colours: dict | None, cameras: dict[str, ShotCamera],
                source_size: tuple[int, int], source_fps: float, check_cancel=None) -> dict:
    """Write runs_view.webm with only the calibrated parts of the clip."""
    out_w = min(1280, source_size[0])
    out_h = int(round(source_size[1] * out_w / source_size[0])) // 2 * 2
    fps = float(min(12.5, source_fps or 12.5))
    placed = [t for c in cameras.values() for t, H in zip(c.ts, c.H) if H is not None]
    if not placed:
        return {"status": "no_calibrated_shots", "path": None}
    renderer = RunsRenderer(results, team_palette(team_colours), (out_w, out_h), source_size, cameras)
    writer, frames, last = AnnotatedVideoWriter(out_dir / "runs_view", fps, (out_w, out_h), threaded=True), 0, max(placed)
    waiting: list = []

    def flush(pool) -> int:
        n = 0
        for drawn in pool.map(lambda job: renderer.draw(*job), waiting):  # in order; OpenCV and numpy run side by side
            if drawn is not None:
                writer.write(drawn)
                n += 1
        waiting.clear()
        return n

    try:
        with ThreadPoolExecutor(WORKERS) as pool:
            for f in sample_frames(source, fps, out_w, source_fps):
                if check_cancel and f.index % 15 == 0:
                    check_cancel()
                if f.timestamp_seconds > last + MAX_GAP_S:
                    break
                img = f.image
                if img.shape[1] != out_w or img.shape[0] != out_h:
                    img = cv2.resize(img, (out_w, out_h), interpolation=cv2.INTER_AREA)
                waiting.append((img, f.timestamp_seconds))
                if len(waiting) == 2 * WORKERS:
                    frames += flush(pool)
            frames += flush(pool)
    finally:
        writer.close()
    return {"status": "rendered" if writer.path is not None and frames else "writer_unavailable", "path": writer.path if frames else None,
            "renderer": f"sportiq-runs-view {RENDER_VERSION}", "codec": writer.codec, "fps": fps, "frames": frames}
