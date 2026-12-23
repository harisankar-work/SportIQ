import assert from "node:assert/strict";
import test from "node:test";
import { errorText, fmtSeconds } from "../lib/api.ts";

test("times round to whole seconds without ever showing :60", () => {
  assert.equal(fmtSeconds(119.7), "2:00");
  assert.equal(fmtSeconds(59.97), "1:00");
  assert.equal(fmtSeconds(6), "6.0s");
  assert.equal(fmtSeconds(75.2), "1:15");
  assert.equal(fmtSeconds(null), "—");
});

test("a service that is down gets a message a user can act on", () => {
  assert.match(errorText(new TypeError("Failed to fetch"), "x"), /Check that it is running/);
  assert.equal(errorText(new Error("Analysis not found."), "x"), "Analysis not found.");
  assert.equal(errorText("odd", "Could not start."), "Could not start.");
});
