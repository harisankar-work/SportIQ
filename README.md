# SportIQ

**See the game behind the highlights.** SportIQ turns football footage into player detections, shot-local movement tracks, activity maps and a shot timeline. It also gives an honest report of how much of the footage could actually be measured.

- **YouTube links are for manual tagging only.** SportIQ plays them in YouTube's official embedded player and lets you tag goals, shots, cards and key moments as you watch. It never downloads, scrapes, captures or automatically analyses them ([why](docs/PRIVACY_AND_RIGHTS.md)).
- **Computer-vision analysis runs on video files you upload**, provided you have the right to process them.
- **Open source, CPU-only:** every CV step runs on OpenCV, with no GPU and no proprietary model weights required.

## What it does

| Step | How | OpenCV used |
|---|---|---|
| Media validation | Container signature sniffing, ffprobe (if installed) or OpenCV probe, size/duration/dimension limits | `VideoCapture` |
| Frame sampling | Configurable FPS (default 5), presentation timestamps preserved | `VideoCapture.grab/retrieve`, `resize` |
| Shot-boundary detection | HSV histogram Bhattacharyya distance + adaptive threshold + min-shot debounce; shots typed by pitch-green ratio | `calcHist`, `compareHist`, `inRange` |
| Player detection | Default: YOLOX-S person detector (Apache-2.0, OpenCV model zoo) on the pitch area, run with OpenCV's DNN module, when its weights are installed (`scripts/fetch_models.py`); otherwise the classical pitch-segmentation blob detector. Alternatives: OpenCV HOG people detector, or any YOLO-format ONNX model via `cv2.dnn` | `dnn.readNetFromONNX`, morphology, `connectedComponentsWithStats`, `HOGDescriptor`, `NMSBoxes` |
| Tracking | ByteTrack-style two-stage association that allows for the camera panning and zooming, reset at every cut; IDs are shot-local | `KalmanFilter`, `calcOpticalFlowPyrLK`, `phaseCorrelate`, `estimateAffinePartial2D` (+ SciPy Hungarian) |
| Kit-colour groups | Torso Lab colour, k-means with separation check; abstains when unclear, in shots where one group has more people on screen than a team fields (11), and when the shots that agree on a pair hold under half the footage. Or pick a few players of each kit on the results page: their shirt colours set the two kits | `cvtColor` (Lab/HSV), `kmeans` |
| Shirt numbers (experimental) | Kit-contrast mask, digit components, HOG + k-nearest-neighbours, multi-frame vote; abstains when too small | `threshold` (Otsu), `connectedComponentsWithStats`, `HOGDescriptor`, `ml.KNearest` |
| Pitch calibration | Click ≥ 4 landmarks on a wide shot in the UI → homography with an error gate; four-point fits flagged as unverified | `findHomography`, `perspectiveTransform` |
| Camera-motion compensation | Pitch corners (players masked) tracked with Lucas-Kanade flow, RANSAC similarity per frame, chained within a shot, so one calibration covers a panning shot | `goodFeaturesToTrack`, `calcOpticalFlowPyrLK`, `estimateAffinePartial2D` |
| Broadcast view | Second pass over the upload: glowing kit-colour rings (true 1 m circles on calibrated shots), shirt-number tags, camera-compensated trails, team-shape hulls, live mini-map with camera field of view and nearest-visible-player zones, title card, shot lower-thirds; plus a tactical-snapshot image | `warpPerspective`-style projection, `fillPoly`, `convexHull`, `GaussianBlur`, `addWeighted`, `VideoWriter` (VP8) |
| Activity maps & annotation | Time-normalised footpoint heatmaps, annotated preview, shot thumbnails | `GaussianBlur`, `applyColorMap`, drawing, `VideoWriter` |

### Real match analysis (StatsBomb open data)

