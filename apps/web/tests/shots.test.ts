import assert from "node:assert/strict";
import { test } from "node:test";
import {
  automaticChoice, automaticReason, canRerun, changedShots, correctionText, currentChoice, toCorrections, withShotCorrections, withType, type ShotLike,
} from "../lib/shots.ts";

const wide: ShotLike = { shot_id: "shot_001", start_seconds: 0, end_seconds: 10, shot_type: "wide", quality: "good", flags: [], mean_pitch_green_ratio: 0.62 };
const close: ShotLike = { shot_id: "shot_002", start_seconds: 10, end_seconds: 14, shot_type: "close_up_or_non_pitch", quality: "unusable", flags: [] };
const leftOut: ShotLike = {
  shot_id: "shot_003", start_seconds: 14, end_seconds: 20, shot_type: "wide", quality: "unusable", flags: [],
  automatic: { shot_type: "wide", quality: "good" }, user_correction: { shot_type: null, use: false },
};
const retyped: ShotLike = {
  shot_id: "shot_004", start_seconds: 20, end_seconds: 30, shot_type: "wide", quality: "good", flags: [],
  automatic: { shot_type: "close_up_or_non_pitch", quality: "unusable" }, user_correction: { shot_type: "wide", use: null },
};
const shots = [wide, close, leftOut, retyped];

test("the automatic decision is kept apart from the user's", () => {
  assert.deepEqual(automaticChoice(leftOut), { type: "wide", use: true });
  assert.deepEqual(currentChoice(leftOut), { type: "wide", use: false });
  assert.deepEqual(automaticChoice(retyped), { type: "close_up_or_non_pitch", use: false });
  assert.equal(correctionText(wide), null);
  assert.equal(correctionText(leftOut), "Changed by you: left out");
  assert.equal(correctionText(retyped), "Changed by you: type was “Close-up or non-pitch”");
});

test("only differences from SportIQ's decision are sent, earlier corrections included", () => {
  assert.deepEqual(toCorrections([wide, close], {}), []);
  assert.deepEqual(toCorrections(shots, {}), [
    { start_seconds: 14, end_seconds: 20, use: false },
    { start_seconds: 20, end_seconds: 30, shot_type: "wide" },
  ]);
  assert.deepEqual(toCorrections([close], { shot_002: { type: "close_up_or_non_pitch", use: true } }), [{ start_seconds: 10, end_seconds: 14, use: true }]);
  assert.deepEqual(toCorrections([wide], { shot_001: { type: "medium_or_unknown", use: false } }), [
    { start_seconds: 0, end_seconds: 10, shot_type: "medium_or_unknown", use: false },
  ]);
  // Going back to SportIQ's decision removes the correction.
  assert.deepEqual(toCorrections([leftOut], { shot_003: automaticChoice(leftOut) }), []);
});

test("choosing a type uses the shot as that type normally is", () => {
  assert.deepEqual(withType("wide"), { type: "wide", use: true });
  assert.deepEqual(withType("close_up_or_non_pitch"), { type: "close_up_or_non_pitch", use: false });
});

test("a re-run needs a change and a shot to analyse", () => {
  assert.equal(canRerun(shots, {}).ok, false);
  assert.equal(canRerun(shots, { shot_001: currentChoice(wide) }).ok, false);
  assert.deepEqual(canRerun(shots, { shot_001: { type: "wide", use: false } }), { ok: true });
  assert.deepEqual(changedShots(shots, { shot_001: { type: "wide", use: false }, shot_002: currentChoice(close) }).map((s) => s.shot_id), ["shot_001"]);
  assert.deepEqual(canRerun([wide, close], { shot_001: { type: "wide", use: false } }), { ok: false, reason: "Keep at least one shot in the analysis." });
});

test("the reason gives the measured grass share only when there is one", () => {
  assert.match(automaticReason(wide), /^About 62% of the picture is grass-coloured\. At 40% or more/);
  assert.match(automaticReason(close), /^Under 15%/);
});

test("the new analysis keeps the rest of the config", () => {
  const previous = { sample_fps: 5, kit_picks: [{ t: 1 }], shot_corrections: [{ start_seconds: 0, end_seconds: 1, use: false }] };
  const next = withShotCorrections(previous, [{ start_seconds: 0, end_seconds: 10, use: false }]);
  assert.deepEqual(next, { sample_fps: 5, kit_picks: [{ t: 1 }], shot_corrections: [{ start_seconds: 0, end_seconds: 10, use: false }] });
  assert.equal("shot_corrections" in withShotCorrections(previous, []), false);
  assert.equal(previous.shot_corrections.length, 1); // not modified
});
