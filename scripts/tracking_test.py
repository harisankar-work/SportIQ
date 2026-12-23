"""Measure how well SportIQ keeps hold of the same person through a shot, on footage it was not developed on.

Three steps, all local. They start from frames a person has already marked with scripts/accuracy_test.py:

  prepare  take 5-second pieces that start at those frames, and draw a few of the marked people by lot
  mark     open a page on this computer where a person follows each of them, one click a second
  score    run the app's own analysis on the same pictures and see which track segment each person was given

The clicks must be a person's own work. The page never shows what SportIQ found, and `score` gives no numbers
until everyone drawn has been followed or skipped.

Pictures go to the git-ignored data/accuracy/. Clicks go to data/annotations/<name>.follow.json. Results go to
docs/evaluation_real_tracking.json.

Only a few people per piece are followed, so this can't count tracks on nobody, and it is not HOTA, IDF1 or MOTA.
It measures the share of a person's time held by one track segment (identity recall), and how often that changes.

Usage (from repo root, with the CV service's venv):
  services/cv/.venv/Scripts/python scripts/tracking_test.py prepare path/to/clip.webm --name my_clip --cuts 003.png
      (--cuts: marked frames followed by a camera cut within five seconds, seen by eye)
  services/cv/.venv/Scripts/python scripts/tracking_test.py mark my_clip [another_clip ...]
  services/cv/.venv/Scripts/python scripts/tracking_test.py score my_clip [another_clip ...]
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import random
import sys
import tempfile
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

sys.path.insert(0, str(Path(__file__).resolve().parent))
import accuracy_test as at  # noqa: E402

from app.pipeline import runner  # noqa: E402
from app.pipeline.media import MediaInfo  # noqa: E402
from app.pipeline.sampling import SampledFrame, resize_to_width  # noqa: E402
from app.pipeline.shot_detection import ShotSegmenter  # noqa: E402
from app.storage.repository import Repository, new_id  # noqa: E402

OUTPUT = at.ROOT / "docs" / "evaluation_real_tracking.json"
PAGE = Path(__file__).with_name("tracking_marker.html")
SCHEMA = "sportiq-follow-marks/1"
SECONDS = 5  # length of a piece; the person is clicked once a second
FPS = 5  # pictures a second, the app's own default
HIDDEN = "hidden"  # the person can't be seen at that moment


# ---------- comparing clicks and track segments ----------

def follow(people: list[list], boxes: list[list[tuple[str, list[float]]]]) -> tuple[list[list], int]:
    """Which track segment each followed person was on at each check.

    `people` holds each person's clicks (a point, or HIDDEN), one per check. `boxes` holds, per check, the
    (track id, box) pairs SportIQ gave. Returns, per person, a track id, None (in view, but on no track) or
    HIDDEN for each check; and how many clicks lay in more than one box, where the pairing had to choose.
    """
    out, several = [list(p) for p in people], 0
    for c, given in enumerate(boxes):
        seen = [i for i, p in enumerate(people) if p[c] != HIDDEN]
        points = [people[i][c] for i in seen]
        several += sum(sum(at.holds(b, p) for _, b in given) > 1 for p in points)
        for i in seen:
            out[i][c] = None
        for b, p in at.pair_up(points, [b for _, b in given]):
            out[seen[p]][c] = given[b][0]
    return out, several


def tally(ids: list[list]) -> dict:
    """Counts for the people followed in one piece."""
    ids = [[t for t in p if t != HIDDEN] for p in ids]
    kept = [p for p in ids if len(p) >= 2]  # someone seen only once can't be lost
    tracks = sorted({t for p in kept for t in p if t is not None})
    # Each person gets one main track segment and each segment one person, whichever way holds the most checks.
    main = np.array([[p.count(t) for t in tracks] for p in kept]).reshape(len(kept), len(tracks))
    held = int(main[linear_sum_assignment(-main)].sum()) if tracks else 0
    changes = 0
    for p in kept:
        on = [t for t in p if t is not None]
        changes += sum(a != b for a, b in zip(on, on[1:]))
    return {
        "people": len(kept), "seen_too_briefly": len(ids) - len(kept), "checks": sum(map(len, kept)),
        "on_a_track": sum(t is not None for p in kept for t in p), "on_their_main_track": held,
        "track_changes": changes, "never_lost_or_changed": sum(len(set(p)) == 1 and p[0] is not None for p in kept),
        "never_on_a_track": sum(set(p) == {None} for p in kept),
        "tracks_holding_several_people": sum(sum(t in p for p in kept) > 1 for t in tracks),
    }


def add_up(rows: list[dict]) -> dict:
    total = {k: sum(r[k] for r in rows) for k in rows[0]}

    def share(a: str, b: str):
        return round(total[a] / total[b], 4) if total[b] else None  # nothing to divide by is null, not 0

    out = {"pieces": len(rows), **total, "found_share": share("on_a_track", "checks"),
           "identity_recall": share("on_their_main_track", "checks"),
           "never_lost_share": share("never_lost_or_changed", "people"), "identity_recall_range_95": None}
    if len(rows) > 1:
        a = np.array([(r["on_their_main_track"], r["checks"]) for r in rows], float)
        draws = a[np.random.default_rng(0).integers(0, len(a), (2000, len(a)))].sum(axis=1)
        vals = draws[draws[:, 1] > 0, 0] / draws[draws[:, 1] > 0, 1]
        if len(vals):
            out["identity_recall_range_95"] = [round(float(v), 4) for v in np.percentile(vals, [2.5, 97.5])]
    return out


# ---------- files ----------

def follow_path(name: str) -> Path:
    return at.marks_path(name).with_name(f"{name}.follow.json")


def load(name: str) -> dict:
    path = follow_path(name)
    if not path.is_file():
        raise SystemExit(f"Nothing prepared for {name!r}; run `prepare` first.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise SystemExit(f"{path.name} is not a SportIQ follow file.")
    return data


def save(name: str, data: dict) -> None:
    path = follow_path(name)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def pictures(name: str, piece: dict) -> list[Path]:
    return [at.FRAMES_DIR / name / piece["folder"] / f"{i:02d}.png" for i in range(SECONDS * FPS + 1)]


def digest_all(paths: list[Path]) -> str:
    return hashlib.sha256("".join(at.digest(p) for p in paths).encode()).hexdigest()


def read_piece(cap: cv2.VideoCapture, start: float, marked: np.ndarray, width: int) -> list[np.ndarray] | None:
    """The pictures of one piece, from the very picture that was marked, or None if the clip ends first."""
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, start - 0.3) * 1000)  # the stored time is rounded, so look around it
    images, n = [], 0
    for _ in range(round((SECONDS + 1.5) * fps)):
        ok, image = cap.read()
        if not ok or image is None:
            break
        if not images:
            image = resize_to_width(image, width)[0]
            if np.array_equal(image, marked):
                images.append(image)
            continue
        n += 1
        if n / fps + 1e-6 >= len(images) / FPS:
            images.append(resize_to_width(image, width)[0])
            if len(images) > SECONDS * FPS:
                return images
    if not images:
        raise SystemExit(f"The picture marked at {start} s was not found in the clip.")
    return None


def has_cut(images: list[np.ndarray]) -> bool:
    """What the app's own cut finder says. Only noted, never used to choose pieces: its mistakes are SportIQ's own."""
    seg = ShotSegmenter(sample_interval=1 / FPS)
    return any([seg.update(i / FPS, im) for i, im in enumerate(images)][1:])


def spread_out(items: list, count: int) -> list:
    """`count` of the items, evenly spaced through the list."""
    if len(items) <= count:
        return items
    return [items[int((i + 0.5) * len(items) / count)] for i in range(count)]


def prepare(clip: Path, name: str, count: int, people: int, cuts: list[str] = ()) -> dict:
    """`cuts` names the marked frames that a person saw a camera cut after, within the five seconds."""
    marks = at.load_marks(name)
    unknown = set(cuts) - {f["file"] for f in marks["frames"]}
    if unknown:
        raise SystemExit(f"--cuts names frames that don't exist: {sorted(unknown)}")
    if follow_path(name).exists():
        raise SystemExit(f"{name!r} is already prepared. Delete its follow file yourself if you really want to start again.")
    if at.digest(clip) != marks["clip_sha256"]:
        raise SystemExit(f"{clip.name} is not the clip those frames were marked on.")
    width = at.load_settings().analysis_width
    usable, left_out, disagreed = [], [], []
    cap = cv2.VideoCapture(str(clip))
    try:
        for f in marks["frames"]:
            if f["status"] != "done":
                continue
            why = f"fewer than {people} people marked" if len(f["people"]) < people else None
            images = None if why else read_piece(cap, f["t"], cv2.imread(str(at.FRAMES_DIR / name / f["file"])), width)
            if not why and images is None:
                why = "the clip ends first"
            elif not why:
                if has_cut(images) != (f["file"] in cuts):
                    disagreed.append(f["file"])
                why = "camera cut" if f["file"] in cuts else None
            if why:
                left_out.append({"file": f["file"], "why": why})
            else:
                usable.append((f, images))
    finally:
        cap.release()
    if not usable:
        raise SystemExit("No marked frame is followed by five seconds without a camera cut.")
    pieces = []
    for f, images in spread_out(usable, count):
        piece = {"start_frame": f["file"], "t": f["t"], "folder": f"follow_{Path(f['file']).stem}",
                 "width": f["width"], "height": f["height"], "sha256": "", "people": []}
        paths = pictures(name, piece)
        paths[0].parent.mkdir(parents=True, exist_ok=True)
        for p, image in zip(paths, images):
            cv2.imwrite(str(p), image)
        piece["sha256"] = digest_all(paths)
        # Drawn by lot from everyone marked, so nobody is picked for being easy or hard to follow.
        for point in random.Random(f"{name}/{f['file']}").sample(f["people"], people):
            piece["people"].append({"start": point, "status": "todo", "clicks": []})
        pieces.append(piece)
    data = {"schema": SCHEMA, "name": name, "clip": clip.name, "clip_sha256": marks["clip_sha256"], "seconds": SECONDS,
            "pictures_per_second": FPS, "left_out": left_out,
            "app_cut_finder_disagreed": disagreed,
            "usable_but_not_needed": [f["file"] for f, _ in usable if f["file"] not in {p["start_frame"] for p in pieces}],
            "pieces": pieces}
    save(name, data)
    return data


def apply_update(piece: dict, person: int, body: dict) -> None:
    """Store one person's clicks from the page."""
    clicks, status = body.get("clicks"), body.get("status")
    if not isinstance(clicks, list) or len(clicks) > SECONDS:
        raise ValueError("bad clicks")
    if status not in {"todo", "done", "skipped"} or (status == "done" and len(clicks) != SECONDS):
        raise ValueError("bad status")
    clean = [c if c == HIDDEN else at.clean_points([c], piece["width"], piece["height"])[0] for c in clicks]
    piece["people"][person].update(status=status, clicks=clean)


