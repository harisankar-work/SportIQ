"""Fetch the real-footage demo clips from Wikimedia Commons and prepare them for SportIQ.

Three freely licensed clips, each from a single match and at most 2 minutes long,
make up the real-footage demo (docs/EVALUATION.md). Compilations and tributes
are deliberately excluded: they mix matches, kits and players, which makes
kit groups, shirt numbers and squad lists misleading. This script downloads the original files from Wikimedia
Commons, checks each one against the SHA-1 that Commons publishes, and builds
the demo videos with the same steps used in the spot check:

  wc22_valencia.webm   2022 World Cup opening goal, used as is (22 s)
  rmj_joined.webm      12 Real Madrid-Juventus fan clips joined on their real
                       timeline (the camera recorded about 2 frames a second),
                       then the 2 minutes from 1:10 to 3:10, which hold both
                       wide shots of play
  nafta_rakoczi.webm   NK Nafta 1903 3-2 Kaposvari Rakoczi, the club's own
                       highlights from one raised camera, cut to the 1:45 of
                       play (0:12-1:57)

The originals are byte-identical everywhere (checksums), but the re-encoded
videos are not: the same frames and timing, with small pixel differences between
OpenCV builds and runs. Detections, and so results, can differ a little from the
spot check. A built video is reused on later runs (a .built.json stamp records
its recipe and checksum); pass --rebuild to build it again.

Nothing is committed: the output folder is git-ignored. Credits are written to
CREDITS.md next to the videos. CC BY / CC BY-SA require crediting the authors
if you publish anything made from them, and anything made from the CC BY-SA
clips must stay CC BY-SA.

This is for Wikimedia Commons files with verified free licences only. It is
not a general downloader and must never be pointed at YouTube or other sites.

Usage (from repo root, with the CV service's venv):
  services/cv/.venv/Scripts/python scripts/fetch_demo_clips.py            # Windows
  services/cv/.venv/bin/python scripts/fetch_demo_clips.py                # macOS/Linux
  ... fetch_demo_clips.py --analyse http://localhost:8000                 # also upload + analyse
  ... fetch_demo_clips.py --analyse http://localhost:8000 --no-broadcast  # faster: no broadcast view video
  ... fetch_demo_clips.py --out some/dir --only wc22_valencia
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import cv2

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "data" / "demo_clips"
COMMONS_FILE_URL = "https://upload.wikimedia.org/wikipedia/commons/"
# Wikimedia asks automated clients for a descriptive User-Agent.
USER_AGENT = "SportIQ-fetch-demo-clips/1.0 (open-source football analysis; Wikimedia Commons only)"
OUT_SIZE = (1280, 720)
OUT_FPS = 25.0


@dataclass(frozen=True)
class Source:
    path: str  # path under upload.wikimedia.org/wikipedia/commons/
    sha1: str  # as published by the Commons API (imageinfo sha1)
    size: int

    @property
    def url(self) -> str:
        return COMMONS_FILE_URL + urllib.parse.quote(self.path)

    @property
    def filename(self) -> str:
        return self.path.rsplit("/", 1)[-1]


@dataclass(frozen=True)
class Clip:
    key: str
    title: str
    licence: str
    credit: str
    page: str
    sources: list[Source]
    prepare: str  # "copy" | "join_timed" | "cut"
    cut: tuple[float, float] | None = None  # window kept, in seconds of the (joined) video
    notes: list[str] = field(default_factory=list)


def _rmj(n: int, h: str, sha1: str, size: int) -> Source:
    return Source(f"{h}/Real_Madrid_vs_Juventus,_24_October_2013_Champions_League_Video_{n:02d}.ogv", sha1, size)


CLIPS: list[Clip] = [
    Clip(
        key="wc22_valencia",
        title="2022 FIFA World Cup, Qatar 0-2 Ecuador: Enner Valencia's opening-goal penalty",
        licence="CC BY 4.0",
        credit="Mehdi Mortazavian / Mehr News Agency",
        page="https://commons.wikimedia.org/wiki/File:2022_FIFA_World_Cup%27s_first_goal_by_Enner_Valencia_of_Ecuador_against_Qatar.webm",
        sources=[Source("f/fb/2022_FIFA_World_Cup's_first_goal_by_Enner_Valencia_of_Ecuador_against_Qatar.webm",
                        "d8643a1279d060d2932385f4c9e5109e075ccd47", 14407203)],
        prepare="copy",
        notes=["Filmed from high in the stands; one steady 22 s shot."],
    ),
    Clip(
        key="rmj_joined",
        title="2013/14 UEFA Champions League, Real Madrid vs Juventus (fan clips)",
        licence="CC BY-SA 3.0",
        credit="LauraHale (own work)",
        page="https://commons.wikimedia.org/wiki/Category:Real_Madrid_v_Juventus_FC,_23_October_2013",
        sources=[
            _rmj(1, "7/7b", "4bda2a2b2556126271bc3a8282b383b484e10627", 3251214),
            _rmj(2, "d/d9", "cb2158ed062fcbb438814ca9acc539057a8c693e", 3142954),
            _rmj(3, "e/e3", "8d710b755ccaa2e21641a609cc638c3cacb7e251", 3039714),
            _rmj(4, "d/d7", "4a9fa43cc9920dce974e180004fddebcbf79a738", 2624557),
            _rmj(5, "0/04", "a7c5c8b3ab6bcb883ad785d7fe8ba331e9425230", 2342417),
            _rmj(6, "5/59", "16a70c7bfccbc7b33c1c03c26bd14c87ceb3dccb", 2147388),
            _rmj(7, "d/d2", "cb1bcee660e26952791b511c4345f5c8ee292603", 1918676),
            _rmj(8, "c/c5", "d3a25e9a65cb2b9e8329f50e05dd07f25fdb20c1", 1820049),
            _rmj(9, "0/0e", "fab2c9fb8d225495f9d16f171422e6ba7d5fb803", 1665556),
            _rmj(10, "3/32", "cb8410c460524b8115fee6f806fc424538c21304", 1622318),
            _rmj(11, "f/fe", "9443fbcbeb3963f60f5073a6cd1b6235c7c4c6a5", 1574485),
            _rmj(12, "7/73", "7d441871aa737ea0bc0e0fa106d86c16d44a2285", 1551246),
        ],
        prepare="join_timed",
        cut=(70.0, 190.0),
        notes=["Twelve clips joined in order. The camera recorded about 2 frames a second, so each frame is "
               "held until the next to keep real timing. Then cut to 1:10-3:10, the 2 minutes holding both "
               "wide shots of play; the rest is mostly crowd."],
    ),
    Clip(
        key="nafta_rakoczi",
        title="NK Nafta 1903 3-2 Kaposvari Rakoczi FC (club highlights, published 5 July 2019)",
        licence="CC BY 3.0",
        credit="NK Nafta 1903 (released on YouTube under CC BY; licence reviewed on Commons)",
        page="https://commons.wikimedia.org/wiki/File:NK_Nafta_1903_-_Kaposv%C3%A1ri_R%C3%A1k%C3%B3czi_3-2.webm",
        sources=[Source("0/0a/NK_Nafta_1903_-_Kaposv\u00e1ri_R\u00e1k\u00f3czi_3-2.webm",
                        "b0d553babbc1506ba626d7361f88a85533bd971f", 179116345)],
        prepare="cut",
        cut=(12.0, 117.0),
        notes=["One match, filmed from a single raised camera beside the pitch: blue (Nafta) against green, "
               "all five goals. Cut to 0:12-1:57, dropping the white intro and the end card. The 4K original "
               "is scaled to 1280x720."],
    ),
]


# ------------------------------------------------------------------ download
def sha1_of(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


PAUSE_BETWEEN_DOWNLOADS = 3.0  # seconds; be gentle with Wikimedia's servers
MAX_BACKOFF = 300.0


def _backoff_seconds(exc: Exception, attempt: int) -> float:
    """How long to wait before retrying. Honour Retry-After on 429/503; otherwise back off."""
    if isinstance(exc, urllib.error.HTTPError) and exc.code in (429, 503):
        retry_after = exc.headers.get("Retry-After") if exc.headers else None
        if retry_after and retry_after.strip().isdigit():
            return min(MAX_BACKOFF, max(1.0, float(retry_after)))
        return min(MAX_BACKOFF, 30.0 * 2 ** (attempt - 1))
    return min(MAX_BACKOFF, 5.0 * attempt)


def fetch(src: Source, dest_dir: Path, retries: int = 5) -> Path:
    """Download one Commons file into dest_dir unless a verified copy is already there."""
    dest = dest_dir / src.filename
    if dest.exists() and dest.stat().st_size == src.size and sha1_of(dest) == src.sha1:
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(src.url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as r, tmp.open("wb") as out:
                while chunk := r.read(1 << 20):
                    out.write(chunk)
            got = sha1_of(tmp)
            if got != src.sha1:
                raise ValueError(f"checksum mismatch for {src.filename}: expected {src.sha1}, got {got}")
            tmp.replace(dest)
            time.sleep(PAUSE_BETWEEN_DOWNLOADS)
            return dest
        except Exception as exc:  # network errors, rate limits and checksum mismatches are all retried
            tmp.unlink(missing_ok=True)
            if attempt == retries:
                raise RuntimeError(f"could not fetch {src.filename}: {exc}") from exc
            wait = _backoff_seconds(exc, attempt)
            print(f"  {src.filename}: {exc}; retrying in {wait:.0f} s", file=sys.stderr)
            time.sleep(wait)
    raise AssertionError("unreachable")


# ------------------------------------------------------------------ prepare
def _writer(path: Path, fps: float) -> cv2.VideoWriter:
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"VP80"), fps, OUT_SIZE)
    if not w.isOpened():
        raise RuntimeError("OpenCV could not open a VP8 WebM writer")
    return w


def _fit(frame):
    return cv2.resize(frame, OUT_SIZE, interpolation=cv2.INTER_AREA)


def join_timed(inputs: list[Path], out: Path, fps: float = OUT_FPS, last_hold: float = 0.48,
               window: tuple[float, float] | None = None) -> float:
    """Join clips on their real timestamps; each source frame is held until the next one.

    Low-frame-rate clips (e.g. a camera recording 2 frames a second) keep their real
    duration instead of playing back as a fast stop-motion. With `window`, only
    [start, end) seconds of the joined timeline are written. Returns output seconds.
    """
    lo, hi = (int(round(window[0] * fps)), int(round(window[1] * fps))) if window else (0, None)
    writer = _writer(out, fps)
    written = 0  # position on the joined timeline, in output frames
    kept = 0
    try:
        for src in inputs:
            cap = cv2.VideoCapture(str(src))
            frames = []
            while True:
                ok, f = cap.read()
                if not ok:
                    break
                frames.append((cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0, _fit(f)))
            cap.release()
            if not frames:
                raise RuntimeError(f"no decodable frames in {src.name}")
            t0, start = frames[0][0], written
            for k, (_, f) in enumerate(frames):
                nxt = (frames[k + 1][0] - t0) if k + 1 < len(frames) else (frames[-1][0] - t0 + last_hold)
                target = start + int(round(nxt * fps))
                while written < target and (hi is None or written < hi):
                    if written >= lo:
                        writer.write(f)
                        kept += 1
                    written += 1
            if hi is not None and written >= hi:
                break
    finally:
        writer.release()
    if kept == 0:
        raise RuntimeError("the window is outside the joined clips")
    return kept / fps


def cut(src: Path, out: Path, start: float, end: float) -> float:
    """Copy [start, end) seconds of src to a VP8 WebM at the output size, keeping the frame rate."""
    cap = cv2.VideoCapture(str(src))
    fps = cap.get(cv2.CAP_PROP_FPS) or OUT_FPS
    writer = _writer(out, fps)
    i = n = 0
    try:
        while True:
            if not cap.grab():
                break
            t = i / fps
            i += 1
            if t < start:
                continue
            if t >= end:
                break
            ok, f = cap.retrieve()
            if ok:
                writer.write(_fit(f))
                n += 1
    finally:
        writer.release()
        cap.release()
    if n == 0:
        raise RuntimeError(f"nothing between {start}s and {end}s in {src.name}")
    return n / fps


RECIPE_VERSION = 2  # bump when a prepare step changes, so existing outputs are rebuilt


def _recipe(clip: Clip) -> dict:
    """Everything that determines a prepared video. OpenCV's version matters: encodes differ between builds."""
    return {"recipe_version": RECIPE_VERSION, "prepare": clip.prepare, "cut": clip.cut, "size": OUT_SIZE,
            "fps": OUT_FPS, "opencv": cv2.__version__, "sources": [s.sha1 for s in clip.sources]}


