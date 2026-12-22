# SportIQ: rules for coding agents

Full spec: `docs/PRODUCT_SPEC.md`. Read the relevant section before changing behaviour.

## Hard rules
- **Never download, scrape, cache or extract YouTube audiovisual content.** No yt-dlp, youtube-dl, pytube, hidden endpoints, cookies, signature deciphering, or capture of the embedded player. YouTube URLs are preview-only (official embed + optional YouTube Data API v3 metadata, server-side key).
- **Never fabricate analytics.** Unsupported or insufficient metrics are `null` with a status, never `0`. No accuracy claims without a reproducible evaluation artefact.
- Track IDs are **shot-local**. Never present them as player identities. No face recognition or re-identification.
- No possession, passes, distance, speed, ratings or xG from highlights unless the spec is updated with a validated method.
- Check licences before adding models, weights, datasets or copied code; record them in `docs/MODEL_CARD.md` / `docs/DATA_SOURCES.md`. Avoid AGPL detectors (e.g. Ultralytics) unless the project decides to accept AGPL.
- Do not commit secrets, footage, or model weights (see `.gitignore`).
- Uploaded media is untrusted: validate signatures, never pass user strings to a shell, use opaque IDs, keep paths inside the data dir.

## Layout and conventions
- `services/cv` (Python 3.12, FastAPI, OpenCV 4.13 headless). OpenCV 5.x removed `HOGDescriptor` from the main wheel, so keep 4.x unless that detector is replaced.
- Pipeline stages live in `services/cv/app/pipeline/*.py`; `runner.py` orchestrates; `worker.py` runs jobs outside requests.
- Detector interface: `Detector.predict(frame) -> list[Detection]` (`detection.py`). Add new detectors to `build_detector`.
- Storage goes only through `storage/repository.py` (SQLite + filesystem), so it can be swapped later.
- `apps/web` is Next.js 16.5. Read `apps/web/node_modules/next/dist/docs/` before using Next APIs. Dynamic route params must be read inside `<Suspense>`.

## Verify before claiming done
- `cd services/cv && .venv/Scripts/python -m pytest -q`
- `cd apps/web && npm test && npm run typecheck && npm run lint && npm run build`
- `services/cv/.venv/Scripts/python scripts/evaluate_synthetic.py` regenerates `docs/evaluation_synthetic.json`. Update `docs/EVALUATION.md` if the numbers change.
