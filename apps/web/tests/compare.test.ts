import assert from "node:assert/strict";
import { test } from "node:test";
import { compareAnalyses, shotChanges, type Comparable } from "../lib/compare.ts";

type Shots = Comparable["shots"];

function shots(...qualities: string[]): Shots {
  return qualities.map((quality, i) => ({
    shot_id: `shot_00${i + 1}`, start_seconds: i * 10, end_seconds: (i + 1) * 10, duration_seconds: 10, shot_type: "wide", quality, user_correction: null,
  })) as unknown as Shots;
}

function analysis(over: { id?: string; video?: string; fps?: number; coverage?: number | null; segments?: number; shots?: Shots; kits?: object; numbers?: object } = {}): Comparable {
  return {
    analysis_id: over.id ?? "an_1",
    video_id: over.video ?? "vid_1",
    source: { filename: "clip.webm", duration_seconds: 120, width: 1280, height: 720, fps: 25, video_codec: null },
    analysis: { sample_fps: over.fps ?? 5, detector_confidence: 0.35, model_name: "yolox", model_version: "0.1.0", tracker: "sportiq 0.3.0 (shot-local)" },
    coverage: { usable_shot_seconds: 64.4 },
    shots: over.shots ?? shots("good", "good", "unusable"),
    tracks: [],
    metrics: {
      usable_footage_coverage: { value: over.coverage === undefined ? 0.5367 : over.coverage },
      peak_visible_tracks: { value: 30, at_seconds: 5, shot_id: "shot_001" },
      tracked_appearances: { value: over.segments ?? 202 },
      team_activity: over.kits ?? { value: {}, status: "resolved", method: "auto" },
      jersey_numbers: over.numbers ?? { value: { tracks_with_number: 1 }, status: "read" },
    },
  } as unknown as Comparable;
}

const row = (c: ReturnType<typeof compareAnalyses>, label: string) => c.rows.find((r) => r.label === label)!;

test("two runs of one video get a change, worked out from the figures shown", () => {
  const c = compareAnalyses(analysis(), analysis({ id: "an_2", coverage: 0.3367, segments: 130 }));
  assert.equal(c.sameVideo, true);
  assert.deepEqual(row(c, "Usable footage"), { label: "Usable footage", a: "54%", b: "34%", change: "−20 points" });
  assert.equal(row(c, "Track segments").change, "−72");
  assert.equal(row(c, "Most on screen at once").change, "No change");
  assert.match(c.notes[0], /same video/);
});

test("different clips are listed without a change or a verdict", () => {
  const c = compareAnalyses(analysis(), analysis({ video: "vid_2", segments: 38 }));
  assert.equal(c.sameVideo, false);
  assert.ok(c.rows.every((r) => r.change === null));
  assert.equal(c.shotChanges, null);
  assert.match(c.notes[0], /not which team or clip was better/);
});

test("a missing number stays missing, never 0", () => {
  const c = compareAnalyses(analysis(), analysis({ coverage: null, numbers: { value: null, status: "disabled" } }));
  assert.deepEqual(row(c, "Usable footage"), { label: "Usable footage", a: "54%", b: null, change: null });
  assert.equal(row(c, "Segments with a shirt number read").b, null);
});

test("the peak is worked out from the tracks for analyses made before it was stored", () => {
  const old = analysis({ id: "an_2" });
  delete old.metrics.peak_visible_tracks;
  assert.equal(row(compareAnalyses(analysis(), old), "Most on screen at once").b, null);
  const track = { shot_id: "shot_001", stable: true, observations: [{ timestamp_seconds: 1 }] };
  old.tracks = [track, track] as unknown as Comparable["tracks"];
  assert.equal(row(compareAnalyses(analysis(), old), "Most on screen at once").b, "2");
});

test("setup differences are found and explained", () => {
  const corrected = shots("good", "unusable", "unusable");
  corrected[1].user_correction = { shot_type: null, use: false };
  const c = compareAnalyses(analysis(), analysis({ fps: 10, shots: corrected, kits: { value: {}, status: "resolved", method: "user_kits" } }));
  assert.deepEqual(c.setup.filter((s) => s.differs).map((s) => [s.label, s.a, s.b]), [
    ["Shot corrections", "None", "1 by you"], ["Kit groups", "Automatic", "Picked by you"], ["Frames analysed per second", "5", "10"],
  ]);
  assert.ok(c.notes.some((n) => /different frame rates/.test(n)));
  assert.ok(c.notes.some((n) => /Go by the colours/.test(n)));
  assert.deepEqual(c.shotChanges, [{ shot: 2, start: 10, end: 20, from: "used, wide view", to: "left out (your correction)" }]);
});

test("shots are only matched when both runs cut at the same places", () => {
  assert.deepEqual(shotChanges(shots("good"), shots("good")), []);
  assert.equal(shotChanges(shots("good"), shots("good", "good")), null);
  const moved = shots("good", "good");
  moved[0].end_seconds = 9;
  assert.equal(shotChanges(shots("good", "good"), moved), null);
});
