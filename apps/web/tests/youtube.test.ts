// Run with: npm test  (Node's built-in test runner with native TypeScript type stripping)
import { test } from "node:test";
import assert from "node:assert/strict";
import { parseYouTubeUrl } from "../lib/youtube.ts";

const VID = "dQw4w9WgXcQ";

test("accepts supported YouTube URL forms", () => {
  for (const [url, start] of [
    [`https://www.youtube.com/watch?v=${VID}`, null],
    [`https://youtu.be/${VID}?t=1m30s`, 90],
    [`https://www.youtube.com/shorts/${VID}`, null],
    [`https://www.youtube.com/embed/${VID}?start=12`, 12],
    [`youtube.com/watch?v=${VID}&t=45`, 45],
  ] as const) {
    const r = parseYouTubeUrl(url);
    assert.ok(r.ok, url);
    if (r.ok) {
      assert.equal(r.videoId, VID);
      assert.equal(r.startSeconds, start);
    }
  }
});

test("rejects lookalike, malicious and unsupported URLs", () => {
  for (const url of [
    `https://youtube.com.evil.example/watch?v=${VID}`,
    `https://youtube.com@evil.example/watch?v=${VID}`,
    `javascript:alert(1)//youtube.com/watch?v=${VID}`,
    "https://www.youtube.com/playlist?list=PL1",
    `https://www.youtube.com/live/${VID}`,
    "https://www.youtube.com/watch?v=bad",
    "",
  ]) {
    assert.equal(parseYouTubeUrl(url).ok, false, url);
  }
});