`/matches` lists the matches StatsBomb publishes for free (World Cups, Euros, La Liga 2004–2021 with Messi's Barcelona, Champions League finals, women's competitions and more). Opening one shows, with no manual input: the score and key moments, team stats (StatsBomb xG, shots, passes, pressures), a shot map sized by xG, the freeze frame of any shot (where every player stood), an xG race chart, both passing networks up to each team's first change, and defensive-action heatmaps. You can paste the YouTube highlights to watch them in YouTube's embedded player next to the charts.

The browser fetches the data from StatsBomb's GitHub each time; SportIQ never stores, bundles or redistributes it. That follows the [StatsBomb Public Data User Agreement](https://github.com/statsbomb/open-data/blob/master/LICENSE.pdf): analysis and research only, no redistribution, no commercial use. **If you publish screenshots or analysis, credit StatsBomb with their logo** (from statsbomb.com/media-pack). StatsBomb also asks users to register at statsbomb.com/resource-centre. Logic lives in `apps/web/lib/statsbomb.ts`; its tests use hand-made events only.

### Picking the kits

When kit grouping abstains or groups the wrong people, open "Pick the kits yourself" on the analysis page. The original upload pauses on an analysed frame with the track-segment boxes drawn on top: click two or three players of each kit, ideally from different shots, and re-run. The new analysis measures their shirt colours from the video and puts each track segment in the kit it is clearly closest to; anyone else stays unresolved. Only the frame time, the box and the kit are sent, never names or track IDs (spec Amendment 14).

When SportIQ uses a shot that isn't match play, or skips one that is, open "Review and correct shots" under the shot timeline. Watch each shot, see why it was used or skipped, then leave it out, use it, or change its type, and re-run. A shot you leave out adds nothing to the results, and every shot you changed is marked as your decision (spec Amendment 15).

To mark a goal, shot, corner, free kick or other event, pause the player on it and press its button underneath. Markers sit on the shot timeline: click one to jump back to that moment with the tracking drawn. They are your own notes, not detected events. They stay in your browser, survive a re-run of the same video, and export as CSV or JSON (spec Amendment 16).

To compare two analyses, press **Compare** on an analysis page, or **Compare two** on the home page. Two runs of the same video show what your kit picks or shot corrections changed. Two different clips are listed side by side without a winner, because the camera and length differ (spec Amendment 17).

### Squad lists (team and player names you supply)

On an analysis page, name the two kit groups and paste each squad ("9 Karim Benzema", one per line), or fill both from a StatsBomb match's lineups. A read shirt number then shows that player's name, but only when the kit groups were resolved and your list has the number, and the name is labelled as coming from your list. SportIQ never guesses names or recognises faces. Squad lists are kept only in your browser.

### Manual match tagging (YouTube)

`/tag` takes a YouTube link and opens `/tag/<videoId>`: the video plays in YouTube's IFrame Player API (privacy-enhanced host), and keyboard shortcuts tag the current playback time. G goal, S shot, V save, H big chance, C corner, K free kick, F foul, O offside, Y/R cards, U substitution, M key moment; A/B/N choose the side; digits add a shirt number; Space, ← and → control playback; Ctrl/⌘+Z undoes. Tags can be edited, nudged ±1 s and clicked on a timeline to seek. The page shows a running score and per-side counts and exports CSV or JSON. Tags are saved in the browser's local storage only; the server never receives them. Logic and validation live in `apps/web/lib/tags.ts`.

**Deliberately not measured:** possession, passes, distance, speed, player identity, ratings and xG. Highlights cannot support them. See [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md) §7.

## Repository layout

