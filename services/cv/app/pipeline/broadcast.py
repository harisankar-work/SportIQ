"""Broadcast-style rendering of analysis results with OpenCV.

A second pass over the uploaded video (never a YouTube stream) that draws the
analysis back onto the footage the way a TV graphics package would:

* perspective-correct glowing rings at each player's feet in kit-group colour
  (a 1 m circle on the pitch plane when the shot is calibrated),
* shirt-number tags (only numbers the multi-frame reader agreed on),
* fading, camera-compensated movement trails,
* translucent team-shape hulls,
* a live mini-map: top-down pitch, player dots, the camera's field of view and
  nearest-player zones clipped to what the camera can actually see,
* a title card and shot lower-thirds,

plus a still "tactical snapshot" image. Overlays are interpolated between
sampled frames so the output plays smoothly. Nothing here creates data: every
mark comes from a detection, a track, a number read or a validated calibration
in the results, and anything not available is simply not drawn.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .annotation import AnnotatedVideoWriter
from .pitch_calibration import PITCH_LENGTH_M as PL, PITCH_WIDTH_M as PW
from .sampling import sample_frames

RENDER_VERSION = "1.0.1"
MAX_GAP_S = 0.9  # do not interpolate a track across longer gaps
TRAIL_S = 2.0
TITLE_S = 2.2
LOWER_THIRD_S = 1.8
FONT = cv2.FONT_HERSHEY_DUPLEX
FONT_B = cv2.FONT_HERSHEY_TRIPLEX
WHITE = (250, 250, 250)
INK = (24, 20, 18)
LIME = (90, 240, 190)  # BGR of the UI accent
NEUTRAL = (215, 215, 215)
FALLBACK = {"team_a": (60, 70, 235), "team_b": (235, 150, 40)}


# ------------------------------------------------------------------ colours
def vivid(bgr: tuple[int, int, int]) -> tuple[int, int, int]:
    """Make a measured kit colour read well as a graphic (raise saturation/value)."""
    hsv = cv2.cvtColor(np.uint8([[bgr]]), cv2.COLOR_BGR2HSV)[0, 0].astype(int)
    if hsv[1] < 40:  # white/grey/black kits: keep neutral but bright
        v = 235 if hsv[2] > 90 else 120
        return (v, v, v)
    hsv[1] = max(hsv[1], 190)
    hsv[2] = max(hsv[2], 225)
    b, g, r = cv2.cvtColor(np.uint8([[hsv]]), cv2.COLOR_HSV2BGR)[0, 0]
    return int(b), int(g), int(r)


def team_palette(team_colours: dict[str, tuple[int, int, int]] | None) -> dict[str, tuple[int, int, int]]:
    pal = {k: vivid(v) for k, v in (team_colours or {}).items()}
    for k, v in FALLBACK.items():
        pal.setdefault(k, v)
    if np.linalg.norm(np.subtract(pal["team_a"], pal["team_b"])) < 60:  # too similar to tell apart
        pal = dict(FALLBACK)
    pal["unresolved"] = NEUTRAL
    return pal


# ------------------------------------------------------------------ timeline
@dataclass
class TrackTimeline:
    track_id: str
    shot_id: str
    team: str
    number: int | None
    ts: np.ndarray
    boxes: np.ndarray  # N x 4, source pixels
    pitch: np.ndarray  # N x 2, NaN where not projected

    def at(self, t: float):
        """Interpolated (bbox, pitch_xy) at time t, or None outside the track."""
        ts = self.ts
        if t < ts[0] - 1e-6 or t > ts[-1] + 1e-6:
            return None
        i = int(np.searchsorted(ts, t))
        if i < len(ts) and abs(ts[i] - t) < 1e-6:
            return self.boxes[i], self.pitch[i]
        i0, i1 = max(i - 1, 0), min(i, len(ts) - 1)
        if ts[i1] - ts[i0] > MAX_GAP_S:
            return None
        a = 0.0 if ts[i1] == ts[i0] else (t - ts[i0]) / (ts[i1] - ts[i0])
        box = self.boxes[i0] * (1 - a) + self.boxes[i1] * a
        p0, p1 = self.pitch[i0], self.pitch[i1]
        pxy = p0 * (1 - a) + p1 * a if np.all(np.isfinite(p0)) and np.all(np.isfinite(p1)) else np.array([np.nan, np.nan])
        return box, pxy

    def history(self, t: float, span: float):
        """Observed footpoints (image) and pitch points in (t - span, t]."""
        lo = int(np.searchsorted(self.ts, t - span))
        hi = int(np.searchsorted(self.ts, t + 1e-6))
        return self.ts[lo:hi], self.boxes[lo:hi], self.pitch[lo:hi]


def build_timelines(track_rows: list[dict]) -> dict[str, list[TrackTimeline]]:
    by_shot: dict[str, list[TrackTimeline]] = {}
    for r in track_rows:
        if not r.get("stable") or not r.get("observations"):
            continue
        obs = r["observations"]
        jn = r.get("jersey_number") or {}
        number = jn.get("value") if jn.get("status") == "read" else None
        tl = TrackTimeline(
            r["track_id"], r["shot_id"], r.get("team_cluster") or "unresolved", number,
            np.array([o["timestamp_seconds"] for o in obs], float),
            np.array([o["bbox_xyxy"] for o in obs], float),
            np.array([o["pitch_xy_m"] if o.get("pitch_xy_m") else [np.nan, np.nan] for o in obs], float),
        )
        by_shot.setdefault(r["shot_id"], []).append(tl)
    return by_shot


@dataclass
class ShotCamera:
    """Pitch(m) <- source-pixel homographies at sampled times within one shot."""

    ts: list[float] = field(default_factory=list)
    H: list[np.ndarray | None] = field(default_factory=list)

    def at(self, t: float) -> np.ndarray | None:
        if not self.ts:
            return None
        i = bisect.bisect_left(self.ts, t)
        if i < len(self.ts) and abs(self.ts[i] - t) < 1e-6:
            return self.H[i]
        i0, i1 = max(i - 1, 0), min(i, len(self.ts) - 1)
        H0, H1 = self.H[i0], self.H[i1]
        if H0 is None or H1 is None:
            return None
        if self.ts[i1] - self.ts[i0] > MAX_GAP_S:
            return None
        a = 0.0 if self.ts[i1] == self.ts[i0] else (t - self.ts[i0]) / (self.ts[i1] - self.ts[i0])
        Hm = H0 / H0[2, 2] * (1 - a) + H1 / H1[2, 2] * a
        return Hm


# ------------------------------------------------------------------ drawing helpers
def _blend(dst: np.ndarray, layer: np.ndarray, mask: np.ndarray, alpha: float) -> None:
    m = mask > 0
    if np.any(m):
        dst[m] = (dst[m].astype(np.float32) * (1 - alpha) + layer[m].astype(np.float32) * alpha).astype(np.uint8)


def pill(img, text, centre_x, bottom_y, bg, fg=WHITE, scale=0.55, thick=1, pad=6, pointer=True):
    (tw, th), base = cv2.getTextSize(text, FONT, scale, thick)
    bottom_y = max(bottom_y, th + 2 * pad + 2)
    x1 = int(centre_x - tw / 2 - pad)
    y1 = int(bottom_y - th - 2 * pad)
    x2 = int(centre_x + tw / 2 + pad)
    y2 = int(bottom_y)
    r = (y2 - y1) // 2
    H, W = img.shape[:2]
    rx1, ry1, rx2, ry2 = max(0, x1 - 2), max(0, y1 - 2), min(W, x2 + 3), min(H, y2 + 3)
    if rx2 <= rx1 or ry2 <= ry1:
        return
    roi = img[ry1:ry2, rx1:rx2]
    overlay = roi.copy()
    ox, oy = -rx1, -ry1
    cv2.rectangle(overlay, (x1 + r + ox, y1 + oy), (x2 - r + ox, y2 + oy), bg, -1, cv2.LINE_AA)
    cv2.circle(overlay, (x1 + r + ox, y1 + r + oy), r, bg, -1, cv2.LINE_AA)
    cv2.circle(overlay, (x2 - r + ox, y1 + r + oy), r, bg, -1, cv2.LINE_AA)
    cv2.addWeighted(overlay, 0.88, roi, 0.12, 0, roi)
    cv2.putText(img, text, (int(centre_x - tw / 2), int(y2 - pad - 1)), FONT, scale, fg, thick, cv2.LINE_AA)
    if pointer:
        cv2.line(img, (int(centre_x), y2), (int(centre_x), y2 + 5), bg, 2, cv2.LINE_AA)


def text_colour_for(bg) -> tuple[int, int, int]:
    b, g, r = bg
    return INK if (0.299 * r + 0.587 * g + 0.114 * b) > 165 else WHITE


def ring_polygon(Hinv: np.ndarray | None, pitch_xy, foot_xy, box_w: float, radius_m: float = 1.0) -> np.ndarray:
    """Ring outline at the player's feet: projected pitch circle if calibrated, else an ellipse."""
    if Hinv is not None and pitch_xy is not None and np.all(np.isfinite(pitch_xy)):
        ang = np.linspace(0, 2 * np.pi, 40, endpoint=False)
        circ = np.stack([pitch_xy[0] + radius_m * np.cos(ang), pitch_xy[1] + radius_m * np.sin(ang)], 1)
        pts = cv2.perspectiveTransform(circ.reshape(-1, 1, 2), Hinv).reshape(-1, 2)
        # centre the ring exactly on the detected footpoint (projection of bbox foot)
        pts += np.asarray(foot_xy) - pts.mean(axis=0)
        return pts.astype(np.int32)
    ax = max(6.0, 0.75 * box_w)
    return cv2.ellipse2Poly((int(foot_xy[0]), int(foot_xy[1])), (int(ax), int(ax * 0.3)), 0, 0, 360, 10)


