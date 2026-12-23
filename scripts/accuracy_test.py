"""Measure how well SportIQ finds people on real footage it was not developed on.

Three steps, all local:

  prepare  take evenly spaced frames from a clip, chosen by time only
  mark     open a page on this computer where a person clicks everyone on the pitch, once each
  score    run the app's own detector on the same frames and compare it with the clicks

The marks must be a person's own work. The marking page never shows what SportIQ found, and `score` gives no
numbers until every frame is marked or skipped, so the answers can't lean towards the detector.

Frames go to the git-ignored data/accuracy/. Marks (click positions and frame checksums, no pictures) go to
data/annotations/<name>.marks.json. Results go to docs/evaluation_real_detection.json.

This tests finding people in single frames only: whether SportIQ's boxes hold the people who are there, not how
tightly they fit. It says nothing about tracking, kit groups or shirt numbers.

Usage (from repo root, with the CV service's venv):
  services/cv/.venv/Scripts/python scripts/accuracy_test.py prepare path/to/clip.webm --name my_clip --frames 15
      (--start and --end, in seconds, keep to the part with play in a long broadcast)
  services/cv/.venv/Scripts/python scripts/accuracy_test.py mark my_clip [another_clip ...]
  services/cv/.venv/Scripts/python scripts/accuracy_test.py score my_clip [another_clip ...]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "cv"))

from app.config import load_settings  # noqa: E402
from app.pipeline.detection import build_detector, filter_detections  # noqa: E402
from app.pipeline.media import inspect_media  # noqa: E402
from app.pipeline.sampling import resize_to_width  # noqa: E402

FRAMES_DIR = ROOT / "data" / "accuracy"
MARKS_DIR = ROOT / "data" / "annotations"
OUTPUT = ROOT / "docs" / "evaluation_real_detection.json"
PAGE = Path(__file__).with_name("accuracy_marker.html")
SCHEMA = "sportiq-person-marks/2"
IGNORE_OVERLAP = 0.5  # a box mostly inside an "unsure" area counts neither for nor against
MIN_AREA_FRAC = 0.00012  # same smallest box as pipeline/runner.py
MAX_MARKS = 200
NAME = re.compile(r"^[a-z0-9_]{1,40}$")


# ---------- comparing boxes and clicks ----------

def holds(box, point) -> bool:
    return box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]


def covered(box, area) -> float:
    """Share of `box` that lies inside `area`."""
    iw = min(box[2], area[2]) - max(box[0], area[0])
    ih = min(box[3], area[3]) - max(box[1], area[1])
    return max(0.0, iw) * max(0.0, ih) / max(1e-9, (box[2] - box[0]) * (box[3] - box[1]))


def pair_up(people, boxes) -> list[tuple[int, int]]:
    """Pair boxes with clicked people, at most one of each, so that as many people as possible are found.

    A box can only be paired with a click inside it. Where there is a choice, the click nearest the box's chest wins.
    Returns (box index, person index) pairs.
    """
    pairs = []
    if people and boxes:
        cost = np.full((len(boxes), len(people)), 1e6)
        for i, b in enumerate(boxes):
            w, h = max(1e-9, b[2] - b[0]), max(1e-9, b[3] - b[1])
            for j, p in enumerate(people):
                if holds(b, p):
                    cost[i, j] = abs((p[0] - b[0]) / w - 0.5) + abs((p[1] - b[1]) / h - 0.3)
        for i, j in zip(*linear_sum_assignment(cost)):
            if cost[i, j] < 1e6:
                pairs.append((int(i), int(j)))
    return pairs


def match_frame(people, unsure, boxes):
    """Returns "right", "wrong" or "ignored" for each box, and the index set of people who were found."""
    verdicts, found = ["wrong"] * len(boxes), set()
    for i, j in pair_up(people, boxes):
        verdicts[i] = "right"
        found.add(j)
    for i, b in enumerate(boxes):
        if verdicts[i] == "wrong" and any(covered(b, u) >= IGNORE_OVERLAP for u in unsure):
            verdicts[i] = "ignored"
    return verdicts, found


def rates(right: int, wrong: int, missed: int) -> dict:
    """Precision, recall and F1. A rate with nothing to divide by is null, not 0."""
    p = right / (right + wrong) if right + wrong else None
    r = right / (right + missed) if right + missed else None
    f1 = None if p is None or r is None else (2 * p * r / (p + r) if p + r else 0.0)
    return {k: None if v is None else round(v, 4) for k, v in (("precision", p), ("recall", r), ("f1", f1))}


def spread(counts: np.ndarray, rounds: int = 2000) -> dict:
    """95% range of precision and recall when the frames are drawn again at random (fixed seed)."""
    if len(counts) < 2:
        return {"precision": None, "recall": None}
    draws = counts[np.random.default_rng(0).integers(0, len(counts), (rounds, len(counts)))].sum(axis=1).astype(float)
    out = {}
    for key, other in (("precision", 1), ("recall", 2)):
        total = draws[:, 0] + draws[:, other]
        vals = draws[total > 0, 0] / total[total > 0]
        out[key] = [round(float(v), 4) for v in np.percentile(vals, [2.5, 97.5])] if len(vals) else None
    return out


def summarise(frames: list[dict]) -> dict:
    """Results for marked frames. Each has `people` (clicks), `unsure` (areas) and `boxes` (what the detector gave)."""
    counts, ignored, crowded = [], 0, 0
    for f in frames:
        verdicts, found = match_frame(f["people"], f["unsure"], f["boxes"])
        counts.append((len(found), verdicts.count("wrong"), len(f["people"]) - len(found)))
        ignored += verdicts.count("ignored")
        crowded += sum(sum(holds(b, p) for p in f["people"]) > 1 for b in f["boxes"])
    arr = np.array(counts, int).reshape(-1, 3)
    right, wrong, missed = (int(v) for v in arr.sum(axis=0))
    return {
        "frames": len(frames), "people_marked": right + missed, "found": right, "missed": missed, "wrong_boxes": wrong,
        "boxes_in_unsure_areas": ignored, "boxes_holding_several_people": crowded,
        **rates(right, wrong, missed), "range_95": spread(arr),
    }


# ---------- files ----------

def marks_path(name: str) -> Path:
    if not NAME.match(name):
        raise SystemExit("A name may use only lower-case letters, digits and underscores (at most 40).")
    return MARKS_DIR / f"{name}.marks.json"


def load_marks(name: str) -> dict:
    path = marks_path(name)
    if not path.is_file():
        raise SystemExit(f"No frames prepared for {name!r}; run `prepare` first.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise SystemExit(f"{path.name} is not a SportIQ marks file.")
    return data


def save_marks(name: str, data: dict) -> None:
    path = marks_path(name)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def prepare(clip: Path, name: str, count: int, start: float = 0.0, end: float | None = None) -> dict:
    if marks_path(name).exists():
        raise SystemExit(f"{name!r} is already prepared. Delete its marks file yourself if you really want to start again.")
    settings = load_settings()
    info = inspect_media(clip)
    end = info.duration_seconds if end is None else min(end, info.duration_seconds)
    if not 0 <= start < end:
        raise SystemExit("--start must come before --end, inside the clip.")
    # The middle of each of `count` equal stretches: by time only, so no frame is picked for being easy or hard.
    wanted = [start + (i + 0.5) * (end - start) / count for i in range(count)]
    out = FRAMES_DIR / name
    out.mkdir(parents=True, exist_ok=True)
    frames = []
    cap = cv2.VideoCapture(str(clip))
    try:
        for i, t in enumerate(wanted, 1):
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, image = cap.read()
            if not ok or image is None:
                raise SystemExit(f"Could not read a frame at {t:.1f} s. Choose an earlier --end.")
            image, _ = resize_to_width(image, settings.analysis_width)  # the size the app analyses
            file = f"{i:03d}.png"
            cv2.imwrite(str(out / file), image)
            h, w = image.shape[:2]
            frames.append({"file": file, "t": round(t, 2), "sha256": digest(out / file), "width": w, "height": h,
                           "status": "todo", "people": [], "unsure": []})
    finally:
        cap.release()
    data = {"schema": SCHEMA, "name": name, "clip": clip.name, "clip_sha256": digest(clip),
            "from_seconds": start, "to_seconds": round(end, 2), "frames": frames}
    MARKS_DIR.mkdir(parents=True, exist_ok=True)
    save_marks(name, data)
    return data


def clean_boxes(raw, width: int, height: int) -> list[list[float]]:
    """Boxes from the page, kept inside the frame. Raises ValueError on anything that isn't a box."""
    if not isinstance(raw, list) or len(raw) > MAX_MARKS:
        raise ValueError("bad box list")
    out = []
    for b in raw:
        if not isinstance(b, list) or len(b) != 4 or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in b):
            raise ValueError("bad box")
        if not all(np.isfinite(b)):
            raise ValueError("bad box")
        x1, x2 = (round(min(max(float(v), 0.0), width), 1) for v in (b[0], b[2]))
        y1, y2 = (round(min(max(float(v), 0.0), height), 1) for v in (b[1], b[3]))
        if x2 - x1 < 2 or y2 - y1 < 2:
            raise ValueError("box too small")
        out.append([x1, y1, x2, y2])
    return out


