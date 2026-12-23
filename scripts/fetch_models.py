"""Fetch the licence-checked detector weights SportIQ can use.

Only the files listed in MODELS are fetched, each checked against a pinned
SHA-256 before it is kept. They go into the git-ignored data/models/ folder and
are never committed (see docs/MODEL_CARD.md and docs/DATA_SOURCES.md for their
licences and sources).

  yolox_s        object_detection_yolox_2022nov.onnx (YOLOX-S, 640x640, float32)
  yolox_s_int8   object_detection_yolox_2022nov_int8.onnx (the same model quantised to int8)

Both come from OpenCV's model zoo (https://huggingface.co/opencv/object_detection_yolox),
Apache License 2.0, Copyright (c) 2021-2022 Megvii Inc. YOLOX is trained on COCO.
This is not a general downloader: add a file only after reading its licence and
recording it in docs/DATA_SOURCES.md.

Usage (from repo root, with the CV service's venv):
  services/cv/.venv/Scripts/python scripts/fetch_models.py              # the default model
  services/cv/.venv/Scripts/python scripts/fetch_models.py --all        # every listed model
  services/cv/.venv/Scripts/python scripts/fetch_models.py yolox_s_int8
Then run the API with SPORTIQ_DETECTOR=yolox (the default model path is data/models/).
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "data" / "models"
USER_AGENT = "SportIQ-fetch-models/1.0 (open-source football analysis)"
ZOO = "https://huggingface.co/opencv/object_detection_yolox/resolve/main/"


@dataclass(frozen=True)
class Model:
    filename: str
    sha256: str
    approx_mb: float

    @property
    def url(self) -> str:
        return ZOO + self.filename


MODELS = {
    "yolox_s": Model("object_detection_yolox_2022nov.onnx",
                     "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063", 35.9),
    "yolox_s_int8": Model("object_detection_yolox_2022nov_int8.onnx",
                          "01a3b0f400b30bc1e45230e991b2e499ab42622485a330021947333fbaf03935", 9.1),
}
DEFAULT_MODELS = ["yolox_s"]


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(model: Model, dest_dir: Path, retries: int = 4) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / model.filename
    if dest.exists() and sha256_of(dest) == model.sha256:
        print(f"ok      {model.filename} (already present)")
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(model.url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as r, tmp.open("wb") as out:
                while chunk := r.read(1 << 20):
                    out.write(chunk)
            got = sha256_of(tmp)
            if got != model.sha256:
                tmp.unlink(missing_ok=True)
                raise ValueError(f"checksum mismatch for {model.filename}: expected {model.sha256}, got {got}")
            tmp.replace(dest)
            print(f"fetched {model.filename} ({dest.stat().st_size / 1e6:.1f} MB, sha256 ok)")
            return dest
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            tmp.unlink(missing_ok=True)
            if attempt == retries:
                raise
            wait = 2.0 * attempt
            print(f"retry   {model.filename} in {wait:.0f} s ({exc})")
            time.sleep(wait)
    raise RuntimeError("unreachable")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("names", nargs="*", help=f"models to fetch: {', '.join(MODELS)} (default: {', '.join(DEFAULT_MODELS)})")
    ap.add_argument("--all", action="store_true", help="fetch every listed model")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args(argv)
    unknown = [n for n in args.names if n not in MODELS]
    if unknown:
        ap.error(f"unknown model(s): {', '.join(unknown)}; choose from {', '.join(MODELS)}")
    names = list(MODELS) if args.all else (args.names or DEFAULT_MODELS)
    for name in names:
        fetch(MODELS[name], args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
