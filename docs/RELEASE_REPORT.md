# Release report: SportIQ MVP

Release check of 23 December 2026 (spec Phase 6), on the code after pull request 23 (tracker 0.4.0) plus the fixes listed below. Everything was run on one Windows laptop. "Checked by hand" means looked at once, by the coding agent, in the running app: it is not an accuracy figure.

## Verdict

The core paths work and every release gate but one is met in full. The open one is "README setup works on a clean machine": a fresh copy installs, tests and builds on the development laptop, but no second machine was available and the Docker setup has never been run.

| Release gate (spec section 12) | State |
|---|---|
| Core paths pass automated tests | Met: 214 service tests and 62 web tests pass. The web tests cover logic, not clicking through pages; that was done by hand |
| An authorised demo video is included or documented | Met: a synthetic clip made on demand, and three licensed clips fetched by `scripts/fetch_demo_clips.py` |
| Detector and tracker reports on held-out footage | Met: both exist. The sets are small and the tracking score is modest (below) |
| A YouTube URL never triggers a download | Met: `test_youtube_resolve_never_downloads`; no downloader in the code or dependencies |
| Every displayed metric has a definition | Met |
| Results disclose coverage and limitations | Met |
| No secrets committed | Met: a pattern search of the files and the whole git history found none |
| README setup works on a clean machine | **Partly**: see "Not tested" |

All ten user steps of the spec's definition of done (section 18) are available in the app.

## What works

- Uploading, validating, analysing, watching progress, cancelling, retrying, exporting (CSV, JSON, print) and deleting. An analysis interrupted by a service restart starts again by itself.
- Finding people in wide and medium views at 720 lines or more, and following them within a shot.
- Splitting a clip at camera cuts, leaving out close-ups and crowd views, and correcting shots by hand.
- Kit groups when the two kits are clearly different, or when you pick the kits yourself.
- The broadcast view, event markers, comparing two runs, YouTube tagging and the StatsBomb match pages.
- Pages fit at 320, 390 and about 960 pixels wide.

## What does not work well

- **Following one person for long.** Tracks still break when players cross, bunch up or blur. A clip has many more track segments than players: 232 in the 105-second NK Nafta clip.
- **Kit groups on the World Cup demo clip.** With tracker 0.4.0 the automatic grouping gives up on this clip. See "Found and left as is".
- **Small video.** Below 720 lines most players in wide views are missed (table below). The app now says so.
- **Shirt numbers.** Few are read, and only when players are large on screen. The three demo clips gave three, one and none.
- **Officials, stewards and bench staff** are boxed like players, and can join a kit group of a similar colour.

## Evaluation results

Details, method and ranges are in [EVALUATION.md](EVALUATION.md).

| What | Test set | Result |
|---|---|---|
| Finding people | Held-out real footage: 28 frames, 252 people, 3 matches | Precision 0.879, recall 0.897 |
| Following people | Held-out real footage: 32 people in nine 5-second pieces, 3 matches; scored twice | Identity recall 0.735 (95% range 0.609 to 0.874); 0.594 with tracker 0.3.0 |
| Whole pipeline | Synthetic clip, older classical detector | Detection F1 0.979, IDF1 0.972. Not evidence about real footage |

The held-out sets were marked by a person and are too small to stand for football footage in general. They were not used or rescored in this release check.

### People found, by video size

Boxes at confidence 0.35, added up over 5 frames of each demo clip, after shrinking the same frames. The boxes were not checked one by one, so this shows a trend, not an accuracy.

| Lines | 180 | 240 | 360 | 480 | 540 | 720 |
|---|---|---|---|---|---|---|
| World Cup (wide view) | 0 | 0 | 4 | 31 | 39 | 73 |
| Real Madrid–Juventus | 12 | 15 | 39 | 58 | 65 | 71 |
| NK Nafta | 7 | 16 | 46 | 62 | 64 | 66 |

## Manual review of clips

Six pictures from the annotated video of each demo clip, and the results of the test uploads.

| Kind of footage | Seen in | What happened |
|---|---|---|
| Wide shot | All three clips | Most players boxed; some in tight groups and far away are missed |
| Close-up or non-pitch view | Last shot of NK Nafta and of Real Madrid–Juventus | Left out of the analysis |
| Crowd | Real Madrid–Juventus, shots 1 and 3 | Left out; no boxes on the crowd in the pictures seen |
| Ceremony | Real Madrid–Juventus, shots 2 and 5 | Volunteers are boxed; the shots are kept out of the kit groups |
| Low resolution | A 320×180 cut of the World Cup clip | Nothing found, and the result says so |
| Heavy occlusion | World Cup free kick | Bunched players share boxes or are missed |
| Camera pan | NK Nafta, Real Madrid–Juventus shot 4 | Followed, with breaks during fast pans |
| Fast cut | Cuts in both longer clips, 2-second shots in the synthetic clip | Tracks end at every cut found |
| Replay | **Synthetic clip only**: no real demo clip has a known replay | Any shot under 2.5 seconds that follows a cut is marked "possible replay or graphic". That goes by length alone; a longer replay is treated as another shot |