# ------------------------------------------------------------------ mini-map
class PitchCanvas:
    """Top-down pitch drawing with metres -> canvas pixel mapping."""

    def __init__(self, width: int, margin: int | None = None, alpha_bg: bool = True):
        self.margin = margin if margin is not None else max(6, width // 40)
        self.ppm = (width - 2 * self.margin) / PL
        self.w = width
        self.h = int(round(PW * self.ppm + 2 * self.margin))
        self.base = self._draw_base()

    def px(self, xy) -> np.ndarray:
        xy = np.asarray(xy, float).reshape(-1, 2)
        return np.stack([self.margin + xy[:, 0] * self.ppm, self.margin + xy[:, 1] * self.ppm], 1)

    def _draw_base(self) -> np.ndarray:
        img = np.zeros((self.h, self.w, 3), np.uint8)
        img[:] = (34, 74, 38)
        stripes = 12
        for i in range(stripes):
            if i % 2 == 0:
                x0, _ = self.px([(i * PL / stripes, 0)])[0]
                x1, _ = self.px([((i + 1) * PL / stripes, 0)])[0]
                cv2.rectangle(img, (int(x0), self.margin), (int(x1), self.h - self.margin), (38, 84, 43), -1)
        lc = (210, 225, 210)
        lw = 1 if self.w < 500 else 2

        def P(x, y):
            p = self.px([(x, y)])[0]
            return int(round(p[0])), int(round(p[1]))

        cv2.rectangle(img, P(0, 0), P(PL, PW), lc, lw, cv2.LINE_AA)
        cv2.line(img, P(PL / 2, 0), P(PL / 2, PW), lc, lw, cv2.LINE_AA)
        cv2.circle(img, P(PL / 2, PW / 2), int(9.15 * self.ppm), lc, lw, cv2.LINE_AA)
        cv2.circle(img, P(PL / 2, PW / 2), max(1, lw + 1), lc, -1, cv2.LINE_AA)
        for x0, x1 in ((0, 16.5), (PL - 16.5, PL)):
            cv2.rectangle(img, P(x0, PW / 2 - 20.16), P(x1, PW / 2 + 20.16), lc, lw, cv2.LINE_AA)
        for x0, x1 in ((0, 5.5), (PL - 5.5, PL)):
            cv2.rectangle(img, P(x0, PW / 2 - 9.16), P(x1, PW / 2 + 9.16), lc, lw, cv2.LINE_AA)
        for x0, x1 in ((-1.5, 0), (PL, PL + 1.5)):
            cv2.rectangle(img, P(x0, PW / 2 - 3.66), P(x1, PW / 2 + 3.66), lc, lw, cv2.LINE_AA)
        return img

    def render(self, players, palette, view_poly_m=None, zones=True, hulls=True, labels=True) -> np.ndarray:
        """players: list of (team, number, (x_m, y_m))."""
        img = self.base.copy()
        view_mask = None
        if view_poly_m is not None and len(view_poly_m) >= 3:
            poly = self.px(view_poly_m).astype(np.int32)
            view_mask = np.zeros(img.shape[:2], np.uint8)
            cv2.fillPoly(view_mask, [poly], 255)
        pts = [(t, n, np.asarray(p, float)) for t, n, p in players if p is not None and np.all(np.isfinite(p))]
        if zones and pts and view_mask is not None:
            res = 0.5
            gx, gy = np.meshgrid(np.arange(0, PL, res) + res / 2, np.arange(0, PW, res) + res / 2)
            P = np.stack([p for _, _, p in pts])
            d = (gx[..., None] - P[:, 0]) ** 2 + (gy[..., None] - P[:, 1]) ** 2
            owner = np.argmin(d, axis=2)
            col = np.array([palette.get(t, NEUTRAL) for t, _, _ in pts], np.uint8)[owner]
            zw, zh = int(round(PL * self.ppm)), int(round(PW * self.ppm))
            col = cv2.resize(col, (zw, zh), interpolation=cv2.INTER_NEAREST)
            layer = img.copy()
            layer[self.margin:self.margin + zh, self.margin:self.margin + zw] = col
            mask = view_mask.copy()
            pitch_rect = np.zeros_like(mask)
            pitch_rect[self.margin:self.margin + zh, self.margin:self.margin + zw] = 255
            mask &= pitch_rect
            _blend(img, layer, mask, 0.30)
            # zone borders
            edges = cv2.Canny(cv2.cvtColor(layer, cv2.COLOR_BGR2GRAY), 10, 30)
            edges &= mask
            img[edges > 0] = (img[edges > 0] * 0.6 + 255 * 0.4).astype(np.uint8)
        if view_mask is not None:
            cnts, _ = cv2.findContours(view_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            dim = img.copy()
            dim[view_mask == 0] = (dim[view_mask == 0] * 0.55).astype(np.uint8)
            img = dim
            cv2.drawContours(img, cnts, -1, (235, 245, 235), 1, cv2.LINE_AA)
        if hulls:
            for team in ("team_a", "team_b"):
                tp = np.array([p for t, _, p in pts if t == team])
                if len(tp) >= 3:
                    hull = cv2.convexHull(self.px(tp).astype(np.float32)).astype(np.int32)
                    layer = img.copy()
                    cv2.fillPoly(layer, [hull], palette[team], cv2.LINE_AA)
                    cv2.addWeighted(layer, 0.18, img, 0.82, 0, img)
                    cv2.polylines(img, [hull], True, palette[team], 1, cv2.LINE_AA)
        r = max(4, int(self.ppm * 1.1))
        for team, number, p in pts:
            c = palette.get(team, NEUTRAL)
            x, y = self.px([p])[0]
            cv2.circle(img, (int(x), int(y)), r + 1, INK, -1, cv2.LINE_AA)
            cv2.circle(img, (int(x), int(y)), r, c, -1, cv2.LINE_AA)
            if labels and number is not None and r >= 6:
                s = 0.3 * r / 6
                (tw, th), _ = cv2.getTextSize(str(number), FONT, s, 1)
                cv2.putText(img, str(number), (int(x - tw / 2), int(y + th / 2)), FONT, s, text_colour_for(c), 1, cv2.LINE_AA)
        return img


def camera_view_polygon(H_pitch_from_img: np.ndarray, w: int, h: int, top_frac: float = 0.0) -> np.ndarray | None:
    """Field of view on the pitch plane: frame corners projected, clipped to the pitch."""
    samples = []
    for x in np.linspace(0, w - 1, 9):
        samples.append((x, h - 1))
    for y in np.linspace(h - 1, h * top_frac, 9):
        samples.append((w - 1, y))
    for x in np.linspace(w - 1, 0, 9):
        samples.append((x, h * top_frac))
    for y in np.linspace(h * top_frac, h - 1, 9):
        samples.append((0, y))
    pts = np.array(samples, float).reshape(-1, 1, 3 - 1)
    # Points above the horizon map behind the camera (w <= 0); drop them.
    homog = np.hstack([pts.reshape(-1, 2), np.ones((len(samples), 1))]) @ H_pitch_from_img.T
    ok = homog[:, 2] > 1e-9
    if ok.sum() < 3:
        return None
    m = homog[ok, :2] / homog[ok, 2:3]
    m[:, 0] = np.clip(m[:, 0], -3, PL + 3)
    m[:, 1] = np.clip(m[:, 1], -3, PW + 3)
    hull = cv2.convexHull(m.astype(np.float32)).reshape(-1, 2)
    return hull if len(hull) >= 3 else None


# ------------------------------------------------------------------ frame overlay
@dataclass
class FrameState:
    t: float
    shot: dict
    players: list  # (tl, box, pitch_xy)
    H: np.ndarray | None  # pitch <- source pixels


class BroadcastRenderer:
    def __init__(self, results: dict, palette: dict, out_size: tuple[int, int], source_size: tuple[int, int], cameras: dict[str, ShotCamera]):
        self.results = results
        self.palette = palette
        self.out_w, self.out_h = out_size
        self.k = out_size[0] / float(source_size[0])  # source px -> output px
        self.timelines = build_timelines(results["tracks"])
        self.shots = results["shots"]
        self.cameras = cameras
        self.minimap = PitchCanvas(int(self.out_w * 0.25))
        # Kit legend only when kits were actually grouped; otherwise the default palette would look like two teams.
        self.kits_resolved = ((results.get("metrics") or {}).get("team_activity") or {}).get("status") == "resolved"
        self.calibrated_any = any(c.H and any(h is not None for h in c.H) for c in cameras.values())

    def shot_at(self, t: float) -> dict:
        for s in self.shots:
            if s["start_seconds"] - 1e-6 <= t < s["end_seconds"]:
                return s
        return self.shots[-1]

    def state(self, t: float) -> FrameState:
        shot = self.shot_at(t)
        cam = self.cameras.get(shot["shot_id"])
        H = cam.at(t) if cam else None
        players = []
        for tl in self.timelines.get(shot["shot_id"], []):
            st = tl.at(t)
            if st is not None:
                players.append((tl, st[0], st[1]))
        return FrameState(t, shot, players, H)

    # -- layers
    def draw(self, frame: np.ndarray, st: FrameState, show_minimap: bool = True) -> np.ndarray:
        k = self.k
        out = frame.copy()
        Hs = None  # pitch <- output px
        Hinv = None  # output px <- pitch
        if st.H is not None:
            S = np.diag([1 / k, 1 / k, 1.0])
            Hs = st.H @ S
            try:
                Hinv = np.linalg.inv(Hs)
            except np.linalg.LinAlgError:
                Hs = Hinv = None
        feet = {}
        for tl, box, pxy in st.players:
            b = box * k
            feet[tl.track_id] = (np.array([(b[0] + b[2]) / 2, b[3]]), b, pxy)

        # team hulls (image space)
        for team in ("team_a", "team_b"):
            pts = [f for (tl, _, _), f in zip(st.players, feet.values()) if tl.team == team]
            fp = np.array([p[0] for p in pts]) if pts else np.zeros((0, 2))
            if Hs is not None and len(pts) >= 4:  # drop a far outlier (e.g. goalkeeper)
                pm = np.array([p[2] for p in pts])
                okm = np.all(np.isfinite(pm), axis=1)
                if okm.sum() >= 4:
                    med = np.median(pm[okm], axis=0)
                    keep = ~okm | (np.linalg.norm(pm - med, axis=1) < 32)
                    fp = fp[keep]
            if len(fp) >= 3:
                hull = cv2.convexHull(fp.astype(np.float32)).astype(np.int32)
                layer = out.copy()
                cv2.fillPoly(layer, [hull], self.palette[team], cv2.LINE_AA)
                cv2.addWeighted(layer, 0.13, out, 0.87, 0, out)
                cv2.polylines(out, [hull], True, self.palette[team], 1, cv2.LINE_AA)

        # trails
        for tl, _, _ in st.players:
            ts, boxes, pitch = tl.history(st.t, TRAIL_S)
            if len(ts) < 2:
                continue
            if Hinv is not None and np.all(np.isfinite(pitch)):
                img_pts = cv2.perspectiveTransform(pitch.reshape(-1, 1, 2), Hinv).reshape(-1, 2)
                # anchor the newest point to the current interpolated footpoint
                img_pts = np.vstack([img_pts, feet[tl.track_id][0]])
            else:
                img_pts = np.stack([(boxes[:, 0] + boxes[:, 2]) / 2 * k, boxes[:, 3] * k], 1)
                img_pts = np.vstack([img_pts, feet[tl.track_id][0]])
            if len(img_pts) >= 3:  # light smoothing of detector jitter
                sm = img_pts.copy()
                sm[1:-1] = (img_pts[:-2] + 2 * img_pts[1:-1] + img_pts[2:]) / 4
                img_pts = sm
            c = self.palette.get(tl.team, NEUTRAL)
            n = len(img_pts)
            for i in range(1, n):
                a = i / n
                col = tuple(int(v * a + 40 * (1 - a)) for v in c)
                cv2.line(out, tuple(img_pts[i - 1].astype(int)), tuple(img_pts[i].astype(int)), col, max(1, int(3 * a)), cv2.LINE_AA)

        # glow rings
        glow = np.zeros_like(out)
        rings = []
        for tl, _, _ in st.players:
            foot, b, pxy = feet[tl.track_id]
            poly = ring_polygon(Hinv, pxy, foot, b[2] - b[0])
            c = self.palette.get(tl.team, NEUTRAL)
            cv2.polylines(glow, [poly], True, c, max(4, int(0.25 * (b[2] - b[0]))), cv2.LINE_AA)
            rings.append((poly, c))
        if rings:
            small = cv2.resize(glow, (glow.shape[1] // 2, glow.shape[0] // 2), interpolation=cv2.INTER_AREA)
            glow = cv2.resize(cv2.GaussianBlur(small, (0, 0), 2.5), (glow.shape[1], glow.shape[0]), interpolation=cv2.INTER_LINEAR)
            out = cv2.add(out, (glow * 0.9).astype(np.uint8))
            layer = out.copy()
            for poly, c in rings:
                cv2.fillPoly(layer, [poly], c, cv2.LINE_AA)
            cv2.addWeighted(layer, 0.28, out, 0.72, 0, out)
            for poly, c in rings:
                cv2.polylines(out, [poly], True, (255, 255, 255), 1, cv2.LINE_AA)
                cv2.polylines(out, [poly], True, c, 2, cv2.LINE_AA)

        # number tags (only agreed reads)
        for tl, _, _ in st.players:
            if tl.number is None:
                continue
            foot, b, _ = feet[tl.track_id]
            c = self.palette.get(tl.team, NEUTRAL)
            h = b[3] - b[1]
            s = float(np.clip(h / 120, 0.42, 0.75))
            pill(out, f"{tl.number}", foot[0], b[1] - 8, c, text_colour_for(c), scale=s, thick=1)

        # HUD
        self._hud(out, st)
        if show_minimap and st.shot.get("quality") != "unusable":
            self._minimap(out, st, Hs)
        return out

    def _hud(self, out, st: FrameState):
        shot = st.shot
        idx = next((i for i, s in enumerate(self.shots) if s["shot_id"] == shot["shot_id"]), 0) + 1
        # top-left brand + clock
        x, y = 22, 22
        clock = f"{int(st.t // 60):02d}:{int(st.t % 60):02d}"
        cv2.rectangle(out, (x, y), (x + 128, y + 34), INK, -1)
        cv2.rectangle(out, (x, y), (x + 8, y + 34), LIME, -1)
        cv2.putText(out, "SPORTIQ", (x + 16, y + 24), FONT_B, 0.62, WHITE, 1, cv2.LINE_AA)
        cv2.rectangle(out, (x + 128, y), (x + 206, y + 34), (52, 48, 44), -1)
        cv2.putText(out, clock, (x + 140, y + 24), FONT, 0.6, WHITE, 1, cv2.LINE_AA)
        # legend
        lx = x + 220
        if not self.kits_resolved:
            cv2.rectangle(out, (lx, y), (lx + 168, y + 34), (52, 48, 44), -1)
            cv2.circle(out, (lx + 14, y + 16), 6, NEUTRAL, -1, cv2.LINE_AA)
            cv2.putText(out, "KITS UNRESOLVED", (lx + 26, y + 22), FONT, 0.46, WHITE, 1, cv2.LINE_AA)
        for team, label in ((("team_a", "KIT A"), ("team_b", "KIT B")) if self.kits_resolved else ()):
            c = self.palette[team]
            cv2.rectangle(out, (lx, y), (lx + 86, y + 34), (52, 48, 44), -1)
            cv2.rectangle(out, (lx, y + 30), (lx + 86, y + 34), c, -1)
            cv2.circle(out, (lx + 14, y + 16), 6, c, -1, cv2.LINE_AA)
            cv2.putText(out, label, (lx + 26, y + 22), FONT, 0.46, WHITE, 1, cv2.LINE_AA)
            lx += 92

        # lower third on shot change
        since = st.t - shot["start_seconds"]
        kind = {"wide": "WIDE CAMERA", "medium_or_unknown": "CLOSER CAMERA", "close_up_or_non_pitch": "CLOSE-UP / REPLAY"}.get(shot["shot_type"], shot["shot_type"].upper())
        if since < LOWER_THIRD_S and st.t > TITLE_S:
            slide = min(1.0, since / 0.3)
            w = 360
            x0 = int(-w + slide * (w + 22))
            y0 = self.out_h - 92
            cv2.rectangle(out, (x0, y0), (x0 + w, y0 + 52), INK, -1)
            cv2.rectangle(out, (x0, y0), (x0 + 6, y0 + 52), LIME, -1)
            cv2.putText(out, f"SHOT {idx}", (x0 + 18, y0 + 22), FONT_B, 0.6, LIME, 1, cv2.LINE_AA)
            cv2.putText(out, kind, (x0 + 18, y0 + 44), FONT, 0.52, WHITE, 1, cv2.LINE_AA)
            n = len(st.players)
            cv2.putText(out, f"{n} tracked" if shot.get("quality") != "unusable" else "tracking off", (x0 + 230, y0 + 32), FONT, 0.5, (190, 190, 190), 1, cv2.LINE_AA)
        if shot.get("quality") == "unusable":
            left_out = (shot.get("user_correction") or {}).get("use") is False
            msg = "No player overlay: shot left out by the user" if left_out else "No player overlay: close-up or replay"
            (tw, _), _ = cv2.getTextSize(msg, FONT, 0.5, 1)
            cv2.rectangle(out, (self.out_w - tw - 44, 22), (self.out_w - 22, 56), INK, -1)
            cv2.putText(out, msg, (self.out_w - tw - 33, 45), FONT, 0.5, (200, 200, 200), 1, cv2.LINE_AA)

    def _minimap(self, out, st: FrameState, Hs):
        mm = self.minimap
        x0 = self.out_w - mm.w - 22
        y0 = self.out_h - mm.h - 22 - 22
        if Hs is None:
            if not self.calibrated_any:
                return
            # calibrated elsewhere but not here: say so instead of guessing
            msg = "Mini-map: shot not calibrated"
            cv2.rectangle(out, (x0, self.out_h - 56), (self.out_w - 22, self.out_h - 22), INK, -1)
            cv2.putText(out, msg, (x0 + 10, self.out_h - 33), FONT, 0.45, (200, 200, 200), 1, cv2.LINE_AA)
            return
        view = camera_view_polygon(Hs, self.out_w, self.out_h)
        players = [(tl.team, tl.number, pxy) for tl, _, pxy in st.players]
        board = mm.render(players, self.palette, view)
        panel = out[y0 - 4:y0 + mm.h + 22, x0 - 4:x0 + mm.w + 4]
        dark = np.full_like(panel, INK)
        cv2.addWeighted(dark, 0.75, panel, 0.25, 0, panel)
        out[y0:y0 + mm.h, x0:x0 + mm.w] = board
        cv2.rectangle(out, (x0 - 1, y0 - 1), (x0 + mm.w, y0 + mm.h), (90, 90, 90), 1)
        cv2.putText(out, "PITCH MAP  zones: nearest visible player", (x0 + 2, y0 + mm.h + 15), FONT, 0.36, (205, 205, 205), 1, cv2.LINE_AA)

    # -- title card
    def title_card(self, frame: np.ndarray, t: float, stats: list[str], subtitle: str) -> np.ndarray:
        a = 1.0 if t < TITLE_S - 0.6 else max(0.0, (TITLE_S - t) / 0.6)
        bg = cv2.GaussianBlur(frame, (0, 0), 12)
        bg = (bg * 0.35).astype(np.uint8)
        card = bg.copy()
        cx = 80
        grow = min(1.0, t / 0.5)
        cv2.rectangle(card, (cx, 250), (cx + int(10 + 260 * grow), 256), LIME, -1)
        cv2.putText(card, "SPORTIQ", (cx, 230), FONT_B, 2.2, WHITE, 3, cv2.LINE_AA)
        cv2.putText(card, subtitle, (cx, 300), FONT, 0.9, (230, 230, 230), 1, cv2.LINE_AA)
        for i, line in enumerate(stats):
            ap = min(1.0, max(0.0, (t - 0.3 - 0.15 * i) / 0.3))
            if ap <= 0:
                continue
            col = tuple(int(v * ap) for v in (210, 210, 210))
            cv2.putText(card, line, (cx, 360 + 38 * i), FONT, 0.75, col, 1, cv2.LINE_AA)
        cv2.putText(card, "Computer-vision estimates from uploaded footage. Not official match data.",
                    (cx, self.out_h - 50), FONT, 0.5, (150, 150, 150), 1, cv2.LINE_AA)
        return cv2.addWeighted(card, a, frame, 1 - a, 0)


def _choose_snapshot_time(renderer: BroadcastRenderer) -> float | None:
    best = None
    for s in renderer.shots:
        cam = renderer.cameras.get(s["shot_id"])
        if not cam or s.get("quality") == "unusable":
            continue
        for t, H in zip(cam.ts, cam.H):
            if H is None:
                continue
            st = renderer.state(t)
            n = sum(1 for _, _, p in st.players if np.all(np.isfinite(p)))
            teams = {tl.team for tl, _, _ in st.players}
            score = n + (3 if {"team_a", "team_b"} <= teams else 0)
            if best is None or score > best[0]:
                best = (score, t)
    return None if best is None else best[1]


def tactical_snapshot(renderer: BroadcastRenderer, frame_overlay: np.ndarray, st: FrameState, path: Path, footnote: str) -> dict:
    W, H = 1920, 1080
    canvas = np.zeros((H, W, 3), np.uint8)
    canvas[:] = (22, 19, 17)
    cv2.rectangle(canvas, (0, 0), (W, 96), (30, 27, 24), -1)
    cv2.rectangle(canvas, (60, 40), (68, 72), LIME, -1)
    cv2.putText(canvas, "TACTICAL SNAPSHOT", (84, 70), FONT_B, 1.1, WHITE, 2, cv2.LINE_AA)
    idx = next((i for i, s in enumerate(renderer.shots) if s["shot_id"] == st.shot["shot_id"]), 0) + 1
    clock = f"{int(st.t // 60):02d}:{int(st.t % 60):02d}.{int((st.t % 1) * 10)}"
    cv2.putText(canvas, f"{clock}   SHOT {idx}", (W - 360, 68), FONT, 0.8, (200, 200, 200), 1, cv2.LINE_AA)
    # left: broadcast frame
    fw = 1100
    fh = int(frame_overlay.shape[0] * fw / frame_overlay.shape[1])
    canvas[130:130 + fh, 60:60 + fw] = cv2.resize(frame_overlay, (fw, fh), interpolation=cv2.INTER_AREA)
    # right: tactical board
    board_w = 680
    pc = PitchCanvas(board_w, margin=14)
    S = np.diag([1 / renderer.k, 1 / renderer.k, 1.0])
    Hs = st.H @ S if st.H is not None else None
    view = camera_view_polygon(Hs, renderer.out_w, renderer.out_h) if Hs is not None else None
    players = [(tl.team, tl.number, p) for tl, _, p in st.players]
    board = pc.render(players, renderer.palette, view)
    bx, by = W - board_w - 60, 130
    canvas[by:by + pc.h, bx:bx + board_w] = board
    cv2.putText(canvas, "Top-down view (calibrated shot)", (bx, by + pc.h + 34), FONT, 0.6, (210, 210, 210), 1, cv2.LINE_AA)
    # team shape stats (visible players only)
    shape = {}
    y = by + pc.h + 80
    for team, label in (("team_a", "Kit A"), ("team_b", "Kit B")):
        pts = np.array([p for tl, _, p in st.players if tl.team == team and np.all(np.isfinite(p))])
        c = renderer.palette[team]
        cv2.circle(canvas, (bx + 10, y - 7), 9, c, -1, cv2.LINE_AA)
        if len(pts) >= 3:
            width = float(np.ptp(pts[:, 1]))
            depth = float(np.ptp(pts[:, 0]))
            shape[team] = {"visible_players": int(len(pts)), "width_m": round(width, 1), "depth_m": round(depth, 1)}
            txt = f"{label}:  {len(pts)} visible   width {width:.0f} m   depth {depth:.0f} m"
        else:
            shape[team] = {"visible_players": int(len(pts)), "width_m": None, "depth_m": None}
            txt = f"{label}:  {len(pts)} visible   shape needs 3+ players"
        cv2.putText(canvas, txt, (bx + 30, y), FONT, 0.62, WHITE, 1, cv2.LINE_AA)
        y += 42
    cv2.putText(canvas, "Width/depth span the players in shot only; players off camera are unknown.",
                (bx, y + 6), FONT, 0.46, (160, 160, 160), 1, cv2.LINE_AA)
    bottom = max(130 + fh, y + 6) + 70
    canvas = canvas[:bottom + 50]
    cv2.putText(canvas, footnote, (60, bottom + 15), FONT, 0.55, (150, 150, 150), 1, cv2.LINE_AA)
    cv2.imwrite(str(path), canvas)
    return {"timestamp_seconds": round(st.t, 3), "shot_id": st.shot["shot_id"], "team_shape_visible": shape}


def render_broadcast(
    source: Path,
    out_dir: Path,
    results: dict,
    team_colours: dict | None,
    cameras: dict[str, ShotCamera],
    source_size: tuple[int, int],
    source_fps: float,
    is_demo: bool = False,
    check_cancel=None,
    on_progress=None,
) -> dict:
    """Render broadcast.webm (+ tactical_snapshot.png when a shot is calibrated).

    on_progress(seconds) is told how far into the clip rendering has got.
    """
    palette = team_palette(team_colours)
    out_w = min(1280, source_size[0])
    out_h = int(round(source_size[1] * out_w / source_size[0])) // 2 * 2
    fps = float(min(12.5, source_fps or 12.5))
    renderer = BroadcastRenderer(results, palette, (out_w, out_h), source_size, cameras)
    snap_t = _choose_snapshot_time(renderer)
    writer = AnnotatedVideoWriter(out_dir / "broadcast", fps, (out_w, out_h), threaded=True)
    jm = (results.get("metrics", {}).get("jersey_numbers") or {}).get("value") or {}
    stable = sum(1 for r in results["tracks"] if r.get("stable"))
    stats = [
        f"{len(results['shots'])} camera shots detected",
        f"{stable} track segments (one player can have several)",
        f"{len(jm.get('groups') or [])} shirt numbers read (multi-frame agreement)" if jm else "Shirt numbers: not read",
        "Pitch view: calibrated" + (" (demo geometry)" if is_demo else "") if renderer.calibrated_any else "Pitch view: not calibrated",
    ]
    subtitle = "Broadcast view  |  synthetic demo clip" if is_demo else "Broadcast view"
    footnote = ("Synthetic, rights-cleared demo clip. " if is_demo else "") + "SportIQ OpenCV estimates; not official match data."
    result: dict = {}
    try:
        _render_loop(renderer, writer, source, out_dir, fps, (out_w, out_h), source_fps, snap_t, stats, subtitle, footnote, check_cancel, on_progress, result)
    finally:
        writer.close()
    snap, frames = result.get("snap"), result.get("frames", 0)
    return {
        "renderer": f"sportiq-broadcast {RENDER_VERSION}",
        "path": writer.path,
        "codec": writer.codec,
        "fps": fps,
        "frames": frames,
        "size": [out_w, out_h],
        "snapshot": snap,
        "palette_bgr": {k: list(v) for k, v in palette.items()},
    }


def _render_loop(renderer, writer, source, out_dir, fps, out_size, source_fps, snap_t, stats, subtitle, footnote, check_cancel, on_progress, result):
    out_w, out_h = out_size
    snap = None
    frames = 0
    for f in sample_frames(source, fps, out_w, source_fps):
        if check_cancel and f.index % 30 == 0:
            check_cancel()
        if on_progress and f.index % 15 == 0:
            on_progress(f.timestamp_seconds)
        img = f.image
        if img.shape[1] != out_w or img.shape[0] != out_h:
            img = cv2.resize(img, (out_w, out_h), interpolation=cv2.INTER_AREA)
        st = renderer.state(f.timestamp_seconds)
        frame = renderer.draw(img, st)
        if snap_t is not None and snap is None and f.timestamp_seconds >= snap_t - 1e-3:
            snap = tactical_snapshot(renderer, renderer.draw(img, st, show_minimap=False), st, out_dir / "tactical_snapshot.png", footnote)
        if f.timestamp_seconds < TITLE_S:
            frame = renderer.title_card(frame, f.timestamp_seconds, stats, subtitle)
        writer.write(frame)
        frames += 1
        result["snap"], result["frames"] = snap, frames
