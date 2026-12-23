import assert from "node:assert/strict";
import { test } from "node:test";
import {
  MAX_MARKERS, addMarker, markersKey, markersToCSV, momentContext, newMarkerSet, parseMarkers, removeMarker, updateMarker,
} from "../lib/markers.ts";
import { eventForKey } from "../lib/tags.ts";

const VID = "vid_abc";
const DURATION = 120;

function sample() {
  let s = newMarkerSet(VID);
  s = addMarker(s, "goal", 80.27, DURATION, "a");
  s = addMarker(s, "free_kick", 12, DURATION, "b");
  return updateMarker(s, "a", { note: "=1+1, header" }, DURATION);
}

test("markers stay in time order and inside the video", () => {
  let s = sample();
  assert.deepEqual(s.markers.map((m) => [m.id, m.t]), [["b", 12], ["a", 80.3]]);
  s = addMarker(s, "shot", 500, DURATION, "c");
  s = addMarker(s, "shot", -3, DURATION, "d");
  assert.deepEqual(s.markers.map((m) => [m.id, m.t]), [["d", 0], ["b", 12], ["a", 80.3], ["c", 120]]);
  s = updateMarker(s, "a", { t: 5 }, DURATION);
  assert.deepEqual(s.markers.map((m) => m.id), ["d", "a", "b", "c"]);
  assert.deepEqual(removeMarker(s, "a").markers.map((m) => m.id), ["d", "b", "c"]);
});

test("there is a limit on markers and note length", () => {
  let s = newMarkerSet(VID);
  for (let i = 0; i < MAX_MARKERS + 5; i++) s = addMarker(s, "moment", 1, DURATION, `m${i}`);
  assert.equal(s.markers.length, MAX_MARKERS);
  assert.equal(updateMarker(s, "m0", { note: "x".repeat(300) }, DURATION).markers.find((m) => m.id === "m0")?.note.length, 200);
});

test("a moment is placed in its shot with the segments on screen then", () => {
  const shots = [
    { shot_id: "shot_001", start_seconds: 0, end_seconds: 10, quality: "unusable" },
    { shot_id: "shot_002", start_seconds: 10, end_seconds: 20, quality: "good" },
  ];
  const at = (...ts: number[]) => ts.map((timestamp_seconds) => ({ timestamp_seconds }));
  const tracks = [
    { stable: true, observations: at(12, 12.2) },
    { stable: true, observations: at(12.2, 12.4) },
    { stable: false, observations: at(12.2) },
  ];
  assert.deepEqual(momentContext(shots, tracks, 12.25, 5), { shot: 2, used: true, segments: 2 });
  assert.deepEqual(momentContext(shots, tracks, 3, 5), { shot: 1, used: false, segments: 0 });
  assert.equal(momentContext(shots, tracks, 10, 5)?.shot, 2); // a cut belongs to the shot it opens
  assert.equal(momentContext(shots, tracks, 20, 5)?.shot, 2);
  assert.equal(momentContext([], tracks, 1, 5), null);
});

test("CSV says who added each marker and defuses formulas", () => {
  assert.equal(markersToCSV(sample()), [
    "time_seconds,clock,event,note,added_by", "12,0:12,Free kick,,user", "80.3,1:20,Goal,\"'=1+1, header\",user", "",
  ].join("\r\n"));
});

test("an export can be read back, on the same clip uploaded again too", () => {
  const raw = JSON.stringify(sample());
  const same = parseMarkers(raw, VID, DURATION);
  assert.ok(same.ok && !same.otherVideo);
  assert.deepEqual(same.ok && same.set, sample());
  const other = parseMarkers(raw, "vid_other", DURATION);
  assert.ok(other.ok && other.otherVideo && other.set.videoId === "vid_other");
  assert.notEqual(markersKey(VID), markersKey("vid_other"));
});

test("bad files are refused with a reason", () => {
  const file = (markers: unknown) => JSON.stringify({ schema: "sportiq-markers/1", videoId: VID, markers });
  const error = (raw: string) => {
    const r = parseMarkers(raw, VID, DURATION);
    return r.ok ? null : r.error;
  };
  assert.match(error("{") ?? "", /valid JSON/);
  assert.match(error("null") ?? "", /not a SportIQ marker export/);
  assert.match(error(JSON.stringify({ schema: "sportiq-tags/1", tags: [] })) ?? "", /not a SportIQ marker export/);
  assert.match(error(file("x")) ?? "", /list/);
  assert.match(error(file([null])) ?? "", /Marker 1 has an unknown event type/);
  assert.match(error(file([{ type: "goal", t: -1 }])) ?? "", /invalid time/);
  assert.match(error(file([{ type: "goal", t: 121 }])) ?? "", /after the end/);
  // Repeated or missing IDs are replaced, so editing one marker never changes another.
  const r = parseMarkers(file([{ id: "x", type: "goal", t: 1 }, { id: "x", type: "shot", t: 2 }, { type: "shot", t: 3 }]), VID, DURATION);
  assert.equal(r.ok && new Set(r.set.markers.map((m) => m.id)).size, 3);
});

test("free kicks have their own key in the YouTube tagger", () => {
  assert.equal(eventForKey("K")?.type, "free_kick");
});