def clean_points(raw, width: int, height: int) -> list[list[float]]:
    """Clicks from the page. Raises ValueError on anything that isn't a point inside the frame."""
    if not isinstance(raw, list) or len(raw) > MAX_MARKS:
        raise ValueError("bad point list")
    for p in raw:
        if not isinstance(p, list) or len(p) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in p):
            raise ValueError("bad point")
        if not (0 <= p[0] <= width and 0 <= p[1] <= height):  # also refuses NaN
            raise ValueError("point outside the frame")
    return [[round(float(v), 1) for v in p] for p in raw]


def apply_update(data: dict, body: dict) -> None:
    """Store one frame's marks from the page."""
    i = body.get("index")
    if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(data["frames"]):
        raise ValueError("no such frame")
    if body.get("status") not in {"todo", "done", "skipped"}:
        raise ValueError("bad status")
    f = data["frames"][i]
    people = clean_points(body.get("people"), f["width"], f["height"])
    unsure = clean_boxes(body.get("unsure"), f["width"], f["height"])
    f.update(status=body["status"], people=people, unsure=unsure)


# ---------- marking page ----------

def local_server(port: int, page: Path, state, files: set[str], update) -> ThreadingHTTPServer:
    """Serve one marking page to this computer only.

    `state()` gives the page its data, `files` are the pictures it may load (paths under FRAMES_DIR), and
    `update(body)` stores one change, raising ValueError on a bad one.
    """
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, kind: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, value) -> None:
            self._send(code, json.dumps(value).encode(), "application/json")

        def _local(self) -> bool:
            """Only this computer's own page: other sites can't reach it by pointing a name here."""
            port_ = self.server.server_address[1]
            return self.headers.get("Host") in {f"127.0.0.1:{port_}", f"localhost:{port_}"}

        def do_GET(self) -> None:
            path = self.path.split("?")[0]
            if not self._local():
                self._json(403, {"error": "local use only"})
            elif path == "/":
                self._send(200, page.read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/marks":
                with lock:
                    body = json.dumps(state()).encode()
                self._send(200, body, "application/json")
            elif path.startswith("/frames/") and path[8:] in files:
                self._send(200, (FRAMES_DIR / path[8:]).read_bytes(), "image/png")
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self) -> None:
            # A custom header can't be sent from another site without a CORS check, which this server never grants.
            if not self._local() or self.headers.get("X-SportIQ-Marks") != "1" or self.path != "/api/frame":
                return self._json(403, {"error": "local use only"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 200_000:
                    raise ValueError("bad size")
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError("bad body")
                with lock:
                    update(body)
            except (ValueError, TypeError) as e:
                return self._json(400, {"error": str(e)})
            self._json(200, {"saved": True})

        def log_message(self, *args) -> None:
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def pick(order: list, body: dict):
    """The entry of `order` that the page's `index` points at."""
    at = body.get("index")
    if isinstance(at, bool) or not isinstance(at, int) or not 0 <= at < len(order):
        raise ValueError("no such frame")
    return order[at]


def make_server(names: list[str], port: int) -> ThreadingHTTPServer:
    """One page for all the named clips, their frames one after another."""
    sets = {n: load_marks(n) for n in names}
    order = [(n, i) for n, s in sets.items() for i in range(len(s["frames"]))]
    files = {f"{n}/{f['file']}" for n, s in sets.items() for f in s["frames"]}

    def state() -> dict:
        return {"frames": [{**sets[n]["frames"][i], "file": f"{n}/{sets[n]['frames'][i]['file']}"} for n, i in order]}

    def update(body: dict) -> None:
        name, i = pick(order, body)
        apply_update(sets[name], {**body, "index": i})
        save_marks(name, sets[name])

    return local_server(port, PAGE, state, files, update)


# ---------- scoring ----------

def draw_review(image, frame: dict, boxes, path: Path) -> None:
    """Right boxes in green, wrong in red, ignored and unsure in grey; missed people as yellow dots, found as green."""
    colours = {"right": (80, 200, 80), "wrong": (60, 60, 230), "ignored": (150, 150, 150)}
    verdicts, found = match_frame(frame["people"], frame["unsure"], boxes)
    for b, v in [(b, "ignored") for b in frame["unsure"]] + list(zip(boxes, verdicts)):
        cv2.rectangle(image, (round(b[0]), round(b[1])), (round(b[2]), round(b[3])), colours[v], 2)
    for i, (x, y) in enumerate(frame["people"]):
        cv2.circle(image, (round(x), round(y)), 5, colours["right"] if i in found else (0, 215, 255), -1)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), image)


