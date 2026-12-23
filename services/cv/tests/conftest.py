import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="sportiq-test-"))
os.environ["SPORTIQ_DATA_DIR"] = str(_TMP / "default")
os.environ.setdefault("SPORTIQ_EMBEDDED_WORKER", "false")
# Tests must not depend on whether the YOLOX weights happen to be installed (scripts/fetch_models.py).
os.environ.setdefault("SPORTIQ_DETECTOR", "pitch_blob")
os.environ.pop("YOUTUBE_DATA_API_KEY", None)


@pytest.fixture(scope="session")
def short_clip() -> Path:
    """6-second synthetic wide-shot clip (rendered once per test session)."""
    from app.demo.synthetic import render

    p = _TMP / "clips" / "short.webm"
    if not p.exists():
        render(p, duration=6.0)
    return p


@pytest.fixture(scope="session")
def demo_clip() -> Path:
    from app.demo.synthetic import ensure_demo_clip

    return ensure_demo_clip(_TMP / "demo")
