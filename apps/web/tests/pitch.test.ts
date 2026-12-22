import { test } from "node:test";
import assert from "node:assert/strict";
import { clientToSource, toCalibration, validatePoints, withCalibration, type MarkedPoint } from "../lib/pitch.ts";

test("clicks map to source pixels through letterboxing", () => {
  // 1280x720 video shown in a 640x480 box: 640x360 picture with 60px bars top and bottom
  const rect = { left: 100, top: 50, width: 640, height: 480 };
  assert.deepEqual(clientToSource(100 + 320, 50 + 60 + 180, rect, 1280, 720), [640, 360]);
  assert.deepEqual(clientToSource(100, 50 + 60, rect, 1280, 720), [0, 0]);
  assert.equal(clientToSource(100 + 320, 50 + 20, rect, 1280, 720), null); // on the bar
  assert.equal(clientToSource(1, 1, rect, 0, 0), null);
});

const good: MarkedPoint[] = [
  { landmark: "centre_spot", image: [640, 380] },
  { landmark: "halfway_far", image: [640, 130] },
  { landmark: "right_box_far_corner", image: [1180, 200] },
  { landmark: "right_box_near_corner", image: [1240, 560] },
];

test("validation needs four distinct, non-collinear landmarks", () => {
  assert.equal(validatePoints(good.slice(0, 3), 1280, 720).ok, false);
  assert.equal(validatePoints(good, 1280, 720).ok, true);
  const dup = [...good.slice(0, 3), { landmark: "centre_spot", image: [10, 10] as [number, number] }];
  assert.equal(validatePoints(dup, 1280, 720).ok, false);
  const line: MarkedPoint[] = [
    { landmark: "halfway_far", image: [600, 100] },
    { landmark: "centre_circle_far", image: [610, 250] },
    { landmark: "centre_spot", image: [620, 380] },
    { landmark: "halfway_near", image: [640, 700] },
  ];
  const v = validatePoints(line, 1280, 720);
  assert.equal(v.ok, false);
  assert.match((v as { reason: string }).reason, /one line on the pitch/);
  const bunched = good.map((p, i) => ({ ...p, image: [500 + i, 500 + (i % 2)] as [number, number] }));
  assert.equal(validatePoints(bunched, 1280, 720).ok, false);
});

test("calibration payload and config merge", () => {
  const c = toCalibration(14.23456, good);
  assert.equal(c.t, 14.235);
  assert.deepEqual(c.pitch_points[0], [52.5, 34]);
  assert.deepEqual(c.image_points[2], [1180, 200]);

  const prev = { sample_fps: 5, calibration_source: "user", pitch_calibrations: { shot_001: {} },
    pitch_calibrations_by_time: [{ t: 2, image_points: [], pitch_points: [] }, { t: 13, image_points: [], pitch_points: [] }] };
  const next = withCalibration(prev, c, { start: 12, end: 24 });
  assert.equal(next.enable_pitch_calibration, true);
  assert.equal(next.calibration_source, "user");
  assert.equal("pitch_calibrations" in next, false);
  assert.deepEqual((next.pitch_calibrations_by_time as { t: number }[]).map((x) => x.t), [2, 14.235]);
  assert.equal(next.sample_fps, 5);

  // demo-generator geometry is dropped once a person calibrates
  const demo = withCalibration({ calibration_source: "demo_generator", pitch_calibrations_by_time: [{ t: 0 }] }, c, { start: 12, end: 24 });
  assert.deepEqual((demo.pitch_calibrations_by_time as { t: number }[]).map((x) => x.t), [14.235]);
});
