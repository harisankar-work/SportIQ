// Running speeds (PRODUCT_SPEC Amendment 23). Pure functions; tested in tests/runs.test.ts.

export interface Run {
  track_id: string;
  shot_id: string;
  team_cluster: string | null;
  start_seconds: number;
  end_seconds: number;
  speed_kmh: number;
  scatter_m: number;
}

interface RunsMetric {
  value: unknown;
  status?: string;
  [k: string]: unknown;
}

/** The runs in a result, fastest first; none for results made before Amendment 23. */
export function runsFrom(metric: RunsMetric | undefined): Run[] {
  const v = metric?.value;
  return Array.isArray(v) ? (v as Run[]).filter((r) => Number.isFinite(r.speed_kmh)) : [];
}

/** Why there are no speeds, in words for the user. */
export function noRunsText(status: string | undefined): string {
  switch (status) {
    case "requires_pitch_calibration":
      return "Mark the pitch on a wide shot to see the runs and their speeds.";
    case "requires_checked_calibration":
      return "Speeds need a pitch calibration that can be checked. Mark five or more pitch points instead of four.";
    case "requires_closer_calibration":
      return "The marked pitch points don't fit closely enough for speeds. Mark them again, as exactly as you can.";
    case "requires_5_pictures_a_second":
      return "Speeds need at least 5 analysed frames a second.";
    case "no_clear_run":
      return "Nobody was tracked running steadily enough for a speed.";
    default:
      return "Speeds are not available for this analysis.";
  }
}

/** "Kit B, segment 21": a track segment, never a player. */
export function runLabel(run: Run): string {
  const kit = run.team_cluster === "team_a" ? "Kit A" : run.team_cluster === "team_b" ? "Kit B" : "Kit not known";
  return `${kit}, segment ${run.track_id.split("_").pop()?.replace(/^0+(?=\d)/, "") ?? run.track_id}`;
}
