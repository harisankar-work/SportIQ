# SportIQ: rules for coding agents

Full spec: `docs/PRODUCT_SPEC.md`. Read the relevant section before changing behaviour.

## Hard rules
- **Never download, scrape, cache or extract YouTube audiovisual content.** No yt-dlp, youtube-dl, pytube, hidden endpoints, cookies, signature deciphering, or capture of the embedded player. YouTube URLs are for watching and manual tagging only: official IFrame player, playback time read for user tags (`apps/web/lib/tags.ts`, `components/tagging/`), optional YouTube Data API v3 metadata with a server-side key. Tags stay in browser storage.
- **Never fabricate analytics.** Unsupported or insufficient metrics are `null` with a status, never `0`. No accuracy claims without a reproducible evaluation artefact.
- Track IDs are **shot-local**. Never present them as player identities, and call stable tracks "track segments", never players. No face recognition or biometric re-identification. The tracker may rejoin a lost track only within the same shot, by position, motion, box size and kit colour (Amendment 8); never across a camera cut.
- Shirt-number reading (`pipeline/jersey_numbers.py`) is allowed as an experimental feature: numbers only, reported only on multi-frame agreement, linked across shots only by kit group + number. Names come only from the user's squad list (Amendment 7, `apps/web/lib/squad.ts`), shown only for a resolved kit group with a read number that the list contains; never guess, search for or infer names, and keep `too_small`/`unreadable` as `null`. Squad lists stay in the browser: never send them to the API or bake them into results, exports or video.
- Broadcast view (`pipeline/broadcast.py`) only draws what is in the results: no extrapolated players, mini-map only on shots with a validated calibration, zones are "nearest visible player" clipped to the camera's view. Generated calibrations are for the synthetic demo only (`calibration_source: "demo_generator"`), never for uploads.
- No possession, passes, distance, ratings or xG from highlights unless the spec is updated with a validated method.
- The one speed allowed is `metrics.runs` (`pipeline/runs.py`, Amendment 23): the average over 1.6 s of one track segment, only with a checked pitch calibration, otherwise `null` with a status. Never call it a top speed, add speeds up into a distance, or loosen its limits to get more runs. After changing it, re-run `scripts/run_speed_test.py` and report the result as it is. Its `moved_m` belongs to those 1.6 s only (Amendment 24). `kept_up_seconds` is a time, worded "at least"; never turn it into metres (Amendment 25).
- Team numbers from positions (`metrics.moments`, `pipeline/moments.py`, Amendments 24 and 25) are only ones a missed person can't make too large, and are always worded "at least". No team width, pitch share or exact head counts.
- Insights (`metrics.insights`, `pipeline/insights.py`, Amendments 26 and 27) only combine numbers already in the results. Counts are "x of y people who could be measured", never of the team. No causes, events, names or judgements, and an insight that isn't clear is left out. `long_run` is "at least", never "the longest". No running counts before and after a marked moment: too many people are missed when they stand close together.
- The runs view (`pipeline/runs_view.py`) paints only stored tracks, reported runs and the "at least" numbers, on calibrated shots.
- StatsBomb open data (`apps/web/lib/statsbomb.ts`, `/matches`) is fetched by the browser from StatsBomb's GitHub at runtime. Never commit, cache server-side, bundle or proxy it (their agreement forbids redistribution and commercial use), keep the attribution visible, and use hand-made events in tests. Its xG, passes and pressures are StatsBomb's data, shown as such; this does not permit SportIQ to compute those metrics from video.
- Check licences before adding models, weights, datasets or copied code; record them in `docs/MODEL_CARD.md` / `docs/DATA_SOURCES.md`. Avoid AGPL detectors (e.g. Ultralytics) unless the project decides to accept AGPL.
- Do not commit secrets, footage, or model weights (see `.gitignore`).
- `scripts/fetch_demo_clips.py` fetches only its listed, licence-checked Wikimedia Commons files (SHA-1 pinned) into git-ignored `data/demo_clips/`. Add a clip only after reading its Commons licence and recording it in `docs/DATA_SOURCES.md`; never extend it to YouTube or other sites. Demo clips are single matches of at most 2 minutes: no compilations or tributes (Amendment 8).
- `scripts/fetch_models.py` fetches only its listed detector weights (SHA-256 pinned, licence recorded in `docs/MODEL_CARD.md` / `docs/DATA_SOURCES.md`) into git-ignored `data/models/`. The default detector is YOLOX-S via `cv2.dnn` when those weights are installed (Amendment 11), the blob detector otherwise; tests pin `SPORTIQ_DETECTOR=pitch_blob` so they never depend on local weights.
- `scripts/accuracy_test.py` marks (`data/annotations/*.marks.json`) and `scripts/tracking_test.py` marks (`*.follow.json`) are made by a person. Never create, edit or pre-fill the clicks, never show detections or tracks on the marking pages, and never tune the detector or tracker on that footage.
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
- `services/cv/.venv/Scripts/python scripts/evaluate_synthetic.py` regenerates `docs/evaluation_synthetic.json`; `scripts/run_speed_test.py` regenerates `docs/evaluation_run_speed.json` (needs the World Cup demo clip and its local calibration). Update `docs/EVALUATION.md` if the numbers change.