```
apps/web/            Next.js 16 (App Router, TypeScript, Tailwind 4) UI
services/cv/         FastAPI + OpenCV pipeline, SQLite job store, background worker
  app/pipeline/      media, sampling, shot_detection, detection, tracking,
                     team_clustering, jersey_numbers, pitch_calibration, camera_motion,
                     broadcast, metrics, annotation, runner
  app/demo/          synthetic, rights-free demo clip generator (with ground truth)
  tests/             pytest unit + integration tests
scripts/             evaluate_synthetic.py, accuracy_test.py, tracking_test.py, run_demo.py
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

For the better player detector, fetch its weights once (35.9 MB from OpenCV's model zoo, SHA-256 checked, saved in git-ignored `data/models/`):

```bash
services/cv/.venv/Scripts/python scripts/fetch_models.py      # Windows path; use .venv/bin/python on macOS/Linux
```

With the weights in place the API uses YOLOX automatically (`SPORTIQ_DETECTOR=auto`); without them it falls back to the classical detector and says so in each result. `/health` shows which detector is active.

Open http://localhost:3000 and click **Run the demo analysis**. The API health check is at http://localhost:8000/health.

By default the analysis worker runs as a thread inside the API process (`SPORTIQ_EMBEDDED_WORKER=true`). For a separate worker process, set it to `false` and run `python -m app.worker` from `services/cv`. Configuration lives in [.env.example](.env.example). The worker also deletes old uploads and results according to the retention settings (see [docs/PRIVACY_AND_RIGHTS.md](docs/PRIVACY_AND_RIGHTS.md)).

Docker: `docker compose up --build` (API, worker, web). The compose file was written without Docker available in the build environment, so it has not been run yet.

## Run it in GitHub Codespaces (free, nothing runs on your computer)

The repository has a [dev container](.devcontainer/devcontainer.json), so GitHub can run the whole app (analysis API and web app) on its own machines, and you use it in the browser.

1. On the repository page on GitHub, click **Code → Codespaces → Create codespace on main**.
2. Wait for the setup (several minutes the first time). It installs the Python service and the web app, fetches the YOLOX weights and the three demo clips, and builds the web app.
3. When it finishes, SportIQ opens in a new browser tab. If it doesn't, open the **Ports** tab and click the globe next to port 3000 (SportIQ).

Only port 3000 is used: the web app passes `/sportiq-api/*` through to the API inside the codespace (`SPORTIQ_API_PROXY_TARGET` in [apps/web/next.config.ts](apps/web/next.config.ts)), so the API is never exposed. Forwarded ports are private by default, so only you, signed in to GitHub, can open it.

To analyse a demo clip, run this in the codespace's terminal (or upload your own clip from the web page):

```bash
services/cv/.venv/bin/python scripts/fetch_demo_clips.py --analyse http://127.0.0.1:8000 --only wc22_valencia --no-broadcast
```

`--no-broadcast` skips the broadcast view video, which can take as long as the analysis itself; on the upload page, untick **Render the broadcast view video** for the same.

**Cost.** GitHub Free accounts get 120 core-hours of Codespaces a month (60 hours on the default 2-core machine, 30 on a 4-core one) and 15 GB-month of storage. Without a payment method on your account, GitHub stops your codespaces when the allowance is used up instead of charging you ([GitHub's billing page](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces)). A codespace stops by itself after 30 minutes without activity; stop it from **Code → Codespaces** when you are done, and delete it when you no longer need it, since stored codespaces count against the storage allowance.

**Speed.** On 2 cores the YOLOX detector takes about 1.3 s a frame (measured with 2 threads on a laptop), so a 2-minute clip takes roughly a quarter of an hour or more, plus the time to render the broadcast view video (on the laptop that took about as long as the analysis itself; switch it off as above). A 4-core machine (**Code → Codespaces → … → New with options**) is about twice as fast and uses the allowance twice as fast.

## Tests and evaluation

```bash
# CV service: unit + integration (upload → job → worker → results, cancel, delete, retry, traversal)
cd services/cv && .venv/Scripts/python -m pytest -q        # Windows path; use .venv/bin/python on macOS/Linux

# Web: YouTube URL parser and tagging tests, type-check, lint, production build
cd apps/web && npm test && npm run typecheck && npm run lint && npm run build

# End-to-end demo from the command line, and the synthetic evaluation report
services/cv/.venv/Scripts/python scripts/run_demo.py
services/cv/.venv/Scripts/python scripts/evaluate_synthetic.py                    # reference numbers, classical detector
services/cv/.venv/Scripts/python scripts/evaluate_synthetic.py --detector yolox    # wiring check only: YOLOX does not see drawn players
services/cv/.venv/Scripts/python scripts/accuracy_test.py --help                      # held-out real footage: prepare, mark by hand, score
services/cv/.venv/Scripts/python scripts/tracking_test.py --help                      # the same for following people through a shot
```

Current results are in [docs/EVALUATION.md](docs/EVALUATION.md). Most come from a **synthetic** clip and are not real-world accuracy claims. Finding people also has a first small test on real matches (28 frames).

### Real-footage demo clips

Three freely licensed real clips, each from a single match and at most 2 minutes long (a 2022 World Cup goal, 2 minutes of Real Madrid–Juventus fan clips from 2013, and NK Nafta 1903's own highlights of a 3–2 win over Kaposvári Rákóczi), can be fetched from Wikimedia Commons and prepared for the demo. Compilations and tributes are left out on purpose: they mix matches and kits, which confuses kit groups and squad lists.

```bash
services/cv/.venv/Scripts/python scripts/fetch_demo_clips.py                               # about 220 MB of downloads into data/demo_clips/
services/cv/.venv/Scripts/python scripts/fetch_demo_clips.py --analyse http://localhost:8000  # also upload + start analyses
```

Every file is checked against the SHA-1 that Commons publishes. The re-encoded videos are not bit-identical to the spot-check copies, so results can differ a little. Built videos are reused on later runs (`--rebuild` forces a rebuild), and `data/demo_clips/CREDITS.md` lists authors and licences (CC BY 3.0, CC BY 4.0, CC BY-SA 3.0). The folder is git-ignored: the clips are never committed. Credit the authors if you publish anything made from them. The script only fetches these listed Commons files; it is not a general downloader and must never be pointed at YouTube.

## API (v1)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/youtube/resolve` | Parse + validate a YouTube URL → official embed URL, optional official metadata. Preview only. |
| POST | `/api/v1/videos` | Multipart upload (`file`, `confirm_rights=true`) → opaque `video_id` + metadata |
| GET / DELETE | `/api/v1/videos/{id}` | Metadata / delete original, derived files and results |
| GET | `/api/v1/videos/{id}/stream` | Original upload (for the overlay player), while retained |
| POST | `/api/v1/demo` | Register the synthetic demo clip as a video |
| POST | `/api/v1/analyses` | Queue an analysis `{video_id, config}` |
| GET | `/api/v1/analyses?limit=&offset=` | Recent analyses, newest first, with file name and duration (home page list). Lists every stored analysis: the service is single-user with no accounts |
| GET / DELETE | `/api/v1/analyses/{id}` | Job status (stage, honest progress, message) / delete one finished analysis and its files, keeping the video (409 while queued or running) |
| GET | `/api/v1/analyses/{id}/results` | Versioned result JSON (schema 1.0) |
| POST | `/api/v1/analyses/{id}/cancel`, `/retry` | Cancel / re-run |
| GET | `/api/v1/artifacts/{analysis_id}/{name}` | Heatmaps, thumbnails, annotated preview, CSV/JSON exports |

## Status

MVP vertical slice per [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md): phases 1–5 are implemented, including the calibration UI and the broadcast view (spec Amendment 3). Finding people and following them both have a first small test on held-out **real** footage. Following is the weak part: SportIQ found the person at 94% of checks and kept them on one track segment at 74% (59% before the tracker allowed for camera movement). The Phase 6 release check is done: what works, what doesn't and what was not tested is in [docs/RELEASE_REPORT.md](docs/RELEASE_REPORT.md). Still open: trying the setup on a second machine and with Docker. See also [docs/EVALUATION.md](docs/EVALUATION.md) and [docs/MODEL_CARD.md](docs/MODEL_CARD.md).
