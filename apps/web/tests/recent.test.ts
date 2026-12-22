// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { formatAgo, formatDuration, isActive, statusInfo } from "../lib/recent.ts";

test("durations format as clock times and unknown stays unknown", () => {
  assert.equal(formatDuration(21.84), "0:22");
  assert.equal(formatDuration(210.2), "3:30");
  assert.equal(formatDuration(3725), "1:02:05");
  assert.equal(formatDuration(null), null);
  assert.equal(formatDuration(undefined), null);
  assert.equal(formatDuration(Number.NaN), null);
});

test("relative times", () => {
  const now = new Date("2026-12-22T12:00:00+00:00");
  assert.equal(formatAgo("2026-12-22T11:59:30+00:00", now), "just now");
  assert.equal(formatAgo("2026-12-22T11:55:00+00:00", now), "5 min ago");
  assert.equal(formatAgo("2026-12-22T09:00:00+00:00", now), "3 h ago");
  assert.equal(formatAgo("2026-12-21T12:00:00+00:00", now), "1 day ago");
  assert.equal(formatAgo("2026-12-01T12:00:00+00:00", now), "2026-12-01");
  assert.equal(formatAgo("not a date", now), "");
});

test("status labels carry text, not just colour", () => {
  assert.deepEqual(statusInfo("completed_with_limitations"), { label: "Complete, with limitations", tone: "warn" });
  assert.equal(statusInfo("failed").tone, "bad");
  assert.deepEqual(statusInfo("something_new"), { label: "something_new", tone: "muted" });
  assert.ok(isActive("queued") && isActive("processing") && !isActive("completed"));
});