## Problems found and fixed in this check

- The permission tick stayed on when another file was chosen. It now resets for every file.
- Choosing the same file again after deleting it did nothing, and files could be swapped during an upload.
- Replacing an uploaded file left the first one on the server until the retention clean-up. It is now deleted.
- Progress stood still while the broadcast view was made. It now moves with the frames written.
- Failed deletes, cancels and retries were silent. They now show an error.
- Durations just under a full minute could read "1:60".
- Small videos gave empty results without saying why. There is now a warning after upload and a limitation in the results.
- When every usable shot was set aside as crowded, the reason given was "0 tracks had enough clear torso crops". It now names the real reason.
- The broadcast view's title card called track segments "players tracked".
- The header, the match page and some titles did not fit on small phones.
- The printed report had pale text on white.
- The privacy page and model card predated squad lists, and the help text for shirt numbers gave the old limit of three agreeing frames instead of four.

## Found and left as is

**World Cup clip, automatic kit groups.** The crowd rule (Amendment 12) sets a shot aside when one kit colour has more than 11 people on screen for a second. With tracker 0.4.0 more people keep a steady track, and the maroon group reaches 12 to 13 in 11 sampled frames, because the two officials in black and the goalkeeper in light blue are nearest to it. This is match play, so the rule is wrong here, and the clip has only one shot, so no kit groups are left. The two kits themselves separate clearly (5.99, where 2.5 is needed).

Picking the kits by hand works: the same clip with four picked players gives 13 and 13 segments, with 11 unresolved. The limit was not raised to make this clip pass, because that would be fitting the rule to one demo clip. A proper fix is to keep people far from both kits out of the groups before counting, developed on several clips.

## Security and privacy checks

- Fake, empty and cut-off video files are refused with a clear message, as is an upload without the permission tick. A hostile file name is cleaned and never used as a path.
- YouTube look-alike domains, `file://` links and internal addresses are refused. The service has no function that fetches a URL a user gives it, apart from the optional official YouTube Data API lookup.
- Attempts to reach files outside an analysis folder return "not found". Other websites get no cross-site access.
- `npm audit` for the web app's runtime packages: 0 known vulnerabilities. The Python packages were **not** checked against a vulnerability database.
- There are no user accounts: anyone who can reach the service can see and delete its analyses. Run it on your own computer or a private network, not on the open internet.

## Licences

- All footage, model weights and data used are in [DATA_SOURCES.md](DATA_SOURCES.md) and [MODEL_CARD.md](MODEL_CARD.md). None of it is in the repository.
- Runtime packages use MIT, Apache-2.0, BSD, ISC, 0BSD, PSF, MPL-2.0 (`certifi`), CC BY 4.0 (`caniuse-lite` data) and LGPL-3.0 (the image library that comes with Next.js as an optional package). No GPL or AGPL package was found in their stated licences.
- **SportIQ itself has no licence file.** Until the owner adds one, others may read the code but have no permission to reuse it.

## Speed

Measured on an Intel Core Ultra 5 225H (14 cores, 15 GB of usable memory, no GPU used), Windows 11, 5 analysed pictures per second, one clip at a time with only light browser use alongside.

| Clip | Length | Time | Times the clip length |
|---|---|---|---|
| NK Nafta | 105 s | 571 s | 5.4 |
| Real Madrid–Juventus | 120 s | 463 s | 3.9 |
| World Cup | 21.8 s | 97 s | 4.5 |
| World Cup, broadcast view off, kits picked | 21.8 s | 58 s | 2.7 |

One run each, so expect some variation.

## Versions

| Part | Version |
|---|---|
| Pipeline | 0.1.0 |
| Detector | `opencv-dnn-yolox-s` 0.1.0 (YOLOX-S weights, SHA-256 pinned in `scripts/fetch_models.py`); fallback `opencv-pitch-blob` 0.4.0 |
| Tracker | `sportiq-bytetrack-style` 0.4.0 |
| Shirt-number reader | `sportiq-opencv-digit-knn` 0.2.0 |
| Broadcast view | `sportiq-broadcast` 1.0.0 |
| Service | Python 3.12.10, OpenCV headless 4.13.0.92, NumPy 2.5.5, SciPy 1.18.1, FastAPI 0.168.4, Starlette 1.11.2, Uvicorn 0.58.0, Pydantic 2.14.4, python-multipart 0.0.37 |
| Web | Node 24.22.1, Next.js 16.5.3, React 19.3.1, Tailwind CSS 4.3.3, TypeScript 5.9.3 |

## Not tested

- **Docker.** `docker-compose.yml` has never been run: Docker is not installed on the development laptop.
- **A second computer, macOS or Linux.** The fresh copy reused already downloaded web packages and the existing Python environment.
- **Browsers other than Chromium, and real phones.** Phone widths were emulated.
- **Automated browser tests.** There are none.
- **Several people using it at once, and clips near the 20-minute limit.**
- **Pitch calibration on real footage.** It is tested on synthetic footage only.
