"""Background analysis worker.

Run standalone with ``python -m app.worker`` (recommended for production), or
let the API start it in a daemon thread (SPORTIQ_EMBEDDED_WORKER=true, the
local-dev default). Either way, long CV work never runs inside a web request.
"""

from __future__ import annotations

import logging
import threading
import time
import traceback

from .config import Settings, load_settings
from .pipeline.media import MediaValidationError
from .pipeline.runner import AnalysisCancelled, run_analysis
from .storage.repository import Repository

log = logging.getLogger("sportiq.worker")


def run_purge(repo: Repository, settings: Settings) -> dict:
    counts = repo.purge_expired(settings.keep_original_hours, settings.keep_results_days)
    if any(counts.values()):
        log.info("retention purge: %s", counts)
    return counts


def process_one(repo: Repository, settings: Settings) -> bool:
    job = repo.claim_next()
    if job is None:
        return False
    aid = job["id"]
    log.info("processing %s", aid)
    try:
        results = run_analysis(repo, settings, aid)
        if repo.is_cancel_requested(aid):
            raise AnalysisCancelled()
        repo.save_results(aid, results)
        status = results["analysis"]["status"]
        msg = "Analysis complete." if status == "completed" else "Analysis complete, with limitations (see the quality panel)."
        repo.finish(aid, status, msg)
    except AnalysisCancelled:
        if repo.get_analysis(aid):
            repo.finish(aid, "cancelled", "Analysis cancelled.")
    except MediaValidationError as exc:
        repo.finish(aid, "failed", f"The video could not be analysed: {exc}", error="media_invalid")
    except Exception as exc:  # noqa: BLE001 - report every worker failure to the user
        log.error("analysis %s failed: %s", aid, traceback.format_exc())
        if repo.get_analysis(aid):
            repo.finish(aid, "failed", "The analysis failed unexpectedly. You can retry it.", error=type(exc).__name__)
    return True


class WorkerThread(threading.Thread):
    def __init__(self, repo: Repository, settings: Settings, poll_seconds: float = 0.5):
        super().__init__(name="sportiq-worker", daemon=True)
        self.repo, self.settings, self.poll = repo, settings, poll_seconds
        self._stop_event = threading.Event()
        self.last_heartbeat = time.time()
        self._next_purge = 0.0  # purge once at start-up, then every interval

    def maybe_purge(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        if now < self._next_purge:
            return False
        self._next_purge = now + self.settings.purge_interval_minutes * 60
        try:
            run_purge(self.repo, self.settings)
        except Exception:  # pragma: no cover - never let clean-up stop analyses
            log.exception("retention purge failed")
        return True

    def run(self) -> None:
        self.repo.recover_interrupted()
        while not self._stop_event.is_set():
            self.last_heartbeat = time.time()
            self.maybe_purge()
            try:
                busy = process_one(self.repo, self.settings)
            except Exception:  # pragma: no cover - keep the loop alive
                log.exception("worker loop error")
                busy = False
            if not busy:
                self._stop_event.wait(self.poll)

    def stop(self) -> None:
        self._stop_event.set()


def main() -> None:  # pragma: no cover - entry point
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = load_settings()
    repo = Repository(settings.data_dir)
    w = WorkerThread(repo, settings)
    w.start()
    log.info("SportIQ worker running (data dir %s)", settings.data_dir)
    try:
        while w.is_alive():
            w.join(1.0)
    except KeyboardInterrupt:
        w.stop()


if __name__ == "__main__":  # pragma: no cover
    main()