def make_server(names: list[str], port: int):
    """One page for all the named clips, one person after another."""
    sets = {n: load(n) for n in names}
    order = [(n, i, j) for n, s in sets.items() for i, p in enumerate(s["pieces"]) for j in range(len(p["people"]))]
    files = {str(p.relative_to(at.FRAMES_DIR).as_posix()) for n, s in sets.items() for piece in s["pieces"] for p in pictures(n, piece)}

    def state() -> dict:
        out = []
        for n, i, j in order:
            piece = sets[n]["pieces"][i]
            out.append({**piece["people"][j], "piece": f"{n}/{piece['folder']}", "width": piece["width"], "height": piece["height"]})
        return {"people": out, "seconds": SECONDS, "fps": FPS}

    def update(body: dict) -> None:
        n, i, j = at.pick(order, body)
        apply_update(sets[n]["pieces"][i], j, body)
        save(n, sets[n])

    return at.local_server(port, PAGE, state, files, update)


# ---------- scoring ----------

def analyse(images: list[np.ndarray], settings) -> dict:
    """The app's own analysis of these exact pictures, with its default options. Returns its results."""
    h, w = images[0].shape[:2]
    info = MediaInfo(container="webm", duration_seconds=len(images) / FPS, width=w, height=h, fps=FPS, frame_count=len(images),
                     video_codec=None, size_bytes=1, variable_frame_rate=False, probe="opencv")
    with tempfile.TemporaryDirectory(prefix="sportiq-follow-", ignore_cleanup_errors=True) as work:
        repo = Repository(Path(work))
        vid = new_id("vid")
        repo.video_path(vid, "webm").write_bytes(b"\0")  # only its place is needed: the pictures are handed over below
        repo.create_video(vid, "piece.webm", "webm", info.to_dict())
        aid = repo.create_analysis(vid, {"sample_fps": FPS, "enable_broadcast_render": False})["id"]
        frames = [SampledFrame(i, i, i / FPS, im.copy(), 1.0) for i, im in enumerate(images)]
        with mock.patch.object(runner, "inspect_media", lambda _: info), \
                mock.patch.object(runner, "sample_frames", lambda *a, **k: iter(frames)):
            results = runner.run_analysis(repo, settings, aid)
        del repo
        gc.collect()  # lets go of the database file, which Windows won't delete while it is open
        return results