def _stamp_path(out: Path) -> Path:
    return out.with_name(out.name + ".built.json")


def is_built(clip: Clip, out_dir: Path) -> bool:
    """True if the prepared video exists, is unchanged, and was made by the current recipe."""
    out = out_dir / f"{clip.key}.webm"
    stamp = _stamp_path(out)
    if not (out.exists() and stamp.exists()):
        return False
    try:
        data = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (data.get("recipe") == json.loads(json.dumps(_recipe(clip)))
            and data.get("size") == out.stat().st_size and data.get("sha1") == sha1_of(out))


def prepare(clip: Clip, raw: list[Path], out_dir: Path) -> Path:
    out = out_dir / f"{clip.key}.webm"
    stamp = _stamp_path(out)
    stamp.unlink(missing_ok=True)  # an interrupted build must never look finished
    tmp = out.with_name(out.stem + ".part.webm")
    try:
        if clip.prepare == "copy":
            tmp.write_bytes(raw[0].read_bytes())
        elif clip.prepare == "join_timed":
            join_timed(raw, tmp, window=clip.cut)
        elif clip.prepare == "cut":
            assert clip.cut is not None
            cut(raw[0], tmp, *clip.cut)
        else:
            raise ValueError(f"unknown prepare step {clip.prepare!r}")
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
    stamp.write_text(json.dumps({"recipe": _recipe(clip), "size": out.stat().st_size, "sha1": sha1_of(out)}, indent=1),
                     encoding="utf-8")
    return out


