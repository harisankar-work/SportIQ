// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { MAX_KIT_PICKS, analysedFrames, busiestFrame, canSubmit, pickAdvice, pickCounts, togglePick, withKitPicks, type KitPick } from "../lib/kits.ts";

const box = (x: number): [number, number, number, number] => [x, 100, x + 30, 190];
const tr = (id: string, shot: string, times: number[], kit: string | null = "team_a", stable = true) => ({
  track_id: id, shot_id: shot, stable, team_cluster: kit,
  observations: times.map((t, i) => ({ timestamp_seconds: t, bbox_xyxy: box(10 * i) })),
});

test("analysed frames list the stable segments of one shot, in time order", () => {
  const tracks = [
    tr("s1_a", "shot_001", [0.4, 0.2]),
    tr("s1_b", "shot_001", [0.4], "team_b"),
    tr("s1_c", "shot_001", [0.4], null, false), // short segments are not pickable
    tr("s2_a", "shot_002", [1.0]),
  ];
  const frames = analysedFrames(tracks, "shot_001");
  assert.deepEqual(frames.map((f) => f.t), [0.2, 0.4]);
  assert.deepEqual(frames[1].boxes.map((b) => [b.trackId, b.kit]), [["s1_a", "team_a"], ["s1_b", "team_b"]]);
  assert.equal(busiestFrame(frames), 1);
  assert.equal(busiestFrame([]), -1);
});

test("clicking a box picks it, moves it to the other kit, or unpicks it", () => {
  const b = { trackId: "s1_a", bbox: box(0), kit: "team_a" };
  let picks = togglePick([], 0.4, b, "team_a");
  assert.deepEqual(picks, [{ t: 0.4, bbox_xyxy: box(0), kit: "team_a", trackId: "s1_a" }]);
  picks = togglePick(picks, 0.4, b, "team_b");
  assert.deepEqual(pickCounts(picks), { team_a: 0, team_b: 1 });
  assert.deepEqual(togglePick(picks, 0.4, b, "team_b"), []);
  // The same segment on another frame is a separate pick.
  assert.equal(togglePick(picks, 0.6, b, "team_b").length, 2);
});

test("picks stop at the API's limit", () => {
  let picks: KitPick[] = [];
  for (let i = 0; i < MAX_KIT_PICKS + 3; i++) picks = togglePick(picks, i, { trackId: `t${i}`, bbox: box(0), kit: null }, "team_a");
  assert.equal(picks.length, MAX_KIT_PICKS);
});

test("both kits need a pick before re-analysing", () => {
  const a: KitPick = { t: 0.4, bbox_xyxy: box(0), kit: "team_a", trackId: "x" };
  const b: KitPick = { ...a, kit: "team_b", trackId: "y" };
  assert.equal(canSubmit([]).ok, false);
  assert.deepEqual(canSubmit([a]), { ok: false, reason: "Pick at least one player for kit B." });
  assert.deepEqual(canSubmit([a, b]), { ok: true });
});

test("a kit with a single pick gets advice, not a block", () => {
  const a: KitPick = { t: 0.4, bbox_xyxy: box(0), kit: "team_a", trackId: "x" };
  const b: KitPick = { ...a, kit: "team_b", trackId: "y" };
  assert.equal(pickAdvice([a]), null); // the missing kit is said first
  assert.match(pickAdvice([a, b]) ?? "", /kit A and kit B/);
  assert.match(pickAdvice([a, { ...a, t: 0.6 }, b]) ?? "", /^Only one player for kit B\./);
  assert.equal(pickAdvice([a, { ...a, t: 0.6 }, b, { ...b, t: 0.6 }]), null);
});

test("the new analysis keeps the previous config and sends only what the API needs", () => {
  const previous = { sample_fps: 5, pitch_calibrations_by_time: [{ t: 1 }], enable_team_clustering: false };
  const picks: KitPick[] = [{ t: 0.4, bbox_xyxy: box(0), kit: "team_a", trackId: "x" }];
  const next = withKitPicks(previous, picks);
  assert.deepEqual(next.kit_picks, [{ t: 0.4, bbox_xyxy: box(0), kit: "team_a" }]);
  assert.equal(next.sample_fps, 5);
  assert.deepEqual(next.pitch_calibrations_by_time, [{ t: 1 }]);
  assert.equal(next.enable_team_clustering, true);
  assert.equal("kit_picks" in withKitPicks(next, []), false); // back to automatic kit grouping
  assert.equal(previous.enable_team_clustering, false); // not modified
});