def boxes_at_checks(tracks: list[dict]) -> list[list[tuple[str, list[float]]]]:
    out = [[] for _ in range(SECONDS + 1)]
    for t in tracks:
        for o in t["observations"]:
            if abs(o["timestamp_seconds"] - round(o["timestamp_seconds"])) < 0.02:
                out[round(o["timestamp_seconds"])].append((t["track_id"], o["bbox_xyxy"]))
    return out


def draw_review(images, people, ids, boxes, path: Path) -> None:
    """One picture per check: each followed person's click and the box and segment they were on."""
    tiles = []
    for c in range(SECONDS + 1):
        im = images[c * FPS].copy()
        given = dict(boxes[c])
        for k, (p, row) in enumerate(zip(people, ids), 1):
            if p[c] == HIDDEN:
                continue
            colour = (80, 200, 80) if row[c] else (60, 60, 230)
            x, y = round(p[c][0]), round(p[c][1])
            if row[c]:
                b = [round(v) for v in given[row[c]]]
                cv2.rectangle(im, (b[0], b[1]), (b[2], b[3]), colour, 2)
            cv2.circle(im, (x, y), 4, colour, -1)
            cv2.putText(im, f"{k}: {row[c] or 'none'}", (x + 8, y - 14), 0, 0.6, (255, 255, 255), 2)
        tiles.append(cv2.resize(im, (960, round(960 * im.shape[0] / im.shape[1]))))
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)]))