def write_credits(clips: list[Clip], out_dir: Path) -> Path:
    lines = ["# SportIQ real-footage demo clips: credits", "",
             "Downloaded from Wikimedia Commons by scripts/fetch_demo_clips.py. Credit the authors if you publish "
             "anything made from these clips; anything made from a CC BY-SA clip must stay CC BY-SA.", ""]
    for c in clips:
        lines += [f"## {c.key}.webm", f"- {c.title}", f"- Author: {c.credit}", f"- Licence: {c.licence}",
                  f"- Source: {c.page}", *[f"- {n}" for n in c.notes], ""]
    path = out_dir / "CREDITS.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ------------------------------------------------------------------ analyse
def _post_multipart(url: str, file_path: Path, fields: dict[str, str]) -> dict:
    boundary = uuid.uuid4().hex
    head = b"".join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()
    ) + (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{file_path.name}"\r\n'
         f"Content-Type: video/webm\r\n\r\n").encode()
    body = head + file_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


def _post_json(url: str, payload: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def analyse(api: str, video: Path, broadcast: bool = True) -> str:
    """Upload a prepared clip to a running SportIQ API and start a default analysis
    (without the broadcast view video when ``broadcast`` is False)."""
    api = api.rstrip("/")
    # These clips carry verified free licences (see CREDITS.md), which is what confirm_rights asserts.
    v = _post_multipart(f"{api}/api/v1/videos", video, {"confirm_rights": "true"})
    a = _post_json(f"{api}/api/v1/analyses", {"video_id": v["video_id"], "config": {} if broadcast else {"enable_broadcast_render": False}})
    return a["analysis_id"]


# ------------------------------------------------------------------ main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"output folder (default {DEFAULT_OUT})")
    ap.add_argument("--only", choices=[c.key for c in CLIPS], action="append", help="prepare only these clips")
    ap.add_argument("--rebuild", action="store_true", help="rebuild videos even if an up-to-date copy exists")
    ap.add_argument("--analyse", metavar="API_URL", help="upload each clip to this SportIQ API and start an analysis")
    ap.add_argument("--no-broadcast", action="store_true", help="with --analyse: skip the broadcast view video (much faster)")
    args = ap.parse_args(argv)

    clips = [c for c in CLIPS if not args.only or c.key in args.only]
    out_dir: Path = args.out
    raw_dir = out_dir / "originals"
    raw_dir.mkdir(parents=True, exist_ok=True)
    total = sum(s.size for c in clips for s in c.sources)
    print(f"Fetching {sum(len(c.sources) for c in clips)} files ({total / 1e6:.0f} MB) from Wikimedia Commons into {out_dir}")

    prepared: list[tuple[Clip, Path]] = []
    for c in clips:
        print(f"- {c.key}: {c.title} [{c.licence}]")
        try:
            raw = [fetch(s, raw_dir) for s in c.sources]
        except RuntimeError as exc:
            print(f"\nStopped: {exc}\nFiles already verified are kept; run the same command again later to resume.",
                  file=sys.stderr)
            return 1
        if not args.rebuild and is_built(c, out_dir):
            out, action = out_dir / f"{c.key}.webm", "already built, kept"
        else:
            out, action = prepare(c, raw, out_dir), "wrote"
        cap = cv2.VideoCapture(str(out))
        secs = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / (cap.get(cv2.CAP_PROP_FPS) or OUT_FPS)
        cap.release()
        print(f"  verified {len(raw)} file(s); {action} {out.name} ({secs:.0f} s, {out.stat().st_size / 1e6:.0f} MB)")
        prepared.append((c, out))
    print(f"Credits: {write_credits(clips, out_dir)}")

    if args.analyse:
        for c, out in prepared:
            aid = analyse(args.analyse, out, broadcast=not args.no_broadcast)
            print(f"  {c.key}: analysis {aid} started -> {args.analyse.rstrip('/')}/api/v1/analyses/{aid}")
        print("Open the web app's analysis page for each ID, or poll the URLs above. Analyses run one at a time.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
