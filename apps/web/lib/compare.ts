// Side-by-side comparison of two finished analyses (PRODUCT_SPEC Amendment 17). Pure functions; tested in
// tests/compare.test.ts. A change is worked out only between two runs of the same video. Two different clips
// have different cameras and lengths, so their numbers are listed next to each other and nothing more.

import type { Results, Shot } from "./api.ts";
import { formatDuration } from "./recent.ts";
import { peakFromResults } from "./tracks.ts";

export type Comparable = Pick<Results, "analysis_id" | "video_id" | "source" | "analysis" | "coverage" | "shots" | "tracks" | "metrics">;

export interface CompareRow {
  label: string;
  a: string | null; // null: not available
  b: string | null;
  change: string | null; // run 2 minus run 1; null for different clips or when either side is missing
}

export interface SetupRow {
  label: string;
  a: string;
  b: string;
  differs: boolean;
}

export interface ShotChange {
  shot: number;
  start: number;
  end: number;
  from: string;
  to: string;
}

export interface Comparison {
  sameVideo: boolean;
  rows: CompareRow[];
  setup: SetupRow[];
  shotChanges: ShotChange[] | null; // null: different clips, or runs that cut the video into different shots
  notes: string[];
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const signed = (n: number, unit = "") => (n === 0 ? "No change" : `${n > 0 ? "+" : "−"}${Math.abs(n)}${unit}`);
const used = (s: Shot) => s.quality !== "unusable";

const TYPE: Record<Shot["shot_type"], string> = { wide: "wide view", medium_or_unknown: "medium view", close_up_or_non_pitch: "close-up or non-pitch" };

function shotText(s: Shot): string {
  const what = used(s) ? `used, ${TYPE[s.shot_type]}` : s.user_correction?.use === false ? "left out" : `not used, ${TYPE[s.shot_type]}`;
  return s.user_correction ? `${what} (your correction)` : what;
}

/** Shots whose use or type differs, when both runs cut the video at the same places. */
export function shotChanges(a: Shot[], b: Shot[]): ShotChange[] | null {
  const near = (x: number, y: number) => Math.abs(x - y) < 0.05;
  if (a.length !== b.length || a.some((s, i) => !near(s.start_seconds, b[i].start_seconds) || !near(s.end_seconds, b[i].end_seconds))) return null;
  return a.flatMap((s, i) =>
    used(s) === used(b[i]) && s.shot_type === b[i].shot_type
      ? []
      : [{ shot: i + 1, start: s.start_seconds, end: s.end_seconds, from: shotText(s), to: shotText(b[i]) }],
  );
}

function kitSetup(r: Comparable): string {
  const t = r.metrics.team_activity;
  if (!t || t.status === "disabled") return "Off";
  return `${t.method === "user_kits" ? "Picked by you" : "Automatic"}${t.status === "resolved" ? "" : ", unresolved"}`;
}

function setupRows(a: Comparable, b: Comparable): SetupRow[] {
  const corrected = (r: Comparable) => {
    const n = r.shots.filter((s) => s.user_correction).length;
    return n ? `${n} by you` : "None";
  };
  const fields: [string, (r: Comparable) => string][] = [
    ["Shot corrections", corrected],
    ["Kit groups", kitSetup],
    ["Frames analysed per second", (r) => String(r.analysis.sample_fps)],
    ["Detector", (r) => `${r.analysis.model_name} ${r.analysis.model_version}`],
    ["Detector confidence", (r) => String(r.analysis.detector_confidence)],
    ["Tracker", (r) => r.analysis.tracker.split(" (")[0]],
    ["Shirt numbers", (r) => (!r.metrics.jersey_numbers || r.metrics.jersey_numbers.status === "disabled" ? "Off" : "On")],
  ];
  return fields.map(([label, f]) => ({ label, a: f(a), b: f(b), differs: f(a) !== f(b) }));
}

export function compareAnalyses(a: Comparable, b: Comparable): Comparison {
  const sameVideo = a.video_id === b.video_id;
  // Changes use the rounded figures on screen, so the table always adds up.
  const row = (label: string, get: (r: Comparable) => number | null, show: (n: number) => string, unit = ""): CompareRow => {
    const [x, y] = [a, b].map((r) => {
      const v = get(r);
      return v == null ? null : Math.round(v);
    });
    return { label, a: x == null ? null : show(x), b: y == null ? null : show(y), change: sameVideo && x != null && y != null ? signed(y - x, unit) : null };
  };
  const clock = (n: number) => formatDuration(n) ?? "";
  const metric = (key: string) => (r: Comparable) => num(r.metrics[key]?.value);
  const share = metric("usable_footage_coverage");
  const numbers = (r: Comparable) => num((r.metrics.jersey_numbers?.value as { tracks_with_number?: unknown } | null | undefined)?.tracks_with_number);

  const rows: CompareRow[] = [
    row("Clip length", (r) => num(r.source.duration_seconds), clock, " s"),
    row("Usable footage", (r) => { const v = share(r); return v == null ? null : v * 100; }, (n) => `${n}%`, " points"),
    row("Usable time", (r) => num(r.coverage.usable_shot_seconds), clock, " s"),
    row("Shots found", (r) => r.shots.length, String),
    row("Shots used", (r) => r.shots.filter(used).length, String),
    row("Most on screen at once", (r) => peakFromResults(r.metrics.peak_visible_tracks, r.tracks)?.value ?? null, String),
    row("Track segments", metric("tracked_appearances"), String),
    row("Segments with a shirt number read", numbers, String),
  ];

  const setup = setupRows(a, b);
  const differs = (label: string) => setup.some((s) => s.label === label && s.differs);
  const notes: string[] = [];
  if (sameVideo) {
    notes.push(
      setup.some((s) => s.differs)
        ? "Both runs are of the same video, so the differences come from how it was analysed, not from the football."
        : "Both runs are of the same video with the same setup listed here. Any difference comes from something this page doesn't list, such as which kits or shots you picked.",
    );
  } else {
    notes.push("These are different clips. Length, camera angle and cuts all change these numbers, so they describe the footage, not which team or clip was better.");
    notes.push("Track segments are not players. A longer clip, or one with more cuts, has more of them.");
  }
  if (differs("Frames analysed per second")) notes.push("The two were analysed at different frame rates, which changes how many track segments are found.");
  if (differs("Detector") || differs("Detector confidence") || differs("Tracker")) notes.push("The two used different detection or tracking versions, so part of any difference comes from the software.");
  if (kitSetup(a) !== "Off" && kitSetup(b) !== "Off") notes.push("Kit A and kit B are named separately in each analysis, so kit A here may be kit B there. Go by the colours.");

  return { sameVideo, rows, setup, shotChanges: sameVideo ? shotChanges(a.shots, b.shots) : null, notes };
}
