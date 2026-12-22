"""Run a complete demo analysis from the command line (no web server needed).

Generates the synthetic clip, runs the same worker code path as the API, and
prints a summary plus the path of the result JSON.

  services/cv/.venv/Scripts/python scripts/run_demo.py     # Windows
  services/cv/.venv/bin/python scripts/run_demo.py         # macOS/Linux
"""

from __future__ import annotations

import shutil
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "cv"))

from app.config import load_settings  # noqa: E402
from app.demo.synthetic import ensure_demo_clip  # noqa: E402
from app.pipeline.media import inspect_media  # noqa: E402
from app.storage.repository import Repository, new_id  # noqa: E402
from app.worker import process_one  # noqa: E402


def main() -> None:
    settings = replace(load_settings(), embedded_worker=False)
    repo = Repository(settings.data_dir)
    clip = ensure_demo_clip(settings.data_dir / "demo")
    vid = new_id("vid")
    dest = repo.video_path(vid, "webm")
    shutil.copyfile(clip, dest)
    repo.create_video(vid, "sportiq_synthetic_demo.webm", "webm", inspect_media(dest).to_dict())
    aid = repo.create_analysis(vid, {"sample_fps": 5, "enable_team_clustering": True})["id"]
    print(f"Analysing synthetic demo clip (analysis {aid})...")
    process_one(repo, settings)
    status = repo.get_analysis(aid)
    res = repo.load_results(aid)
    if res is None:
        raise SystemExit(f"Analysis did not complete: {status['status']} - {status['message']}")
    m = res["metrics"]
    print(f"Status:               {res['analysis']['status']}")
    print(f"Shots:                {len(res['shots'])} ({', '.join(s['shot_type'] + '/' + s['quality'] for s in res['shots'])})")
    print(f"Usable coverage:      {m['usable_footage_coverage']['value']}")
    print(f"Tracked appearances:  {m['tracked_appearances']['value']}")
    print(f"Kit-colour grouping:  {m['team_activity']['status']}")
    print(f"Processing time:      {res['analysis']['processing_seconds']} s")
    print(f"Results JSON:         {repo.analysis_dir(aid) / 'results.json'}")
    print(f"View in the web app:  http://localhost:3000/analysis/{aid}  (with the API running on the same data dir)")


if __name__ == "__main__":
    main()
