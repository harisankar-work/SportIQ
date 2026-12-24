# Evaluation

## Status

| Evaluation set | Status |
|---|---|
| Synthetic clip (OpenCV-rendered, with ground truth) | ✅ Automated: `scripts/evaluate_synthetic.py` → `docs/evaluation_synthetic.json` |
| Held-out **real** broadcast footage: detection | ✅ First result, small set: 28 frames from 3 matches, precision 0.879, recall 0.897 (`scripts/accuracy_test.py` → `docs/evaluation_real_detection.json`, below) |
| Held-out real footage: following a person (identity recall) | ⚠️ Small set, scored twice: 32 people in nine 5-second pieces from 3 matches, identity recall 0.594 with tracker 0.3.0 and 0.735 with 0.4.0 (`scripts/tracking_test.py` → `docs/evaluation_real_tracking.json`, below) |
| Held-out real footage: a larger picture for the detector (Amendment 28) | ❌ Tried once, not made the default: recall 0.897 → 0.917, precision 0.879 → 0.846, identity recall 0.735 → 0.787, about twice the detection time (`docs/evaluation_real_larger_picture.json`, below) |
| Held-out real footage: full tracking metrics (HOTA/IDF1/MOTA) | ❌ Not yet: needs everyone labelled in every frame (e.g. SoccerNet-Tracking, subject to its terms) |
| Real footage: shot boundaries, team colour, calibration | ⚠️ Hand spot check only (3 clips, below); no labelled evaluation |
| Real footage: YOLOX-S detector vs the blob detector | ⚠️ Hand check of crop montages and busiest frames on the 3 demo clips (below); no labelled evaluation |
| Real footage: kit grouping with crowds and a third shirt colour (Amendment 12) | ⚠️ Hand check of crop montages on the 3 demo clips (below); no labelled evaluation |
| Real footage: officials set aside from kit groups (Amendment 22) | ⚠️ Hand check of crops and replays on the 3 demo clips it was designed on (below); no labelled evaluation |
| Real footage: pitch map | ⚠️ One clip, one calibration: positions within 0.51 m of the painted lines for 95% of 1,314 positions (below) |
| Real footage: running speeds (Amendment 23) | ⚠️ One clip, one calibration, seven runs: a second measurement within 1.7 km/h of every speed shown (`scripts/run_speed_test.py` → `docs/evaluation_run_speed.json`, below); not compared with a known speed |
| Real footage: per-shot kit pairs need most of the footage (Amendment 13) | ⚠️ 2,107 replays of kit grouping on saved shirt colours of the 3 demo clips (below); no labelled evaluation |
| Real footage: kit groups from picked players (Amendment 14) | ⚠️ Hand checks on two clips with one set of picks each, and replays of random picks on the 3 demo clips (below); no held-out evaluation |
| Real footage: shots corrected by the user (Amendment 15) | ⚠️ One before-and-after check on one clip (below); shot typing itself has no labelled evaluation on real footage |
| Real footage: shirt numbers | ⚠️ Hand spot check only (14 reads on the first clips; 4 on the current demo clips with the blob detector, 6 with YOLOX, below); needs footage with per-track shirt-number labels |

**The MVP release gate "detector and tracker evaluation reports are generated on held-out footage"** now has a first small report for each. The gate asks for reports, not for a score: the tracking result is still modest, and both sets are too small to stand for football footage in general. The synthetic numbers below only check that the pipeline is wired correctly and guard against regressions. They do **not** show how SportIQ performs on real broadcast footage, where lighting, motion blur, crowding, camera zoom and graphics make detection much harder.

## Held-out detection results (YOLOX-S detector 0.1.0, 23 Dec 2026)

One person marked everyone on the pitch in 30 frames from three matches that were never used to develop SportIQ. Two frames show no pitch and were skipped. Confidence threshold 0.35, frames 1280 px wide.

| Footage | Frames | People marked | Found | Missed | Wrong boxes | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|
| Zulia v Portuguesa, 2026 (TV broadcast) | 14 | 108 | 98 | 10 | 16 | 0.860 | 0.907 | 0.883 |
| New Zealand v Canada U-17, 2018 (from the stands) | 7 | 75 | 68 | 7 | 6 | 0.919 | 0.907 | 0.913 |
| Zenit v Chelsea, 2021 (from the stands) | 7 | 69 | 60 | 9 | 9 | 0.870 | 0.870 | 0.870 |
| **All** | **28** | **252** | **226** | **26** | **31** | **0.879** | **0.897** | **0.888** |

95% range from redrawing the frames: precision 0.836–0.919, recall 0.830–0.945. Three matches are too few to say how SportIQ does on football footage in general.

**What the errors were.** Every miss and wrong box was looked at by eye after scoring. This sorts the errors; it does not change the numbers above.

- *26 misses.* 13 are people overlapping or partly hidden by another, usually two people in one box. 10 are in three close-up frames. 2 are players at the far side, one of them partly behind the goal. For 1, at the frame edge, the click fell just outside a correct box.
- *Close-ups are the weak spot.* Those three frames hold 11 people and SportIQ found 1. The detector only looks at the picture from a little above the top of the visible grass, so in a close-up it cuts people off at the chest or leaves out their heads, and in one frame it found no pitch at all. In the other 25 frames it found 225 of 241. That split was made after seeing the results, so it explains the score and is not a second score.
- *31 wrong boxes.* 22 are real people who are not on the pitch: 8 touchline officials and 14 others beside or behind it (staff, stewards, camera operators, spectators). 2 are players the marker missed. 3 are on a marked player, but the click fell outside the box, twice because the box was cut short. 4 are not people, or can't be made out: a ball on a cone, two flags and a blur.
- *Marks were not corrected after scoring.* Before scoring, the marks were seen to lack most assistant referees and about five partly hidden players, and to have a few clicks slightly off the player. The instructions asked for people just outside the lines to be boxed as "unsure"; none were, so those detections count as wrong. That lowers precision.
- *23 boxes hold more than one clicked person.* Often that is two people standing close, each with a box; it also covers the merged players above.

This footage must stay held out. A fix for close-ups has to be developed on other clips and only then checked here.

## Held-out tracking results (YOLOX-S 0.1.0, 23 Dec 2026)

| | Tracker 0.3.0 | Tracker 0.4.0 (allows for camera movement) |
|---|---|---|
| **Identity recall** (95% range from redrawing the pieces) | **59%** (45–74%) | **74%** (61–87%) |
| New Zealand v Canada / Zulia v Portuguesa / Zenit v Chelsea | 73% / 61% / 43% | 90% / 69% / 61% |
| On any segment | 144 of 155 | 145 of 155 |
| Changes of segment | 50 | 28 |
| People never lost or changed | 5 of 32 | 13 of 32 |
| Segments holding several of the followed people | 6 | 0 |

These are the only two times this set has been scored. Tracker 0.4.0 was designed on the demo clips, frozen, and then scored here once. The idea for it did come from this set's errors (below), so the second score may flatter it a little. A new headline number needs new matches. The two ranges overlap, but both trackers were scored on the same people, and all three matches improved.

It is still not enough to treat a segment as one player: 19 of 32 people were lost or changed at some check within five seconds.

### How the fix was checked during development

On the three demo clips only. There are no labels there, so this is a development check, not an accuracy claim.

- *Which joins keep the shirt colour.* Where the two trackers joined boxes differently, the share of joins between clearly different shirts was 49% for 0.3.0 and 12% for 0.4.0 on NK Nafta v Rákóczi, 34% and 15% on Real Madrid v Juventus, and 29% and 11% on the World Cup clip (which hardly pans: 34 such joins in all). 0.4.0 also made more joins.
- *Segments.* Median length went from 3.0 to 5.0 s, 3.4 to 3.7 s and 6.2 to 6.8 s, with fewer sudden shirt changes inside segments on all three.
- *Against 25 pictures a second.* On the fast-panning parts of the Nafta clip, segments were compared with tracking at 25 pictures a second, where nobody moves far between pictures: changes fell from 245 to 76. The same check was dropped for Real Madrid v Juventus, because that video repeats pictures and then jumps, so the reference itself was wrong in places.
- *Tried and left out.* Stopping the motion model on repeated pictures helped some measures and hurt others.

### First result (tracker 0.3.0)

One person followed people drawn by lot through nine 5-second pieces of the same three matches, one click a second. 36 people were drawn. Two were skipped, and two left the picture before the first check and could not be scored.

