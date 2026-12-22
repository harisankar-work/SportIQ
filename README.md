# SportIQ

**See the game behind the highlights.** SportIQ turns football footage into player detections, shot-local movement tracks, activity maps and a shot timeline. It also gives an honest report of how much of the footage could actually be measured.

- **YouTube links are preview-only.** SportIQ shows them in the official embedded player and never downloads, scrapes or captures them ([why](docs/PRIVACY_AND_RIGHTS.md)).
- **Computer-vision analysis runs on video files you upload**, provided you have the right to process them.
- **Open source, CPU-only:** every CV step runs on OpenCV, with no GPU and no proprietary model weights required.

## What it does

| Step | How | OpenCV used |
|---|---|---|
| Media validation | Container signature sniffing, ffprobe (if installed) or OpenCV probe, size/duration/dimension limits | `VideoCapture` |
| Frame sampling | Configurable FPS (default 5), presentation timestamps preserved | `VideoCapture.grab/retrieve`, `resize` |
| Shot-boundary detection | HSV histogram Bhattacharyya distance + adaptive threshold + min-shot debounce; shots typed by pitch-green ratio | `calcHist`, `compareHist`, `inRange` |
| Player detection | Default: classical pitch-segmentation blob detector. Alternatives: OpenCV HOG people detector, or any YOLO-format ONNX model via `cv2.dnn` | morphology, `connectedComponentsWithStats`, `HOGDescriptor`, `dnn`, `NMSBoxes` |
| Tracking | ByteTrack-style two-stage association, reset at every cut; IDs are shot-local | `KalmanFilter` (+ SciPy Hungarian) |
| Kit-colour groups | Torso Lab colour, k-means with separation check; abstains when unclear | `cvtColor` (Lab/HSV), `kmeans` |
| Pitch calibration (feature flag) | Manual points → homography, reprojection/hold-out error gate | `findHomography`, `perspectiveTransform` |
| Activity maps & annotation | Time-normalised footpoint heatmaps, annotated preview, shot thumbnails | `GaussianBlur`, `applyColorMap`, drawing, `VideoWriter` |

**Deliberately not measured:** possession, passes, distance, speed, player identity, ratings and xG. Highlights cannot support them. See [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md) §7.

## Repository layout

```
apps/web/            Next.js 16 (App Router, TypeScript, Tailwind 4) UI
services/cv/         FastAPI + OpenCV pipeline, SQLite job store, background worker
  app/pipeline/      media, sampling, shot_detection, detection, tracking,
                     team_clustering, pitch_calibration, metrics, annotation, runner
  app/demo/          synthetic, rights-free demo clip generator (with ground truth)
  tests/             pytest unit + integration tests
scripts/             evaluate_synthetic.py, run_demo.py
docs/                product spec, model card, evaluation, data sources, privacy & rights
data/                samples/ and annotations/ (rights-cleared material only)
```

## Run it locally

Requirements: **Python 3.11–3.12** and **Node.js ≥ 22.18**. FFmpeg is optional (used for `ffprobe` when present).

### Windows (PowerShell)

```powershell
cd services\cv
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

In a second terminal:

```powershell
cd apps\web
npm install
npm run dev
```

### macOS / Linux

```bash
cd services/cv
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --port 8000
# second terminal
cd apps/web && npm install && npm run dev
```

Open http://localhost:3000 and click **Run the demo analysis**. The API health check is at http://localhost:8000/health.

By default the analysis worker runs as a thread inside the API process (`SPORTIQ_EMBEDDED_WORKER=true`). For a separate worker process, set it to `false` and run `python -m app.worker` from `services/cv`. Configuration lives in [.env.example](.env.example). The worker also deletes old uploads and results according to the retention settings (see [docs/PRIVACY_AND_RIGHTS.md](docs/PRIVACY_AND_RIGHTS.md)).

Docker: `docker compose up --build` (API, worker, web). The compose file was written without Docker available in the build environment, so it has not been run yet.

## Tests and evaluation

```bash
# CV service: unit + integration (upload → job → worker → results, cancel, delete, retry, traversal)
cd services/cv && .venv/Scripts/python -m pytest -q        # Windows path; use .venv/bin/python on macOS/Linux

# Web: YouTube URL parser tests, type-check, lint, production build
cd apps/web && npm test && npm run typecheck && npm run lint && npm run build

# End-to-end demo from the command line, and the synthetic evaluation report
services/cv/.venv/Scripts/python scripts/run_demo.py
services/cv/.venv/Scripts/python scripts/evaluate_synthetic.py
```

Current results are in [docs/EVALUATION.md](docs/EVALUATION.md). They come from a **synthetic** clip and are not real-world accuracy claims.

## API (v1)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/youtube/resolve` | Parse + validate a YouTube URL → official embed URL, optional official metadata. Preview only. |
| POST | `/api/v1/videos` | Multipart upload (`file`, `confirm_rights=true`) → opaque `video_id` + metadata |
| GET / DELETE | `/api/v1/videos/{id}` | Metadata / delete original, derived files and results |
| GET | `/api/v1/videos/{id}/stream` | Original upload (for the overlay player), while retained |
| POST | `/api/v1/demo` | Register the synthetic demo clip as a video |
| POST | `/api/v1/analyses` | Queue an analysis `{video_id, config}` |
| GET | `/api/v1/analyses/{id}` | Job status (stage, honest progress, message) |
| GET | `/api/v1/analyses/{id}/results` | Versioned result JSON (schema 1.0) |
| POST | `/api/v1/analyses/{id}/cancel`, `/retry` | Cancel / re-run |
| GET | `/api/v1/artifacts/{analysis_id}/{name}` | Heatmaps, thumbnails, annotated preview, CSV/JSON exports |

## Status

MVP vertical slice per [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md): phases 1–4 are implemented, and phase 5 is partly done (no manual calibration UI yet). Still to do before calling the MVP complete: evaluation on held-out **real** labelled footage, a licence-reviewed learned detector, and the Phase 6 release QA. See [docs/EVALUATION.md](docs/EVALUATION.md) and [docs/MODEL_CARD.md](docs/MODEL_CARD.md).
