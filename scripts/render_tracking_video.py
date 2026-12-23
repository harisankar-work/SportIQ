"""Make a shareable video of finished analyses: the real footage with a box on every tracked person.

The 30-second demo, once fetch_demo_clips.py --analyse has finished both of its clips:

  services/cv/.venv/Scripts/python scripts/render_tracking_video.py --demo

Or give one or more analysis IDs, each with an optional start-end in seconds and box colours (hex) for kits A and B:

  services/cv/.venv/Scripts/python scripts/render_tracking_video.py an_AAA an_BBB:0-17 an_CCC:5-20:e0405a,f5e050

Without colours, boxes take the measured shirt colours, or red and blue when those are too alike to tell apart.

The boxes are the ones stored in the results. Between two analysed frames (5 a second by default) a box
moves in a straight line from one to the next; nobody is drawn before their first or after their last
detection. The video is made after the analysis, so it does not show live processing speed.

Demo clips (scripts/fetch_demo_clips.py) are credited on screen automatically. For your own footage pass
--credit, and only publish footage you have the right to publish. The video is written to the git-ignored
data/demo_video/. It is H.264 when ffmpeg is installed or on Windows, and MPEG-4 Part 2 otherwise.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "cv"))
sys.path.insert(0, str(ROOT / "scripts"))

from app.config import load_settings  # noqa: E402
from app.pipeline.broadcast import build_timelines, team_palette  # noqa: E402
from app.pipeline.sampling import frame_timestamp  # noqa: E402
from app.storage.repository import Repository  # noqa: E402
from fetch_demo_clips import CLIPS  # noqa: E402

W, H, FPS = 1920, 1080, 25
BAR = H - 62  # top of the information bar
# --demo: clip, seconds, and box colours (matched to the kits by measured shirt colour) or None for the measured ones
DEMO = [("nafta_rakoczi", 0.0, 14.5, None),
        ("wc22_valencia", 10.5, 21.8, [(106, 80, 240), (74, 240, 255)])]
REPO_URL = "github.com/harisankar-work/SportIQ"
FONT = cv2.FONT_HERSHEY_DUPLEX
WHITE, INK, LIME = (250, 250, 250), (24, 20, 18), (90, 240, 190)


def bgr(hex_colour: str) -> tuple[int, int, int]:
    h = hex_colour.lstrip("#")
    if len(h) != 6:
        raise ValueError(hex_colour)
    return int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)


def parse_segment(text: str) -> tuple[str, float, float, list | None]:
    aid, _, rest = text.partition(":")
    span, _, kits = rest.partition(":")
    try:
        start, end = (float(x) for x in span.split("-")) if span else (0.0, float("inf"))
        colours = [bgr(c) for c in kits.split(",")] if kits else None
        if colours and len(colours) != 2:
            raise ValueError(kits)
    except ValueError:
        raise SystemExit(f"Cannot read '{text}'. Use ANALYSIS_ID[:START-END[:KIT_A,KIT_B]], times in seconds, "
                         "colours as RRGGBB.") from None
    if not 0 <= start < end:
        raise SystemExit(f"'{text}': the end must be after the start.")
    return aid, start, end, colours


def demo_segments(repo: Repository) -> list[tuple]:
    """The parts of the demo video, from the newest finished analysis of each clip."""
    rows, segments = repo.list_analyses(limit=1_000_000)[0], []
    for key, start, end, colours in DEMO:
        row = next((r for r in rows if r["filename"] == f"{key}.webm" and r["status"].startswith("completed")), None)
        if row is None:
            raise SystemExit(f"No finished analysis of the demo clip {key} yet. Start the API, then run "
                             "scripts/fetch_demo_clips.py --analyse http://localhost:8000 and wait for it to finish.")
        aid = row["analysis_id"]
        if colours:
            activity = (repo.load_results(aid) or {}).get("metrics", {}).get("team_activity", {})
            colours = match_colours(colours, activity.get("cluster_colors_hex") or {})
        segments.append((aid, start, end, colours))
    return segments


def match_colours(colours: list, measured: dict[str, str]) -> list:
    """[kit A, kit B]: the two colours in the order that is closer to the measured shirt colours."""
    if not {"team_a", "team_b"} <= measured.keys():
        return colours
    a, b = bgr(measured["team_a"]), bgr(measured["team_b"])
    first, second = colours
    if np.linalg.norm(np.subtract(first, a)) + np.linalg.norm(np.subtract(second, b)) <= \
            np.linalg.norm(np.subtract(second, a)) + np.linalg.norm(np.subtract(first, b)):
        return [first, second]
    return [second, first]


def text(img, s, x, y, scale=1.0, colour=WHITE, thick=2, right=False):
    if right:
        x -= cv2.getTextSize(s, FONT, scale, thick)[0][0]
    cv2.putText(img, s, (int(x), int(y)), FONT, scale, colour, thick, cv2.LINE_AA)


def shade(img, x0, y0, x1, y1, alpha=0.72):
    part = img[y0:y1, x0:x1]
    part[:] = (part * (1 - alpha) + np.array(INK) * alpha).astype(np.uint8)


def draw_box(img, box, colour, label):
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    cv2.rectangle(img, (x0 - 1, y0 - 1), (x1 + 1, y1 + 1), INK, 6, cv2.LINE_AA)
    cv2.rectangle(img, (x0, y0), (x1, y1), colour, 3, cv2.LINE_AA)
    (tw, th), _ = cv2.getTextSize(label, FONT, 0.55, 1)
    cv2.rectangle(img, (x0 - 2, y0 - th - 11), (x0 + tw + 6, y0 - 1), colour, -1)
    cv2.putText(img, label, (x0 + 2, y0 - 6), FONT, 0.55, INK, 1, cv2.LINE_AA)


def render_segment(repo: Repository, seg: tuple, credit: str | None, writer) -> int:
    aid, start, end, colours = seg
    res = repo.load_results(aid)
    if res is None:
        raise SystemExit(f"No finished analysis called {aid}.")
    video = repo.get_video(res["video_id"])
    path = repo.video_path(res["video_id"], video["stored_ext"])
    if not path.exists():
        raise SystemExit(f"{aid}: the original video has been deleted.")
    clip = next((c for c in CLIPS if f"{c.key}.webm" == res["source"]["filename"]), None)
    if credit is None:
        if clip is None:
            raise SystemExit(f"{aid}: not one of the demo clips. Say who made the footage with --credit.")
        credit = f"Video: {clip.credit.split(' (')[0]}, {clip.licence}, boxes added"

    hexes = (res["metrics"]["team_activity"].get("cluster_colors_hex")) or {}
    palette = team_palette({k: bgr(v) for k, v in hexes.items()})
    if colours:
        palette["team_a"], palette["team_b"] = colours
    timelines = build_timelines(res["tracks"])
    sx, sy = W / res["source"]["width"], H / res["source"]["height"]
    if abs(sx - sy) > 0.01:
        raise SystemExit(f"{aid}: only 16:9 videos are supported.")

    cap = cv2.VideoCapture(str(path))
    n = written = 0
    try:
        while cap.grab():
            t = frame_timestamp(cap.get(cv2.CAP_PROP_POS_MSEC), n, res["source"]["fps"])
            n += 1
            if t < start:
                continue
            if t >= end:
                break
            if t - start < (written - 0.5) / FPS:  # source faster than 25 fps
                continue
            img = cv2.resize(cap.retrieve()[1], (W, H), interpolation=cv2.INTER_CUBIC)
            shot = next((s for s in res["shots"] if s["start_seconds"] - 0.02 <= t < s["end_seconds"] + 0.02), None)
            seen = []
            for tl in timelines.get(shot["shot_id"], []) if shot else []:
                hit = tl.at(t)
                if hit is not None:
                    seen.append((hit[0] * sx, tl))
            for box, tl in sorted(seen, key=lambda s: s[0][3]):  # nearest the camera on top
                draw_box(img, box, palette[tl.team], "T" + tl.track_id.rsplit("_", 1)[-1].lstrip("0"))

            shade(img, 0, BAR, W, H, 0.85)
            text(img, "SportIQ", 28, BAR + 43, 1.15, LIME)
            text(img, f"{len(seen)} people tracked", 220, BAR + 42, 0.95)
            x = 640
            for key, name in (("team_a", "Kit A"), ("team_b", "Kit B"), ("unresolved", "Unsure")):
                cv2.rectangle(img, (x, BAR + 17), (x + 28, BAR + 45), palette[key], -1)
                text(img, name, x + 40, BAR + 42, 0.9)
                x += 190
            text(img, REPO_URL, W - 28, BAR + 41, 0.8, right=True)
            tw = cv2.getTextSize(credit, FONT, 0.6, 1)[0][0]
            shade(img, W - tw - 36, 0, W, 42)
            text(img, credit, W - 18, 28, 0.6, thick=1, right=True)
            while written <= (t - start) * FPS + 0.5:  # hold frames of slower sources
                writer.write(img)
                written += 1
    finally:
        cap.release()
    print(f"  {aid}: {written / FPS:.1f} s")
    return written


def end_card(writer, seconds: float) -> None:
    img = np.full((H, W, 3), INK, np.uint8)
    text(img, "SportIQ", 160, 260, 3.4, LIME, 6)
    for i, line in enumerate(("Finds and follows people in football footage,",
                              "groups them by shirt colour,",
                              "and says so when it is not sure.")):
        text(img, line, 164, 400 + i * 74, 1.55, thick=2)
    text(img, "Runs on an ordinary laptop, no GPU.", 164, 690, 1.25, (190, 190, 190), 2)
    text(img, REPO_URL, 160, 830, 1.8, LIME, 3)
    text(img, "Boxes were added after analysis, not live.", 164, 940, 0.95, (150, 150, 150), 1)
    for _ in range(int(seconds * FPS)):
        writer.write(img)


def to_h264(src: Path, dest: Path) -> bool:
    """H.264 with ffmpeg, or with Windows' own converter. False if this computer has neither."""
    if ffmpeg := shutil.which("ffmpeg"):
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-c:v", "libx264", "-crf", "18",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dest)]
    elif sys.platform == "win32":
        cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
               str(ROOT / "scripts" / "to_h264.ps1"), "-Source", str(src), "-Target", str(dest)]
    else:
        return False
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode != 0:
        print(f"H.264 conversion failed, keeping MPEG-4: {done.stderr.strip()[-400:]}", file=sys.stderr)
    return done.returncode == 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("segments", nargs="*", metavar="ANALYSIS_ID[:START-END[:KIT_A,KIT_B]]")
    ap.add_argument("--demo", action="store_true", help="the 30-second demo from two of the demo clips")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "demo_video" / "sportiq_tracking.mp4")
    ap.add_argument("--credit", help="credit line for footage that is not one of the demo clips")
    ap.add_argument("--end-card", type=float, default=4.0, help="seconds of closing card (0 for none)")
    args = ap.parse_args()

    if args.demo == bool(args.segments):
        ap.error("give either --demo or one or more analysis IDs")
    repo = Repository(load_settings().data_dir)
    segments = demo_segments(repo) if args.demo else [parse_segment(s) for s in args.segments]
    out = args.out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    draft = out.with_name(out.stem + ".draft.mp4")
    writer = cv2.VideoWriter(str(draft), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    if not writer.isOpened():
        raise SystemExit("OpenCV cannot write MP4 on this computer.")
    try:
        frames = sum(render_segment(repo, s, args.credit, writer) for s in segments)
        if args.end_card > 0:
            end_card(writer, args.end_card)
    except BaseException:
        writer.release()
        draft.unlink(missing_ok=True)
        raise
    writer.release()
    if to_h264(draft, out):
        draft.unlink()
    else:
        draft.replace(out)
    print(f"Wrote {out} ({frames / FPS + max(args.end_card, 0):.0f} s, {out.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
