import { test } from "node:test";
import assert from "node:assert/strict";
import {
  addTag, eventForKey, fmtClock, newSession, parseSession, pushDigit, removeTag, summarise, toCSV, updateTag,
} from "../lib/tags.ts";

const VID = "md9r57AJI7g";
const NOW = new Date("2026-12-22T12:00:00Z");

function sample() {
  let s = newSession(VID, NOW);
  s = addTag(s, { t: 125.37, type: "goal", side: "home", number: 10 }, "a", NOW);
  s = addTag(s, { t: 30, type: "shot", side: "away", number: null }, "b", NOW);
  s = addTag(s, { t: 60, type: "shot", side: "home", number: 7 }, "c", NOW);
  s = addTag(s, { t: 61, type: "moment", side: null, number: null, note: "=HYPERLINK(\"x\")" }, "d", NOW);
  return s;
}

test("tags stay sorted by time and values are cleaned", () => {
  const s = sample();
  assert.deepEqual(s.tags.map((t) => t.id), ["b", "c", "d", "a"]);
  assert.equal(s.tags[3].t, 125.4);
  const bad = addTag(s, { t: -5, type: "foul", side: "home", number: 150 }, "e", NOW);
  const e = bad.tags.find((t) => t.id === "e")!;
  assert.equal(e.t, 0);
  assert.equal(e.number, null);
});

test("update and remove", () => {
  let s = sample();
  s = updateTag(s, "a", { t: 10, number: 9, side: "away" }, NOW);
  assert.equal(s.tags[0].id, "a");
  assert.equal(s.tags[0].number, 9);
  assert.equal(s.tags[0].side, "away");
  s = removeTag(s, "b", NOW);
  assert.equal(s.tags.some((t) => t.id === "b"), false);
});

test("summary counts per side, only for used events", () => {
  const rows = summarise(sample());
  const shot = rows.find((r) => r.type === "shot")!;
  assert.deepEqual([shot.home, shot.away, shot.none, shot.total], [1, 1, 0, 2]);
  assert.equal(rows.find((r) => r.type === "moment")!.none, 1);
  assert.equal(rows.some((r) => r.type === "red"), false);
});

test("shortcut keys and shirt-number buffer", () => {
  assert.equal(eventForKey("G")?.type, "goal");
  assert.equal(eventForKey("a"), null); // a/b choose sides
  assert.equal(pushDigit("", "0"), "");
  assert.equal(pushDigit("", "1"), "1");
  assert.equal(pushDigit("1", "0"), "10");
  assert.equal(pushDigit("10", "7"), "7"); // a third digit starts a new number
  assert.equal(pushDigit("1", "x"), "1");
});

test("clock formatting", () => {
  assert.equal(fmtClock(5), "0:05");
  assert.equal(fmtClock(125.9), "2:05");
  assert.equal(fmtClock(3725), "1:02:05");
});

test("CSV escapes quotes and neutralises formulas", () => {
  const csv = toCSV(sample());
  const lines = csv.trim().split("\r\n");
  assert.equal(lines[0], "time_seconds,clock,event,side,side_name,shirt_number,note");
  assert.equal(lines[1], "30,0:30,Shot,away,Away,,");
  assert.ok(lines[3].endsWith(`"'=HYPERLINK(""x"")"`));
});

test("export round-trips and imports are validated", () => {
  const s = sample();
  const back = parseSession(JSON.stringify(s), VID);
  assert.equal(back.ok, true);
  if (back.ok) assert.deepEqual(back.session.tags, s.tags);
  assert.equal(parseSession("{nope", VID).ok, false);
  assert.equal(parseSession(JSON.stringify({ ...s, schema: "other" })).ok, false);
  assert.equal(parseSession(JSON.stringify(s), "dQw4w9WgXcQ").ok, false); // wrong video
  assert.equal(parseSession(JSON.stringify({ ...s, tags: [{ t: 1, type: "dance" }] })).ok, false);
  assert.equal(parseSession(JSON.stringify({ ...s, tags: [{ t: -1, type: "goal" }] })).ok, false);
  const odd = parseSession(JSON.stringify({ ...s, sides: { home: "  ", away: "x".repeat(99) }, tags: [{ t: 3, type: "goal", side: "left", number: 0 }] }));
  assert.equal(odd.ok, true);
  if (odd.ok) {
    assert.equal(odd.session.sides.home, "Home");
    assert.equal(odd.session.sides.away.length, 40);
    assert.equal(odd.session.tags[0].side, null);
    assert.equal(odd.session.tags[0].number, null);
  }
});