def score(names: list[str], run=analyse) -> dict:
    settings = replace(at.load_settings(), detector_fallback=None)
    sets = [load(n) for n in names]
    for s in sets:
        everyone = [p for piece in s["pieces"] for p in piece["people"]]
        left = sum(p["status"] == "todo" for p in everyone)
        if left:
            raise SystemExit(f"{s['name']}: {left} of {len(everyone)} people still to follow. No numbers until all are done.")
    clips, everything, several, used = [], [], 0, {}
    for s in sets:
        rows, skipped = [], 0
        for piece in s["pieces"]:
            done = [p for p in piece["people"] if p["status"] == "done"]
            skipped += len(piece["people"]) - len(done)
            paths = pictures(s["name"], piece)
            if not all(p.is_file() for p in paths) or digest_all(paths) != piece["sha256"]:
                raise SystemExit(f"{s['name']}: the pictures in {piece['folder']} are missing or are not the ones that were marked.")
            if not done:
                continue
            images = [cv2.imread(str(p)) for p in paths]
            results = run(images, settings)
            used = {k: results["analysis"][k] for k in ("model_name", "model_version", "detector_confidence", "tracker", "analysis_width", "sample_fps")}
            boxes = boxes_at_checks(results["tracks"])
            people = [[p["start"], *p["clicks"]] for p in done]
            ids, n = follow(people, boxes)
            several += n
            rows.append(tally(ids))
            draw_review(images, people, ids, boxes, at.FRAMES_DIR / s["name"] / "review" / f"{piece['folder']}.jpg")
        if rows:
            everything += rows
            clips.append({"name": s["name"], "clip": s["clip"], "clip_sha256": s["clip_sha256"],
                          "marks_sha256": at.digest(follow_path(s["name"])), "people_skipped": skipped, **add_up(rows)})
    if not everything:
        raise SystemExit("Everyone was skipped, so there is nothing to score.")
    return {
        "what": "How well people drawn by lot stay on one track segment for 5 seconds, on real footage SportIQ was not developed on",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "analysis": used,
        "method": {"check": "one click a second on the person; the track segment whose box holds the click is the one they are on",
                   "identity_recall": "checks on the person's main segment, each segment counted for one person, over all checks",
                   "never_lost": "people on one and the same segment at every check they could be seen",
                   "not_measured": "tracks on nobody, so no HOTA, IDF1 or MOTA; changes between checks; pieces with a camera cut",
                   "range_95": "pieces drawn again at random 2,000 times; pieces of one match are alike, so the real spread is wider"},
        "clicks_in_several_boxes": several, "overall": add_up(everything), "clips": clips,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("clip", type=Path)
    p.add_argument("--name", required=True)
    p.add_argument("--pieces", type=int, default=3)
    p.add_argument("--people", type=int, default=4)
    p.add_argument("--cuts", nargs="*", default=[], metavar="FRAME", help="marked frames followed by a camera cut, seen by eye")
    m = sub.add_parser("mark")
    m.add_argument("names", nargs="+")
    m.add_argument("--port", type=int, default=8011)
    s = sub.add_parser("score")
    s.add_argument("names", nargs="+")
    s.add_argument("--out", type=Path, default=OUTPUT)
    a = ap.parse_args()
    if a.step == "prepare":
        if not 1 <= a.pieces <= 50 or not 1 <= a.people <= 20:
            raise SystemExit("--pieces must be 1 to 50 and --people 1 to 20.")
        data = prepare(a.clip, a.name, a.pieces, a.people, a.cuts)
        print(f"{len(data['pieces'])} pieces ready: {[x['start_frame'] for x in data['pieces']]}. Left out: {data['left_out']}")
        if data["app_cut_finder_disagreed"]:
            print(f"Look at these again: the app's cut finder disagrees with --cuts on {data['app_cut_finder_disagreed']}")
    elif a.step == "mark":
        server = make_server(a.names, a.port)
        print(f"Follow the people at http://127.0.0.1:{a.port}/ (Ctrl+C to stop; every click is saved)", flush=True)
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