| Footage | People | Checks | On any segment | On their main segment (identity recall) | Changes of segment | Never lost or changed |
|---|---|---|---|---|---|---|
| New Zealand v Canada U-17, 2018 (from the stands) | 12 | 52 | 51 (98%) | 38 (**73%**) | 12 | 2 |
| Zulia v Portuguesa, 2026 (TV broadcast) | 9 | 54 | 51 (94%) | 33 (**61%**) | 18 | 2 |
| Zenit v Chelsea, 2021 (from the stands) | 11 | 49 | 42 (86%) | 21 (**43%**) | 20 | 1 |
| **All** | **32** | **155** | **144 (93%)** | **92 (59%)** | **50** | **5 (16%)** |

95% range for identity recall from redrawing the pieces: 45–74%. Nine pieces from three matches are too few to say how SportIQ does on football footage in general.

**SportIQ usually finds the person but does not keep hold of them.** Only 5 of 32 people kept one segment at every check. Six segments held more than one of the followed people. Treat a track segment as a short stretch of movement that may switch to someone else, and never as one player.

**What the errors were**, looked at after scoring. This explains the score and is not a second score:

- *Fast camera movement goes with most of the changes.* The table takes each second in which a person was on a segment at both ends, and sorts it by the largest sideways shift between two pictures (a rough estimate from the whole picture, 1280 px wide). The tracker predicts where a player will be from their recent movement in the picture. It did not take the camera's movement into account (0.4.0 does).

| Largest shift between two pictures | Seconds | Segment changed |
|---|---|---|
| Under 40 px | 37 | 3 (8%) |
| 40 px or more | 68 | 42 (62%) |

- *Segments jump to other people.* In 25 of the 50 changes, the old segment carried on without the person.
- *Camera cuts were not the cause.* SportIQ saw no cut inside any of the nine pieces, which is right.
- *11 checks on no segment.* Six are in one Zenit v Chelsea piece that starts as a close-up and has very blurred pictures.

**Clicks corrected before scoring.** The marker said the job was hard and that there might be mistakes, so all clicks were checked on the pictures alone, before SportIQ had been run on these pieces. Three people were sent back: one whose last click was on nobody, one where the first click was on a team-mate, and one whose starting dot sat between two players. The marker redid those, and one more by accident. Nothing was changed after scoring. A few clicks on very blurred pictures could not be confirmed.

This footage must stay held out. Any further tracker fix has to be developed on other clips and only then checked here, once.

## How the held-out detection test works

`scripts/accuracy_test.py` measures how well SportIQ finds people in single frames of footage it was not developed on.

1. `prepare` takes evenly spaced frames from a clip. They are picked by time only, never by what the detector finds.
2. `mark` opens a local page where a person clicks everyone on the pitch, once each. The page never shows SportIQ's boxes.
3. `score` runs the app's detector, with the app's own confidence threshold and filters, on the same frames. It refuses to give numbers until every frame is marked or skipped. It writes `docs/evaluation_real_detection.json`.

