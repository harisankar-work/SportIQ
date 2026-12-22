// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { peakFromResults, peakVisible } from "../lib/tracks.ts";

const tr = (shot: string, times: number[], stable = true) => ({ shot_id: shot, stable, observations: times.map((t) => ({ timestamp_seconds: t })) });

test("peak counts stable segments seen in the same frame", () => {
  const tracks = [
    tr("shot_001", [0, 0.2, 0.4]),
    tr("shot_001", [0.2, 0.4]),
    tr("shot_001", [0.4, 0.6]),
    tr("shot_001", [0.4], false), // short tracks are not counted
    tr("shot_002", [1.0, 1.2]),
    tr("shot_002", [1.0]),
  ];
  assert.deepEqual(peakVisible(tracks), { value: 3, atSeconds: 0.4, shotId: "shot_001", byShot: { shot_001: 3, shot_002: 2 } });
});

test("a player followed in many shots still counts once per frame", () => {
  // 10 segments of the same person across 10 shots never add up: at most 1 at a time.
  const tracks = Array.from({ length: 10 }, (_, i) => tr(`shot_${i}`, [i, i + 0.2, i + 0.4]));
  assert.equal(peakVisible(tracks)?.value, 1);
});

test("no stable tracks gives no peak", () => {
  assert.equal(peakVisible([tr("shot_001", [0], false)]), null);
  assert.equal(peakVisible([]), null);
});

test("the API metric wins when present; older analyses fall back to computing it", () => {
  const tracks = [tr("shot_001", [0, 0.2]), tr("shot_001", [0.2])];
  assert.deepEqual(peakFromResults({ value: 24, at_seconds: 42, shot_id: "shot_013" }, tracks), { value: 24, atSeconds: 42, shotId: "shot_013", byShot: { shot_001: 2 } });
  assert.equal(peakFromResults(undefined, tracks)?.value, 2);
  assert.equal(peakFromResults({ value: null }, tracks)?.value, 2);
});
