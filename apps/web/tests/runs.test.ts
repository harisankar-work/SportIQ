// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { noRunsText, runLabel, runsFrom, type Run } from "../lib/runs.ts";

const run = (over: Partial<Run> = {}): Run => ({
  track_id: "shot_001_track_07", shot_id: "shot_001", team_cluster: "team_b", start_seconds: 1, end_seconds: 2.6, speed_kmh: 21, scatter_m: 0.1, ...over,
});

test("runs come from the metric, and older results have none", () => {
  assert.deepEqual(runsFrom({ value: [run()] }), [run()]);
  assert.deepEqual(runsFrom({ value: null, status: "no_clear_run" }), []);
  assert.deepEqual(runsFrom(undefined), []);
});

test("a missing speed says why and never shows a zero", () => {
  assert.match(noRunsText("requires_pitch_calibration"), /Mark the pitch/);
  assert.match(noRunsText("requires_checked_calibration"), /five or more/);
  assert.match(noRunsText(undefined), /not available/);
  for (const s of ["requires_pitch_calibration", "requires_checked_calibration", "requires_closer_calibration", "requires_5_pictures_a_second", "no_clear_run", "x"]) assert.doesNotMatch(noRunsText(s), /\b0\b/);
});

test("runs are named by kit and segment, not as players", () => {
  assert.equal(runLabel(run()), "Kit B, segment 7");
  assert.equal(runLabel(run({ track_id: "shot_001_track_14b", team_cluster: "unresolved" })), "Kit not known, segment 14b");
  assert.doesNotMatch(runLabel(run()), /player/i);
});