A box is right when a clicked person is inside it, with one box per person and one person per box. Areas marked "unsure" (people who can't be told apart, and anyone just outside the pitch lines) count neither for nor against. The report gives precision, recall and F1, overall and per clip, a 95% range from redrawing the frames, and how many boxes hold more than one clicked person.

**Why clicks and not boxes.** The first round of marking asked for a box round each person. Before any score was run, the boxes were looked at on their own: many covered only a head, and some people and most referees were unmarked, so an overlap score would have measured the marking. The method was changed to clicks and all frames were blanked to be marked again. The detector was first run on these frames after the second round was finished.

What it does not measure: how tightly boxes fit (so there is no IoU or average precision, and an oversized box can still count as right), tracking, kit groups, shirt numbers, shot types, or the detections the tracker later drops or fills in. The set is small and frames of one clip are alike, so the true uncertainty is wider than the range shown.

A dry run on 8 synthetic frames, marked from the generator's own ground truth and scored with the blob detector, gave 117 of 120 people found and no wrong boxes. Two boxes held more than one person: the blob detector merges players who overlap. That checks the tool, not SportIQ.

## How the held-out tracking test works

`scripts/tracking_test.py` measures how well SportIQ keeps hold of the same person through a shot, on the same three matches.

1. `prepare` takes 5-second pieces that start at frames already marked for the detection test: three per match, evenly spread over the usable frames. Four of the people marked there are drawn by lot, so nobody is chosen for being easy or hard to follow. Frames with fewer than four people, and pieces with a camera cut, are left out.
2. `mark` opens a local page that plays one second at a time. A person clicks the same player after each second, or says they can't be seen. The page never shows SportIQ's boxes or tracks.
3. `score` runs the app's whole analysis, with its default options, on the same pictures at the app's 5 pictures a second. It gives no numbers until everyone is followed or skipped. It writes `docs/evaluation_real_tracking.json`.

At each check, the person is on the track segment whose box holds the click. The main number is **identity recall**: each person gets one main segment and each segment one person, and it is the share of checks spent on that main segment. The report also gives how often someone was on any segment, changes of segment, how many people were never lost or changed, and segments that held several followed people.

**Camera cuts are declared by eye** (`--cuts`), from the pictures alone. The first version used the app's own cut finder, and a look at every candidate showed it was wrong three times in 25: it missed the cuts after Zulia v Portuguesa frames 2 and 12, and took a fast camera swing after Zenit v Chelsea frame 5 for a cut. Choosing pieces with it would have hidden SportIQ's own mistakes. No clicks had been made and no tracks looked at by then.

What it does not measure: tracks on nobody or on people who weren't drawn (so it is not HOTA, IDF1 or MOTA), changes that happen and undo themselves between two checks, and longer shots. Each piece is analysed alone, so kit grouping has less to go on than in a full clip. The start point is the click from the detection test, and a few of those lie just beside the player.

A dry run on the synthetic clip, with the generator's own ground truth as the clicks and the blob detector, gave an identity recall of 0.983 (236 of 240 checks, 40 people, 4 changes). The full synthetic evaluation gives an IDF1 of 0.969 for the same tracker (0.3.0). That checks the tool, not SportIQ.

## Synthetic clip results (pipeline 0.1.0, blob detector 0.4.0, tracker 0.4.0, number reader 0.2.0, 23 Dec 2026)

These reference numbers use the classical blob detector. The default detector on real footage is now YOLOX-S when its weights are installed (Amendment 11); its synthetic run is a wiring check only and is reported after the table.

Clip (generator v2.0): 40 s, 1280×720, 25 fps, 7 shots. A regulation pitch is rendered top-down and warped through a known camera homography, so pans and zooms are geometrically consistent and every player has a true pitch position. Two wide shots show two 11-player teams plus a referee while the camera pans (one shot with team A building an attack, one with team B pressing). Two closer shots show 8 numbered players each, with several numbers in both, and there are three "replay" cutaways. Analysed at 5 fps with the default `opencv-pitch-blob` detector, confidence 0.35. The run uses the generator's landmarks as pitch calibration, exactly as the demo button does. The closer shots are mostly grass, so the shot classifier labels them "wide".

| Area | Metric | Value |
|---|---|---|
| Detection (IoU ≥ 0.5) | Precision / Recall / F1 | 0.984 / 0.973 / 0.979 (0.986 / 0.977 / 0.982 with detector 0.1.0) |
| Tracking | MOTA / IDF1 | 0.954 / 0.972 (tracker 0.3.0: 0.954 / 0.969; detector 0.1.0: 0.960 / 0.964 with rejoining, 0.955 / 0.938 without) |
| | ID switches · predicted tracks for 60 GT identities | 9 · 81 (detector 0.1.0: 10 · 82 with rejoining, 22 · 94 without) |
| | Mostly tracked / mostly lost | 58 / 0 |
| Shot boundaries (±0.5 s) | Precision / Recall / F1 (6 cuts) | 1.0 / 1.0 / 1.0 |
| Team colour | Accuracy on assigned tracks · abstention rate | 1.0 · 11.1% |
| Shirt numbers | Precision of reported numbers · recall on readable players | 1.0 (14/14) · 0.875 (14/16) |
| | False reads on players too small to read · correct cross-shot links | 0 · 4 of 4 |
| Pitch projection | Median / 90th percentile / max error of projected footpoints | 0.26 m / 1.58 m / 1.72 m (2,593 observations, 4 calibrated shots, 0 lost camera frames) |
| Running speeds (Amendment 23) | Median / largest error against the known speed | 0.3 km/h / 1.5 km/h (14 runs, each on one player throughout) |
| Coverage | Usable footage | 82.5% (cutaways excluded) |
| Runtime | Wall time · per source minute | 128.6 s · 193 s/min, with the runs view video and while another video was being rendered; two earlier runs of the same day took 92.0 s and 103.5 s. Without the runs view it took 52.1 s. Earlier runs on this machine took 34–104 s. Tracker 0.4.0 adds under 0.03 s a picture to measure the camera's movement. Since tracker 0.3.0 the shirt colour is measured on every frame of every track (it was every other frame, at most 12 per track), which adds a little time. |

**YOLOX-S on the synthetic clip** (`evaluate_synthetic.py --detector yolox` → `docs/evaluation_synthetic_yolox.json`): precision / recall / F1 0.996 / 0.704 / 0.825, MOTA / IDF1 0.696 / 0.800, 14 ID switches, 31 of 60 identities mostly tracked and 16 mostly lost, no shirt numbers. The players here are flat drawn shapes; YOLOX, trained on photographs, finds most of them in the wide shots but none of the larger figures in the medium shots, which is also where every readable number is. This says nothing about real footage in either direction; it shows that the decoder, the pitch filter and the rest of the pipeline run end to end. Runtime 134.7 s against 74.9 s with the blob detector, both including the overlay video.

What the numbers mean:
- **Rejoining lost tracks** (tracker 0.2.0) hands a new detection back to a track of the same shot that lost its player in the last 1.6 s, when it is where that player should be, about the same size, and in the same kit colour. On this clip it cut ID switches from 22 to 10 and predicted tracks from 94 to 82, and raised IDF1 from 0.938 to 0.964, with no change to kit-colour accuracy or shirt numbers. The rejoin rules were written before this run and not tuned on it. Tracks still never cross a camera cut.
- **Detectors 0.2.0 and 0.3.0 find the pitch from its own colour.** The broad green mask also caught trees and grass banks behind the pitch, and gaps in the foliage became false "players"; on the NK Nafta demo clip that made 35 boxes in one frame, mostly trees, and the kit grouping split "trees" from "players". The detector now keeps only green that matches the median grass colour at the bottom of the frame. On this synthetic clip, which has no trees, it costs a little detection (F1 0.982 → 0.979) and leaves tracking about the same. Pitch-projection error fell (median 0.68 → 0.26 m), apparently because box bottoms sit closer to the feet; that was not a goal of the change.
- **Detector 0.3.0 drops grass-coloured blobs.** Narrowing the pitch colour (0.2.0) let lighter mowing stripes through as candidates: on the NK Nafta clip 104 of 302 stable tracks were plain grass. A blob is now kept only if at least 8% of its pixels differ by more than 25 Lab units from the grass around it. In a hand check the grass patches scored at most 3% and real players, small and blurred ones included, at least 18%. Across six Nafta frames the check removed 27 boxes, all on grass or the sideline, and none on the other two demo clips. No change on this synthetic clip.
- **Detector 0.4.0 splits players out of strips, keeps yellow shirts, and drops oversized boxes.** Three changes, none of which moves a number on this synthetic clip:
  - *Players joined by a strip.* Players running along the far touchline of the NK Nafta clip stand in a worn, dirt-coloured run-off about 10 px tall, which joined them into one blob wider than a person; the whole blob was rejected (5 boxes where about 15 players were visible). A blob too wide or too big for one person is now split with a vertical opening that keeps only vertical runs at least 2.2% of the frame height, which removes the strip but not bodies. A piece must be upright, at least 1.8 times that run tall, pass the usual player tests, and have at least 18% of its pixels more than 25 Lab units from both the nearby grass and the material removed. Hand check of every new box on frames sampled every 6 s from the three demo clips: 32 new boxes, 30 of them people, the other two a blurred grey shape and a white blob. Splitting sparse blobs as well was tried and dropped: 6 of the 10 pieces in the same sample were goal nets and frames.
  - *Yellow shirts.* Fluorescent yellow shirts are inside the grass hue range, so the referee and keepers on the Nafta clip and Ecuador's kit on the World Cup clip were cut down to shorts and legs, and the referee's shirt colour was measured from black shorts. Pixels more than 1.25 times brighter and at least 4 hue steps yellower than the pitch's grass are no longer grass. Measured on the demo clips: yellow-shirt pixels were at least 1.23 times brighter and 4–8 steps yellower, and at most 0.7% of grass pixels meet both. Requiring "brighter and more saturated" instead missed Ecuador's kit on a pitch that is already saturated. A test with a half-shadowed pitch checks that sunlit grass stays grass. On frames sampled every 4 s, 25 World Cup boxes changed, nearly all Ecuador players now boxed whole.
  - *Oversized boxes.* A box more than 4.5 times the median box height of its frame (with at least six boxes) is dropped. With the two changes above, advertising boards and photographers inside the pitch outline of the World Cup clip became a stable track in a kit group (5.3–9.4 times the median). Goal frames were 2–9 times, and real single players reached 4.4 times. A box holding three overlapping players (5.1 times) is also dropped in some frames.
- **Kit colour now comes from the shirt.** The torso colour used to leave out every green pixel as grass, which erased green kits: the green team of the Nafta clip was measured from skin, shadow and numbers, and mixed with the blue team. Pixels are now left out only when close to the grass right around the player, and groups are compared with lightness in CIE proportions (OpenCV's 8-bit L* is stretched to 0–255, so it counted about 2.5 times too much). Both are needed: with either one alone, Nafta's kits did not separate or separated wrongly. No change on this synthetic clip.
- **Tracks are split where the shirt switches kit** (tracker 0.3.0, Amendment 10). After a first kit grouping, each stable track's per-frame shirt colour is compared with the two kits, and the track is cut where it switches from one to the other for at least 1 s; the pieces are grouped again. The rule was designed on the three demo clips, not on this synthetic clip: on colours recorded from the previous runs it proposed cuts in 27 tracks (20 on Nafta, 5 on Real Madrid–Juventus, 2 on the World Cup clip), each checked by hand against crops of the frames before and after the cut. 26 were real changes: a swap to an opponent, a box drifting onto an opponent, or a stretch where the box held players from both teams. One was unclear: the middle piece of a Nafta track is the same blue player with a green player behind him in the box. With the pipeline, the same 27 tracks were split: 20 on Nafta into 44 pieces, 5 on Real Madrid–Juventus into 10, and 2 on the World Cup clip into 5. Every piece that shows one player went into that player's kit group, two pieces went to unresolved, and pieces where the box holds players from both teams took the group of the one they show most. Before, each of these 27 tracks had a single group (or none) and was wrong for part of its length. On the World Cup clip, regrouping with the pieces also left two non-player boxes unresolved that had been in the maroon group (the goal frame and a box on a pitch line); no other track on the three clips changed group. Nothing was split on this synthetic clip, so the numbers above did not change.
- **Shirt colour is sampled over the whole track.** Only a track's first 12 colour samples were kept, about its first 5 seconds at 5 fps. On the World Cup clip, an 18-second track of a Qatar player began in a box shared with an Ecuador player, so all its samples came from the Ecuador player's shirt and it went into the yellow group. Samples are now spread evenly over the whole track, still at most 12.
- **Tracks that often show a third colour stay unresolved.** A track is not given a kit group when a third or more of its frames are farther than the outlier limit from both kits. On the Nafta clip this caught one track that swapped from a green player to the referee (3 of 7 frames yellow) and changed no other assignment. No change on this synthetic clip.
- **Shirt-number reader 0.2.0.** On real clips the reader 0.1.0 misread a bold, narrow 3 as 1 (its training fonts were drawn thin: strokes up to ~0.17 of the digit height, against 0.27–0.39 on real shirts), read blurred two-digit numbers merged into a blob as "8", and read a shape below a number clipped by the crop. Training glyphs are now bold and condensed, a digit's holes must fit its class (8 needs two; the blobs had 0, 1 or 4), and a candidate with a digit-sized shape clipped by the top of the crop above it is not read. On held-out rendered glyphs, accuracy stayed 0.95 for thin fonts and rose from 0.86 to 0.94 for bold ones. No change on this synthetic clip.
- **A lone "1" is never reported.** A hand check of every number read on the three demo clips after detector 0.2.0 found 1 of 8 correct (Benzema's 9). Five of the seven wrong reads were a lone 1, taken from arms, a goalpost or players seen from the front, each with 4–8 agreeing frames. The other two were a 33 read as 13, and a blurred 33 read as 8. A lone 1 is now reported as unreadable, so a goalkeeper wearing 1 is never numbered. The 13 and 8 errors remain: shirt numbers on real footage are still unreliable, and a squad list will put a wrong name on a wrongly read number. This synthetic clip has no number 1, so its results are unchanged.
- Tracks still **fragment**: 81 tracks for 60 identities. This is why the UI calls them "track segments" rather than players, and shows the most seen in one frame separately.
- The classical detector merges players who overlap, which accounts for most of the missed detections.
- **Shirt numbers flatter the reader.** The demo draws digits in an OpenCV Hershey font, the same font family the classifier is trained on, on plain shirts with no folds, blur or outlines. Real numbers vary in font, outline, sponsor placement and viewing angle, and are often turned away from the camera. Expect far lower recall on real highlights. The useful result here is that it abstained on every player too small to read and never linked two different players.
- **Shirt-number recall fell from 1.0 to 0.875** with this clip. The two missed players wear #11 in the closer shot, where the second "1" reaches the edge of the torso crop. The reader now treats a lone off-centre digit as unreadable rather than reporting "1". Abstaining here is the intended behaviour.
- **Pitch projection** is calibrated on one frame per shot and carried through the camera pan by optical flow. The generator supplies the landmarks, so this measures camera tracking plus footpoint error (box bottom centre against true foot position), not how accurately a person clicks. On real footage, expect larger errors from clicking, lens distortion, players' feet hidden by others, and camera shake.
- The wide shots here are easier than the previous clip (v1.1) for detection and tracking, because players are spread across a whole pitch and overlap less. Compare tracker versions only on the same clip, as in the row above.
- All metrics are computed by the script from saved pipeline output. None are hand-entered.

## Real footage spot check (22 Dec 2026)

**This is a hand check, not an evaluation.** One person looked at single frames and crops from three freely licensed clips (sources and licences in DATA_SOURCES.md). There is no ground truth, the sample is tiny, and the clips were used to choose the two changes below, so they cannot also measure them fairly. It is here because it is the first evidence from real footage, and because it drove Amendment 5 in the spec.

| Clip | Footage | Usable wide footage | Camera shots |
|---|---|---|---|
| 2022 World Cup, Qatar–Ecuador opening-goal penalty | Filmed from high in the stands, 22 s, steady | 22 of 22 s | 1 |
| 2013/14 Champions League, Real Madrid–Juventus | 12 fan clips joined, about 2 frames per second, mostly crowd | 64 of 210 s | 8 (4 crowd shots rejected) |
| Real Madrid "Thank you, Cristiano Ronaldo" (2:04–5:04) | Fast-cut broadcast highlights | 88 of 180 s | 61 (close-ups and title cards rejected) |

What the hand checks found (pipeline before Amendment 5):
- **Detection, World Cup clip, one frame at 14 s:** 17 detections, 16 of them real players (the goal frame was the false one); about 5 of 21 visible people missed (two bunched players, one in midfield, the goalkeeper merged into the goal, the referee). Advertising boards were also detected in other frames.
- **Kit groups, same frame:** all 13 players given a group were in the right one; 3 were left unresolved.
- **Kit groups, Champions League clip:** whole-clip grouping abstained (separation 2.30 < 2.5) because a pre-match ceremony shot of grey-bibbed staff blurred the white vs yellow split.
- **Shirt numbers:** 14 reads over two clips, judged against crops: 8 correct, 5 wrong, 1 too blurred to judge. **All 5 wrong reads had exactly 3 agreeing frames**; 1 of the 8 correct ones did.
- **Tracks are short on real footage:** median life 1.0–2.7 s, because of fast cuts and, in the fan clips, the low frame rate. Tracks never cross a cut, by design.
- **Drone footage fails:** a separate 4K top-down amateur clip produced detections on worn grass instead of the players, who were about 8×16 px. The detector is built for broadcast-style views.

After Amendment 5 (4 agreeing frames for a number; per-shot kit-grouping fallback), the same three clips re-run with identical tracks:

| | Before | After |
|---|---|---|
| Shirt numbers reported | 14 (8 correct, 5 wrong, 1 unclear) | 8 (7 correct, 0 wrong, 1 unclear) |
| Champions League kit grouping | Abstained for the whole clip | Kick-off shot resolved (19 / 24 tracks); ceremony shot `not_aligned`, staff left unresolved |
| World Cup and Ronaldo kit grouping | Resolved globally | Unchanged (global grouping still used) |

New error seen after the change: at Champions League kick-off the referee's orange kit was grouped with Juventus' yellow. Hand check of that frame: all 4 Real Madrid players boxed, and the merged box of two Juventus players, were in the right groups; one Juventus player was left unresolved.

The synthetic evaluation above is unchanged by Amendment 5.

To reproduce: since Amendment 8 the fetch script prepares three single-match clips, and cuts the Real Madrid–Juventus clip to 1:10–3:10, so its numbers differ from the table above. The Ronaldo tribute was dropped from the demo because a compilation mixes matches and kits, and replaced by a single-match clip (NK Nafta 1903 3–2 Kaposvári Rákóczi) that was not part of this spot check. Hand checks of the three demo clips with the current pipeline (detector 0.4.0, tracker 0.3.0, reader 0.2.0), against detector 0.3.0 and tracker 0.2.0:

| Clip | Track segments | Most on screen at once | Shirt numbers |
|---|---|---|---|
| World Cup 2022 (Qatar–Ecuador) | 53 (was 56) | 21 (was 19) | none |
| Real Madrid–Juventus | 124 (was 84) | 12 (was 9) | 7, 9, 23 (was 7, 9) |
| NK Nafta–Kaposvári Rákóczi | 252 (was 192) | 14 (was 12) | 18 |

More segments mean more players found and tracks split at kit changes, not more players on the pitch: the same player still starts a new segment after every cut and long occlusion. At each clip's busiest frame:
- **World Cup:** all 20 player boxes are in the right kit group (10 maroon, 10 yellow). Before shirt colours were spread over the whole track, one maroon player here was in the yellow group. One more box is empty grass, left unresolved. The goal frame is no longer boxed. Missed: an assistant referee and the goalkeeper.
- **Real Madrid–Juventus:** all 7 grouped boxes are right (one yellow box holds two players). The referee and one distant Juventus player are unresolved, and 3 of the 12 boxes are not people (two thin slivers beside players and a small empty box), left unresolved. One Real Madrid player near the far touchline is missed.
- **Nafta:** 9 of 11 grouped boxes are clearly right. One small far player is probably in the wrong group, and one box holds a green and a blue player. The referee is unresolved, and several distant players and the assistant referee are still missed.

Across the whole Nafta clip, crop montages (one crop per segment) were labelled by hand. Before the grouping changes of Amendments 9 and 10, about 15 of 146 grouped tracks were in the wrong group, almost all tracks that mixed two players: a box holding one player from each team, or a track that swapped players when they crossed. Splitting at kit changes now handles the swaps. A box that holds players from both teams still takes the group of whichever it shows most, and no colour threshold tried here fixes that without losing more correct groups (a frame-majority vote at 80% removed 10 of 19 wrong groups and 17 of 123 right ones on an earlier run). In the same kind of montage of the current run, about 10 of 175 grouped segments show a player of the other kit and about 11 show players of both teams in one box. The two counts are not directly comparable: one crop per track cannot show a swap inside a track, which is the error splitting fixes.

Shirt numbers, hand-checked against crops: reader 0.1.0 after the lone-"1" rule reported 3 numbers, 1 correct (Benzema's 9). Reader 0.2.0 with detector 0.4.0 reports 4, all correct: Ronaldo's 7, Benzema's 9 and a 23 for Real Madrid, and 18 on the Nafta clip. Four reads is far too few to call the reader reliable. The originals are still verified against Commons' checksums. The hand checks themselves are not automated.

**Re-encoding changes results.** A rebuilt Real Madrid–Juventus clip had the same 5,255 frames but pixels 2–7 levels off on average, and the detector kept 129 stable tracks instead of 170. The per-shot kit vote then flipped: only the ceremony shot and the kick-off shot resolved, they disagreed, and the clearer ceremony pair (white bibs) was used as the team kits. Amendment 6 makes this case abstain: re-analysing the same file, both shots are marked `conflicting`, every kit is `unresolved` and the limitation explains why; the shirt number (9) is unchanged. The World Cup and Ronaldo clips gave identical results after rebuilding. Small encoding differences moving a result this much is itself a finding: kit grouping on this footage is fragile.

## A larger picture for people who stand close together (24 Dec 2026)

A trial (Amendment 28) that was **not** made the default. YOLOX saw a picture 1.5 times larger (`SPORTIQ_YOLOX_SCALE=1.125` instead of 0.75) and the tracker was unchanged. It was developed on the three demo clips only, and then scored once on the held-out matches with the code frozen (`docs/evaluation_real_larger_picture.json`).

| Held-out matches | Default (0.75) | Larger picture (1.125) |
|---|---|---|
| People found, of 252 | 226 | 231 |
| Wrong boxes | 31 | 42 |
| Precision | 0.879 | 0.846 |
| Recall | 0.897 | 0.917 |
| F1 | 0.888 | 0.880 |
| Identity recall (32 people) | 0.735 (95% range 0.609 to 0.874) | 0.787 (0.677 to 0.897) |
| Times a followed person changed segment | 28 | 27 |
| Segments that held several of the followed people | 0 | 2 |

It finds a few more people and adds more wrong boxes than that. Following is better, but the ranges overlap almost completely. These matches have now been used for three tracking scores and two detection scores, so new matches are needed for a next headline number.

On the demo clips it had looked clearly better. These are hand checks and counts, not accuracy:

| Development clip | Default | Larger picture |
|---|---|---|
| World Cup: time followed, all steady segments | 266 s | 315 s |
| World Cup: yellow players followed at a time, 4 to 11 s | 1.9 | 3.5 |
| World Cup: maroon players followed at a time, 4 to 11 s | 6.7 | 6.0 |
| NK Nafta (26 s of it): time followed | 306 s | 311 s |
| Real Madrid–Juventus: time followed | 1,207 s | 1,659 s |
| Real Madrid–Juventus line-up at 112.4 s: white players in a box | 2 | 10 |
| Median detector time per picture | 0.47 s | 1.00 s |

Part of the gain on Real Madrid–Juventus is ceremony volunteers and stewards, not players. Feeding the detector the full 1920-px source at the same size gave about the same as enlarging the 1280-px frame (252 and 256 boxes on 20 frames; 234 by default). The running-speed test with the larger picture reported 8 runs. Seven could be measured again, all within 1.8 km/h (1.7 km/h by default).

**Kit groups.** The larger picture also finds more officials and staff, and the kit groups stopped resolving on two of the three clips. Both causes were gaps in the rules for crowded shots, closed in Amendment 28. With the larger picture all three clips resolve again; at the default setting they group as they did before.

## Learned detector (YOLOX-S) on the demo clips (23 Dec 2026)

YOLOX-S (Apache-2.0, OpenCV model zoo, run with `cv2.dnn`; Amendment 11) against the blob detector 0.4.0, both with tracker 0.3.0 and reader 0.2.0, on the three demo clips. This is a hand check, not a labelled evaluation.

**Choosing how to run it.** The model sees the band of the frame from just above the pitch to the bottom, resized to a fraction of the 1280-px analysis width. On 12 wide frames (5 NK Nafta, 4 World Cup, 3 Real Madrid–Juventus; measured on this laptop on battery, people on the pitch at confidence ≥ 0.35, compared with the boxes found at full scale, IoU ≥ 0.5; boxes not checked by hand except on the World Cup frame at 14.4 s):

| Setting | Boxes found | Full-scale boxes missed | Detector time per frame (median) |
|---|---|---|---|
| Scale 1.0 (1280 px wide) | 152 | — | 1,015 ms |
| **Scale 0.75 (default)** | 154 | 6 | 537 ms |
| Scale 0.625 | 139 | 24 | 423 ms |
| Scale 0.5 (the same pixel scale as the whole frame squeezed into the usual 640 × 640 input) | 109 | 53 | 302 ms |
| int8 model at scale 0.75 | 147 | 12 | 432 ms |

At scale 0.5 the four World Cup frames gave 1 to 10 boxes where scale 0.75 gave 8 to 21, so the usual 640 input is not enough for broadcast wide shots. Scale 0.75 finds nearly everything scale 1.0 finds in half the time. The int8 model is 20% faster but misses twice as many, so the float model is used. BGR and RGB input gave about the same counts; BGR is what the official YOLOX preprocessing uses. The pipeline's detection threshold (0.35) is unchanged; it has not been tuned for YOLOX.

**The overlay video costs more than the detector on short clips.** The World Cup clip (22 s) took 116 s with the broadcast-view video and 55 s without it (`enable_broadcast_render: false`), with identical track segments: the VP8 encoding of the overlay video is more than half of the run.

| Clip | Track segments | Median segment | Most on screen at once | Shirt numbers | Analysis time |
|---|---|---|---|---|---|
| World Cup 2022 (Qatar–Ecuador) | 39 (blob: 53) | 6.2 s (3.4 s) | 20 (21) | none (none) | 104 s (76 s) |
| Real Madrid–Juventus | 203 (124) | 2.8 s (1.4 s) | 30 (12) | 7 (7, 9, 23) | 528 s (387 s) |
| NK Nafta–Kaposvári Rákóczi | 305 (252) | 2.8 s (2.4 s) | 20 (14) | 33, 33, 18, 18, 8 (18) | 722 s (460 s) |

Segments last longer on every clip: YOLOX boxes are steadier from frame to frame, so the tracker loses players less often. Analysis times are wall times on this laptop, on battery; the detector alone takes about 0.5 s a frame against 0.1–0.2 s for the blob detector.

**Crop montages.** Every grouped track segment was labelled by hand from three crops (at a quarter, half and three quarters of its length, which also shows swaps), for both detectors:

| Clip | Grouped segments | Mostly the other kit, an official, or not a person | Players of both teams in one box, or a swap |
|---|---|---|---|
| NK Nafta, YOLOX | 227 | about 10 | about 20 |
| NK Nafta, blob | 175 | about 15 | about 25 |
| World Cup, YOLOX | 32 | 4 (3 segments of the referee and an assistant referee in black, in the maroon group; 1 maroon player in the yellow group) | 2 |
| World Cup, blob | 40 | 6 (3 goal frames or nets, 2 goalkeeper segments in the maroon group, 1 dark blur) | about 2 |
| Real Madrid–Juventus, YOLOX | 131 | about 66: 58 segments of pre-match ceremony volunteers in light grey jackets and about 3 of bench staff in the white group, 1 of stewards in hi-vis vests in the yellow group, about 4 yellow players in the white group | about 16 |
| Real Madrid–Juventus, blob | 63 | about 22: 9 segments of ceremony volunteers, about 6 blur streaks, referees, and players of one team in the other's group | about 13 |

- **Better:** in the kit groups, no YOLOX segment is grass, a pitch line, a goal frame or a blur streak, which were most of the blob detector's non-people. Players standing close together get one box each (the blob detector merged them), far players and goalkeepers are found (goalkeepers are left unresolved, as they should be), and there are more segments of real players in the right kit group on Real Madrid–Juventus (about 45 against about 28).
- **Worse:** YOLOX boxes every person on the grass, not only players. On Real Madrid–Juventus the pre-match ceremony (about 28 volunteers holding the centre-circle banner, the busiest frame at 38 s) and the bench end up mostly in the white kit group, because their jackets are close to Real Madrid's white; the referee and assistant referee in black join Qatar's maroon on the World Cup clip. Kit grouping looks at the shirt only, so it cannot tell them apart (Amendment 12 now sets aside the ceremony and the officials on this clip; see the next section). Boxes holding a player from each team remain the main error during play.
- **Busiest frames.** World Cup at 14.4 s: 20 boxes, all players; 19 in the right group and one maroon player in the yellow group; one yellow player, the goalkeeper and an assistant referee missed. Nafta at 3.6 s: 20 boxes, all people on the pitch, including the assistant referee and a player cut off at the frame edge; two players the blob detector boxed together are separate.
- **Shirt numbers:** 6 reads, 5 correct (33 twice and 18 twice on Nafta, Ronaldo's 7); one Nafta 12 was read as 8. Benzema's 9 and the 23 read with the blob detector were not read this time. Still far too few reads to call the reader reliable.

## Kit grouping: crowds and a third shirt colour (23 Dec 2026)

Amendment 12, with YOLOX-S, on the three demo clips (overlay video off). **This is a hand check on the clips the two rules were designed on, not an evaluation**: the numbers say what changed on these clips, not how well the rules work elsewhere.

**Designing the crowd rule.** On the earlier YOLOX runs, counting each kit group's segments in every sampled frame: during play no group ever had more than 11 people on screen (the most was 11, on the NK Nafta and World Cup clips). In the Real Madrid–Juventus ceremony shot the white group had 12 to 27 in every sampled frame (120 of 120), and in the shot of grey jackets after play it had up to 13 (33 of 67 frames over 11).

**Designing the third-colour fallback.** With the crowded shots set aside, the match shot's two kits did not pass the separation test (2.1). Split into three colour groups, the third was officials and staff: its 24 segments were the referee and assistant referees, suited bench staff and stewards, on screen 0.5 times as much as the less-seen kit. Without it the kits separate at 3.9 to 4.2. Two other ideas were measured and dropped. A colour-distance limit could not catch the World Cup referees in black: their shirts are mostly dropped as near-black pixels, so what is left is grass and skin, and one sits closer to the maroon centre than some maroon players do. The share of near-black shirt pixels did not separate them either (0.02 to 0.05 for the referees, 0.02 for an unresolved player).

**Stability.** The fallback was replayed 100 times on Real Madrid–Juventus with a random 10% or 20% of segments left out. Whenever it ran (71 and 55 times), it found yellow against white. 20 and 24 replays abstained. The rest were resolved, but 8 and 16 replays ended with a wrong pair (dark clothing against light, or grey against white). This was first put down to the whole-clip two-group test. A later re-check found the wrong pairs came from the per-shot fallback, which Amendment 13 now makes abstain (next section). The real run was not affected.

**Results** (every grouped segment labelled from three crops, as in the YOLOX table above):

| Clip | Grouped segments | Clearly wrong (other kit, official, staff) | Players of both teams in one box, or a swap | Right |
|---|---|---|---|---|
| Real Madrid–Juventus, before | 131 | about 66 (58 ceremony volunteers, about 3 bench staff, 1 steward, about 4 Juventus players in the white group) | about 16 | about 45 |
| Real Madrid–Juventus, after | 70 | 7 (4 stewards in yellow hi-vis vests in the yellow group, 3 seated bench staff in the white group) | 19 | 44 |
| NK Nafta, World Cup | unchanged | unchanged | unchanged | unchanged |

- **Real Madrid–Juventus.** Both crowded shots are set aside (71 segments: the ceremony and the grey jackets), and the 24 officials and staff segments stay unresolved. Real players in the right group stay about the same (44 against about 45), and clearly wrong segments fall from about 66 to 7. All grouped segments are in the match shot now. The stewards' yellow vests and the staff's white jackets are too close to the kits for colour to tell apart. This pass counted swaps and shared boxes a little more strictly than the earlier one, so 19 against about 16 is not a real difference.
- **NK Nafta and World Cup:** identical groups (no crowded shot, and the two kits separate without the fallback). The World Cup referee and assistant referee in black are still in the maroon group (3 segments; set aside since Amendment 22).
- **Synthetic clip:** unchanged (no shot has more than 11 of one kit on screen, and the two kits separate).
- **Later finding, tracker 0.4.0 (release check).** The World Cup clip no longer gets automatic kit groups. More people keep a steady track, so the maroon group, which also holds the two officials in black and the goalkeeper in light blue, reaches 12 to 13 on screen in 11 sampled frames, and the crowd rule sets aside the clip's only shot. This is a false alarm of the rule. Amendment 20 fixes it without changing the limit (next section).

## Kit grouping: a second look at crowded shots (23 Dec 2026)

Amendment 20, with YOLOX-S and tracker 0.4.0. **These are replays on the three demo clips the change was designed on, not an evaluation.** The held-out footage was not used.

**A wrong idea first.** The officials in black were thought to join the maroon kit because near-black shirt pixels are dropped before the colour is measured. Only about 5% of their shirt pixels are dropped, and keeping them changed no group on the World Cup clip and at most one segment on the others. That was not built.

**What works.** Splitting the World Cup clip into three colours isolates exactly the people in light blue: both goalkeeper segments and a steward. Without them the maroon group never has more than 11 on screen.

| Clip | Before | After |
|---|---|---|
| World Cup | No kit groups | 16 maroon, 13 yellow, 8 unresolved |
| NK Nafta | 92 and 82, 58 unresolved | Identical |
| Real Madrid–Juventus | 37 and 22, both crowded shots set aside | Identical |

The World Cup row is a new full run in the app; the other two are the grouping replayed on saved shirt colours. Five crops of each of the 29 grouped World Cup segments, looked at by the coding agent, show 24 on players of the right kit, 3 whose box holds players of both teams for part of the time, and 2 on officials in black, in the maroon group. Those two are not caught: the shirt colour used for grouping does not separate them (Amendment 22 measures it differently and does).

**Replays.** Each clip was grouped 301 times: once in full, then with a random 10%, 20% or 30% of segments left out. This is the final grouping pass:

| Clip | Right pair before | Right pair after | Wrong pair before and after |
|---|---|---|---|
| World Cup | 230 | 301 | 0 |
| NK Nafta | 301 | 301 | 0 |
| Real Madrid–Juventus | 296 | 298 | 0 |

The rest are abstentions. **The cost:** in 16 of the 301 Real Madrid–Juventus replays, the shot of grey jackets was at the limit without the third colour, so it was no longer set aside and 11 volunteers joined a kit group. The rule before let that shot through in 193 replays.

## Kit grouping: officials in a kit group (23 Dec 2026)

Amendment 22, with YOLOX-S and tracker 0.4.0. **These are checks on the three demo clips the change was designed on, not an evaluation.** The held-out footage was not used.

**Why the earlier finding was incomplete.** The section on crowded shots says colour does not separate the officials in black from the maroon kit. That is true of the torso median used for grouping: the officials are 19 and 23 from the middle of the kit and the farthest player 14. Measured on the 35% of the torso least like the surrounding grass, the officials are at 34 and 37 and the farthest player at 22.

**What the rule takes out**, each segment looked at in three crops by the coding agent:

| Clip | Segments in a kit group | Taken out | What they are |
|---|---|---|---|
| World Cup | 29 | 2 | The referee and an assistant referee |
| NK Nafta | 174 | 1 | Substitutes in neon bibs |
| Real Madrid–Juventus | 59 | 6 | A man in a suit, a steward, 3 boxes that hold different people over time, 1 short segment (8 pictures) of a real player |

The limit of 30 sits in a narrow gap on these clips: the farthest player left in is at 28 (NK Nafta), the nearest official at 34. In 301 replays per clip with a random 10% to 30% of segments left out, the same segments came out nearly every time; two others came out in 1 and 4 replays.

## Pitch map on real footage (23 Dec 2026)

A first check of pitch calibration on real footage: one clip (World Cup, 21.8 s, one shot, the camera pans a little), one calibration. **One clip is not an accuracy figure for other footage.**

**Method.** Five line crossings on the picture at 14 s (corner flag, three penalty area corners, halfway line at the touchline) set the map; five more (goal area corners and one penalty area corner) were held out and came out 6 cm off on average. The crossings were found by a script that fits the painted lines from rough positions read off the picture, not by clicking in the app, so this does not measure how well a person clicks. SportIQ then carried the map through the shot. Separately, the painted lines were measured again in all 109 analysed pictures without using anything from SportIQ, and every one of the 1,314 projected positions was compared with where those lines put the same picture point.

| | Difference |
|---|---|
| Median | 0.15 m |
| 95% of positions | within 0.51 m |
| Largest | 0.73 m |

**What this leaves out.** It measures the map, not the box: a box whose lower edge is 5 pixels off the feet moves a position by a further 0.25 m (near side) to 0.6 m (far side). It assumes a 105 × 68 m pitch. Players the detector misses are missing from the map.

## Running speeds on real footage (24 Dec 2026)

A first check of `metrics.runs` (method `sportiq-runs 1.0.0`; 1.1.0 measures speeds the same way and gave the same seven): the World Cup clip and calibration of the section above. SportIQ reported seven runs, from 16 to 25 km/h, all by the team that scored. Six are after the goal; the 18 km/h one starts as the penalty is taken. (This section first said all seven were after the goal, which was wrong.)

**Method.** `scripts/run_speed_test.py` measures each reported run again in the same pictures. The painted lines are found again in every picture instead of using the calibration SportIQ carried along, and the feet come from cutting the person out of the grass by colour instead of using SportIQ's box. All seven runs were also looked at picture by picture: each stays on one person.

| | Median | Largest |
|---|---|---|
| Difference on the pictures both could measure | 0.3 km/h | 0.5 km/h |
| Difference from the whole number SportIQ shows | 0.6 km/h | 1.7 km/h |

The largest is a run shown as 18 km/h and measured again at 19.7. The referee crosses in front of that player, so the second measurement has one picture fewer and is itself rough there.

**Clicking less exactly.** Moving every pitch point by a random 3 pixels (1 SD each way), 300 times, changed the speeds by 0.1 km/h at the median and 0.5 at the 95th percentile. With 6 pixels it was 0.2 and 0.7, and a third of the tries (102 of 300) were refused as too rough.

**Against a known speed.** Only the synthetic clip has one, because its players move along known paths. There 14 runs were reported, with a median error of 0.3 km/h and a largest of 1.5 (`scripts/evaluate_synthetic.py`). The players are drawn, so this checks the calculation and not how it copes with real footage.

**What this leaves out.** It is one real clip with one calibration. Both measurements use the same pictures and assume the same 105 × 68 m pitch, so this checks the method and is not a comparison with a known speed. It says nothing about runs SportIQ left out: 19 segments never ran, 9 were too short and 2 had no usable position.

## Details of runs and "at least" numbers (24 Dec 2026)

Amendment 24, on the same World Cup clip and calibration, and on the synthetic clip where every position is known.

| Number | World Cup clip | Synthetic clip (true positions known) |
|---|---|---|
| Metres in a run | 4 of 7 runs could be measured again from first to last picture: at most 0.4 m apart | 14 runs: at most 1.1 m off |
| "An opponent was within N m" | Not measured again | True at 203 of 203 positions |
| "At least N running" and "in one penalty area" | Yellow 5 and 5, red 4 in the box | 4 of 4 numbers no larger than the true one |

**What was looked at by eye.** The pictures behind the World Cup numbers: five different yellow players running at 15.0 s, at least five yellow in the box at 13.8 s and four red at 14.6 s. More were there than were counted, as intended. `scripts/run_speed_test.py` saves these pictures in `data/run_speed/`.

**Found while checking, and changed.**

- The opponent's distance was first only rounded up to the next metre. That was true for 10 of the 14 synthetic runs, and at 303 of 503 tracked positions, because a position there can be 1.6 m off. Room for that error was added from the figure already in this file (90th percentile of the pitch projection), not chosen to fit these runs. None of the 14 runs starts near enough to an opponent to test it, so it was tested at every tracked position.
- A third number, people close together, was removed. At 5.6 s it said four red players, but one of the boxes also covered a yellow one.
- People on the line of the penalty area no longer count as inside it. This lowered red's number from 5 to 4.

**What this leaves out.** One real clip, whose pictures were looked at during development and not by an independent person. Kits put in the wrong group can still make an "at least" number too large; this clip is too short to say how often. The synthetic players are drawn and have clearly different kits.

## Distance to the goal, how long a run lasted, and the end thirds (24 Dec 2026)

Amendment 25, checked in the same two places as the section above (`sportiq-runs 1.2.0`, `sportiq-moments 1.1.0`). The seven speeds did not change.

| Number | World Cup clip | Synthetic clip (true positions known) |
|---|---|---|
| Metres to the goal | 4 of 7 runs could be measured again at both ends: all 8 distances within 1 m | 14 runs: at most 1 m off |
| "Kept running for at least N s" | 41 of 41 stretches of 1.6 s were also a run in the second measurement (6 of 7 runs) | 13 of 14 no longer than the true time |
| "At least N in the third nearest one goal" | Red 8, yellow 7 | 2 of 2 numbers no larger than the true one |

**The one that was too long.** A drawn player ran at 13.5 to 14.5 km/h, right at the 14.4 km/h where a run starts. SportIQ measured 15 km/h, inside the 1.5 km/h error already listed, and so gave 2.0 s to somebody who was mostly just under the limit. No rule was changed because of it.

**What was looked at by eye.** The people counted in the third, marked on the picture: eight different red players at 14.6 s and seven different yellow players at 17.2 s, all in the right kit.

**What was tried and dropped.** How many opponents a runner got goal-side of: of three reported, two could be measured again and one was confirmed. The synthetic clip has no such case.

**What this leaves out.** The same as above: one real clip and one calibration, looked at during development.

## Insights from the runs (24 Dec 2026)

Amendments 26 and 27, `sportiq-insights 1.1.0`, on the same two clips.

| Insight | World Cup clip | Synthetic clip (true positions known) |
|---|---|---|
| Running or not, person by person | 13 people counted at 14.8 s; 10 could be measured again and all 10 agreed | 1,750 of 1,753 right when the true pace was more than 1.5 km/h from the 14.4 km/h limit |
| The same, close to the limit | Two of the ten were within 1.5 km/h of it (14.0 and 14.6) | 240 of 289 right |
| Two stayed within N m | Said 7 m; at most 4.1 m apart in the 8 of 10 pictures that could be measured again | No pair near enough to test |
| One kept running for at least N s | Said 4.6 s; all 7 of its 1.6 s stretches that could be measured again were runs too, the slowest at 18.2 km/h | No run reached the 3.2 s it needs. Of all 14 times, 13 were no longer than the truth |
| Towards the goal, ended in the box | 6 of 7 and 4 of 7, from the distances and areas checked above | Not reported: neither was most of the runs |

So "5 of 7 were running" can be one off when somebody moves at about 14 km/h. The contrast on the World Cup clip, 5 of 7 against 0 of 6, is much larger than that: the red players who could be measured again moved at 3 to 6 km/h.

**A long run is not "the longest".** On the synthetic clip the longest time SportIQ reported was 2.6 s, while two other drawn players really ran for 5.2 and 6.9 s and were followed for 2.4 and 1.6 s of it. So the text says "at least" and that others may have run for longer.

**Tried and left out: before and after a marked moment.** On the World Cup clip, before the penalty, at most 2 yellow players were followed and measured at a time, while about eight are in the picture, standing in a line close to the red ones. After it, up to 8 could be measured. A before-and-after count would compare different people.

**What this leaves out.** One real clip and one calibration, looked at during development. A person in the wrong kit would count for the wrong side.

## After a marked moment (24 Dec 2026)

Amendment 29, `sportiq-moments 1.2.0`. A marker shows the largest "at least" numbers in the 3 seconds after it, so every number it could show was checked, and not only the busiest moments.

| Number | Synthetic clip (true positions known) |
|---|---|
| At least N in one penalty area | 32 of 32 no larger than the truth |
| At least N running at once | 59 of 61 no larger than the truth |

The two that were too large are two pictures in a row, 6.2 and 6.4 s, each one person too many (4 said, 3 true). Seven people were at or above 12.9 km/h then, within 1.5 km/h of the 14.4 km/h limit or faster. So "running at once" can be one too high when people move at about that pace, as with the insights above. The six busiest moments are still all no larger than the truth.

On the World Cup clip, with the penalty marked at 11 s, the page says at least 5 yellow players in one penalty area and at least 3 running at once. In the picture at 13.8 s, seven yellow players are inside the area; the five counted are all yellow players inside it. This was looked at by eye on one clip that was used during development.

**Tried and left out: opponents a runner ran past.** On the World Cup clip 8 pairs crossed with less than 15 m between them sideways. Asking for a clear gap before and after (more than 2.3 m each) and at most 10 m sideways left one: a player running off after the penalty, 9.8 m to the side of an opponent. With the larger picture of Amendment 28 one was left too, but a different one.

## Kit grouping: per-shot pairs need most of the footage (23 Dec 2026)

Amendment 13. **These are replays on the clips the rule was designed on, not an evaluation**: they show the rule removes the wrong pairs seen there, not how well it works elsewhere.

**What was replayed.** Shirt colours were saved at every observation of every stable segment from seven analyses of the three demo clips: NK Nafta, World Cup and Real Madrid–Juventus with each detector, plus a fresh YOLOX run of Real Madrid–Juventus on the current code. The runner's own kit grouping (crowd rule, third colour and per-shot fallback included) ran on all segments, then 100 times each with a random 10%, 20% and 30% of segments left out: 301 groupings per analysis, 2,107 in all. A pair counts as right when it matches the full-clip pair, which was checked by hand on crops for every clip (yellow against white on Real Madrid–Juventus).

**Finding.** Every whole-clip two-group decision in the replays was right; this corrects the stability note in the previous section. All the wrong results came from the per-shot fallback, on Real Madrid–Juventus: 44 of 301 replays on each YOLOX run. Each time, whole-clip grouping abstained and the sideline shot was the only shot that separated on its own. With fewer of its segments it was under the 11-on-screen limit, so it stayed in. The ceremony shot had been set aside by the crowd rule (83 of the 88) or did not separate, and the long match shot did not separate on its own. Per-shot grouping then took its pair from the sideline shot alone: dark coats against white jackets, or grey against bright white.

**Designing the rule.** The share of the time on screen held by the shots that agree with the reference pair separated the two cases. With per-shot grouping forced on every analysis, the right pair came with 81% to 100% (NK Nafta 84% with one shot unresolved, Real Madrid–Juventus with the blob detector 81%, World Cup 100%). The wrong pairs held at most 35% in the replays, and 14% on the full clip. Half is a plain majority and sits between the two. One other idea was measured and dropped: checking whether each kit group splits cleanly into two again. Right shots also split strongly, because a keeper or referee inside a kit group forms a small group of its own (13.5 against a kit separation of 4.05 on one NK Nafta shot), so it could not tell right from wrong.

**Results:**

| Replays | Before | After |
|---|---|---|
| Ending with a wrong kit pair | 88 of 2,107 (44 on each YOLOX run of Real Madrid–Juventus) | 0 |
| Abstaining, YOLOX runs of Real Madrid–Juventus | 69 and 49 of 301 | 113 and 93 of 301 |
| NK Nafta, World Cup, Real Madrid–Juventus with the blob detector | 301 of 301 right, each | unchanged |

- **Full clips:** whole-clip grouping resolves on all three demo clips, so their results are unchanged, as is the synthetic clip.
- **The cost:** on Real Madrid–Juventus, 44 more replays in each run abstain instead of naming a wrong pair. Abstaining is the intended result when nothing confirms a pair.

## Kit grouping: kits picked by hand (23 Dec 2026)

Amendment 14. **Hand checks and replays on the demo clips, not an evaluation.** The way a pick is measured was chosen on these same clips.

### World Cup clip

**What was run.** The World Cup demo clip with YOLOX, where whole-clip grouping already resolves. In the kit picker, two yellow players were picked for kit A and two maroon players for kit B, all on the busiest analysed frame (14.4 s). Crops of the four picked boxes were checked by hand: the kit A pick is yellow and both kit B picks are maroon. The re-run measured all four picks and grouped from them (`method: user_kits`).

**Result.** All 39 stable segments are the same in both runs. The 30 segments that both runs grouped agree, with the labels swapped as picked: yellow is kit A with picks, kit B without. Two segments that automatic grouping put in the maroon group are `unresolved` with picks. On their crops, one is a person in black on screen for 21.8 s (an official, the case Amendment 12 says automatic grouping cannot separate) and the other is a box where a black-clad figure overlaps a yellow player. The other 7 unresolved segments are unresolved in both runs.

**Repeated after the change below.** That run measured each pick on its own frame only. With the same four picks measured over their segments, the official in black is still `unresolved`, but the overlap box (5 observations) is grouped with maroon again, as in automatic grouping. The 30 agreeing segments still agree.

### Real Madrid–Juventus: several shots, a ceremony, officials and staff

**Labels.** Before any picked-kit result was seen, every stable segment of the match shot and the line-up shot was labelled by hand from three crops: white kit, yellow kit, other (officials, bench, stewards, volunteers), or mixed (the box covers different people over time). That gives 55 player segments and 60 others; the 32 mixed ones are not scored.

**A weakness found.** Picks were replayed on saved shirt colours: random players of each kit at random frames, grouped by the runner's own code. When each pick was measured on its one clicked frame, a single bad frame (someone crossing in front, blur, a box showing shorts) could set a whole kit's colour, and few players were then grouped. Taking the median over the picked box's whole track segment fixed most of it. The table gives the share of 270 random pick sets that grouped fewer than 70% of the usual number of players. On Real Madrid–Juventus the reference is the hand labels; on the other two clips it is automatic grouping.

| Picks per kit | Real Madrid–Juventus: frame → segment | NK Nafta: frame → segment | World Cup: frame → segment |
|---|---|---|---|
| 1 | 15% → 10% | 17% → 2% | 20% → 8% |
| 2 | 12% → 1% | 6% → 0% | 7% → 1% |
| 3 | 1% → 1% | 4% → 0% | 4% → 4% |

- **One pick per kit stays risky**, so the picker now says so.
- **The cost:** a segment that swaps people partway is a worse sample than its clicked frame. With such a segment picked in both kits, 25% of sets grouped fewer than 30 of the 55 players instead of 13% (2 picks per kit), and 4% instead of 0% (3 picks). Using only the seconds around the click, or mixing the two, did not fix this and was worse on ordinary picks.
- **A pick in the wrong kit** (a white player picked as yellow): with 2 picks per kit, over half of the sets grouped fewer than 30 of the 55 players. With 3 picks, 14% did.

**In the app.** Kit A was picked as two white players (one in the match shot, one in the line-up shot) and kit B as two yellow players at two moments of the match shot. Compared with a fresh automatic run on the same code:

| | Automatic | Picked kits |
|---|---|---|
| Player segments in the right kit | 43 of 55 | 43 of 55 |
| Player segments in the wrong kit | 0 | 0 |
| Player segments unresolved | 12 | 12 |
| Other people grouped into a kit | 7 of 60 | 2 of 60 |

- The five people no longer grouped are four stewards in yellow bibs and a seated person in white. The two that remain are staff in white shirts on the bench.
- The same 12 player segments are unresolved in both runs: 9 have only 3 observations, 2 are in the line-up shot, and 1 has a box that mostly shows shorts.
- The crowd rule set aside the ceremony and line-up shots in both runs. So a player picked in the line-up shot helps set the kit colour but stays unresolved.

**What this does not show.** How picks do on a clip where automatic grouping abstains: it resolves on all three demo clips. Nor accuracy on other footage: the labels are one person's reading of small crops, on a clip the rules were designed on.

## Shot corrections (23 Dec 2026)

Amendment 15. **A before-and-after check on one clip, not an evaluation of shot typing.** On the Real Madrid–Juventus clip, the pre-match ceremony (shot 2) and the line-up with the centre-circle banner (shot 5) were left out in the shot review panel. The re-run is compared with the automatic run on the same settings.

| | Automatic | Two shots left out |
|---|---|---|
| Usable footage coverage | 54% | 34% |
| Usable wide-shot seconds | 64.4 | 40.4 |
| Track segments | 201 | 130 |
| Most on screen at once | 30 (the ceremony) | 25 (the match shot) |

- The automatic coverage was too high: 24 of its 64.4 usable seconds were the ceremony, which is 45% grass and so typed as a wide view.
- All 138 tracks of the match shot are identical in both runs, with the same kit groups. The crowd rule (Amendment 12) had already kept both shots out of the kit groups, so leaving them out changes the counts, coverage and activity map, not the kits.
- Changing a type and using a skipped shot are covered by automated tests on synthetic footage only (`tests/test_shot_corrections.py`, `tests/test_api.py`).

## Methodology

- **Split by source.** Never split random frames of one clip between tuning and test; near-duplicate frames leak.
- **Detection:** per sampled frame, Hungarian matching of predicted and ground-truth boxes at IoU ≥ 0.5, then precision, recall and F1 at a declared confidence threshold. mAP is not reported because the default detector's scores are geometric heuristics, not calibrated probabilities.
- **Tracking:** CLEAR-MOT MOTA with ID switches, and IDF1 via a global one-to-one assignment of ground-truth identities to predicted tracks. These are only computed where tracking ground truth exists (here, synthetic). Mostly-tracked is ≥ 80% of frames matched; mostly-lost is < 20%.
- **Shot boundaries:** a predicted cut counts as a true positive if it falls within ±0.5 s of an unmatched true cut.
- **Team colour:** each track's true kit is the majority label of the ground-truth boxes matched to it. Accuracy counts only tracks assigned to a group; abstentions ("unresolved") are reported separately and never counted as predictions.
- **Shirt numbers:** each stable track is matched to the ground-truth identity it overlaps in most frames. Precision counts reported numbers that equal that identity's shirt. Recall counts tracks whose identity is at least 80 px tall (digits ≥ ~10 px). Cross-shot links are correct when every track in a group matches one real shirt of one team.
- **Calibration and camera motion:** unit tests check homography reprojection, hold-out error rejection, degenerate inputs, recovery of a known pan, "lost" detection on non-pitch frames, and that frames beyond a lost step are not projected. The synthetic report matches each predicted observation to the ground-truth box with the highest IoU (≥ 0.5) and measures the distance between its projected footpoint and the true pitch position. No real-footage calibration study has been done yet.

## Next steps toward the release gate

1. Obtain licensed footage with labels (see DATA_SOURCES.md), split by match.
2. Add a SoccerNet-style loader to the evaluation script, and report detection by shot type and visibility condition.
3. Evaluate a licence-reviewed learned detector through `OnnxDetector` against the classical baseline.
4. Report HOTA with TrackEval (MIT) once tracking ground truth is available.