def score(names: list[str], detector=None) -> dict:
    settings = load_settings()
    sets = [load_marks(n) for n in names]
    for s in sets:
        left = sum(f["status"] == "todo" for f in s["frames"])
        if left:
            raise SystemExit(f"{s['name']}: {left} of {len(s['frames'])} frames still to mark. No numbers until all are done.")
        if not any(f["status"] == "done" for f in s["frames"]):
            raise SystemExit(f"{s['name']}: every frame was skipped, so there is nothing to score.")
    detector = detector or build_detector(settings.detector, settings.onnx_model_path, settings.yolox_model_path, settings.yolox_scale)
    threshold = settings.detector_confidence
    clips, everything = [], []
    for s in sets:
        frames = []
        for f in s["frames"]:
            if f["status"] != "done":
                continue
            path = FRAMES_DIR / s["name"] / f["file"]
            if not path.is_file() or digest(path) != f["sha256"]:
                raise SystemExit(f"{s['name']}: {f['file']} is missing or is not the frame that was marked.")
            image = cv2.imread(str(path))
            min_area = MIN_AREA_FRAC * image.shape[0] * image.shape[1]
            boxes = [list(d.bbox_xyxy) for d in filter_detections(detector.predict(image), threshold, min_area)]
            frames.append({"people": f["people"], "unsure": f["unsure"], "boxes": boxes})
            draw_review(image, f, boxes, FRAMES_DIR / s["name"] / "review" / f["file"])
        everything += frames
        clips.append({"name": s["name"], "clip": s["clip"], "clip_sha256": s["clip_sha256"],
                      "marks_sha256": digest(marks_path(s["name"])),
                      "frames_skipped": sum(f["status"] == "skipped" for f in s["frames"]), **summarise(frames)})
    return {
        "what": "People found in single frames of real footage SportIQ was not developed on, against one click per person made by a person",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "detector": {"name": detector.name, "version": detector.version, "confidence_threshold": threshold,
                     "analysis_width": settings.analysis_width},
        "method": {"right": "a box with a clicked person inside it, one box per person and one person per box",
                   "not_measured": "how tightly boxes fit; average precision",
                   "unsure_areas": "boxes mostly inside one count neither for nor against",
                   "range_95": "frames drawn again at random 2,000 times; frames of one clip are alike, so the real spread is wider"},
        "overall": summarise(everything),
        "clips": clips,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("clip", type=Path)
    p.add_argument("--name", required=True)
    p.add_argument("--frames", type=int, default=15)
    p.add_argument("--start", type=float, default=0.0)
    p.add_argument("--end", type=float)
    m = sub.add_parser("mark")
    m.add_argument("names", nargs="+")
    m.add_argument("--port", type=int, default=8010)
    s = sub.add_parser("score")
    s.add_argument("names", nargs="+")
    s.add_argument("--out", type=Path, default=OUTPUT)
    a = ap.parse_args()
    if a.step == "prepare":
        if not 1 <= a.frames <= 200:
            raise SystemExit("--frames must be 1 to 200.")
        data = prepare(a.clip, a.name, a.frames, a.start, a.end)
        print(f"{len(data['frames'])} frames ready. Next: accuracy_test.py mark {a.name}")
    elif a.step == "mark":
        server = make_server(a.names, a.port)
        print(f"Mark the people at http://127.0.0.1:{a.port}/ (Ctrl+C to stop; every change is saved)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    else:
        result = score(a.names)
        a.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result["overall"], indent=2))


if __name__ == "__main__":
    main()
