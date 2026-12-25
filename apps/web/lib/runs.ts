// Running speeds (PRODUCT_SPEC Amendments 23 to 29). Pure functions; tested in tests/runs.test.ts.

export interface Run {
  track_id: string;
  shot_id: string;
  team_cluster: string | null;
  start_seconds: number;
  end_seconds: number;
  speed_kmh: number;
  scatter_m: number;
  // From Amendment 24; older results don't have them.
  moved_m?: number;
  start_area?: string;
  end_area?: string;
  opponent_within_m?: number | null;
  // From Amendment 25.
  goal_from_m?: number | null;
  goal_to_m?: number | null;
  kept_up_seconds?: number;
}

/** What to call each kit. The user's team names from this browser (`kitNames` in squad.ts), or "Kit A" and "Kit B". */
export type KitNames = Record<"team_a" | "team_b", string>;
const KIT_LETTERS: KitNames = { team_a: "Kit A", team_b: "Kit B" };
const nameOf = (team: unknown, names: KitNames) => (team === "team_a" || team === "team_b" ? names[team] : "Kit not known");

export interface TeamMoment {
  kit: string;
  text: string;
  timestamp_seconds: number;
}

interface Metric {
  value: unknown;
  status?: string;
  [k: string]: unknown;
}

/** The runs in a result, fastest first; none for results made before Amendment 23. */
export function runsFrom(metric: Metric | undefined): Run[] {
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
export function runLabel(run: Run, names: KitNames = KIT_LETTERS): string {
  return `${nameOf(run.team_cluster, names)}, segment ${run.track_id.split("_").pop()?.replace(/^0+(?=\d)/, "") ?? run.track_id}`;
}

const AREAS: Record<string, string> = { penalty_area: "the penalty area", middle: "the middle", wing: "the wing", off_the_pitch: "off the pitch" };

/** "11 m, from the middle to the wing. An opponent was within 6 m at the start." Empty for results without the details. */
export function runDetails(run: Run): string {
  if (!run.moved_m) return "";
  const from = AREAS[run.start_area ?? ""];
  const to = AREAS[run.end_area ?? ""];
  const inside = (area: string) => (area === "off the pitch" ? area : area === "the wing" ? "on the wing" : `in ${area}`);
  const where = !from || !to ? "" : from === to ? `, ${inside(from)}` : from === "off the pitch" ? `, from ${from} to ${to}` : to === "off the pitch" ? `, from ${from} ${to}` : `, from ${from} to ${to}`;
  const near = run.opponent_within_m ? ` An opponent was within ${run.opponent_within_m} m at the start.` : "";
  return `${run.moved_m} m${where}.${near}`;
}

/** "Kept running for at least 3.8 s. From 43 m to 33 m from the goal." Empty for results without these numbers. */
export function runMore(run: Run): string {
  const parts: string[] = [];
  // Every run lasts the 1.6 s it is measured over, so only a longer one says something new.
  if (run.kept_up_seconds && run.kept_up_seconds >= 2) parts.push(`Kept running for at least ${run.kept_up_seconds.toFixed(1)} s.`);
  const { goal_from_m: from, goal_to_m: to } = run;
  if (typeof from === "number" && typeof to === "number") parts.push(from === to ? `${to} m from the goal.` : `From ${from} m to ${to} m from the goal.`);
  return parts.join(" ");
}

const KINDS: [string, (n: number) => string][] = [
  ["running_together", (n) => `At least ${n} running at once`],
  ["in_penalty_area", (n) => `At least ${n} in one penalty area`],
  ["in_end_third", (n) => `At least ${n} in the third nearest one goal`],
];

/** The busiest moments of each kit, in the order they are listed on the page. Missing numbers are left out, not shown as 0. */
export function teamMoments(metric: Metric | undefined, names: KitNames = KIT_LETTERS): TeamMoment[] {
  const value = metric?.value as Record<string, Record<string, { at_least: number; timestamp_seconds: number } | null> | undefined> | null | undefined;
  if (!value || typeof value !== "object") return [];
  return (["team_a", "team_b"] as const).flatMap((team) =>
    KINDS.flatMap(([kind, words]) => {
      const m = value[team]?.[kind];
      return m ? [{ kit: names[team], text: words(m.at_least), timestamp_seconds: m.timestamp_seconds }] : [];
    }),
  );
}

export const AFTER_SECONDS = 3;
const MIN_AFTER_SECONDS = 1;

interface OverTime {
  shot_id: string;
  team_cluster: string;
  timestamps: number[];
  running_together: number[];
  in_penalty_area: number[];
}

/**
 * What was seen in the seconds after a moment the user marked (Amendment 29): "Kit B: at least 5 in one penalty area".
 * Only within the marker's own shot. Never compared with the seconds before it: people who stand close together,
 * as before a penalty or a corner, are often missed. Null when there is nothing to say; a missing number is not a 0.
 */
export function afterMarker(
  metric: Metric | undefined,
  shots: { shot_id: string; start_seconds: number; end_seconds: number }[],
  t: number,
  names: KitNames = KIT_LETTERS,
): { seconds: number; kits: { kit: string; text: string }[] } | null {
  const rows = (metric as { over_time?: OverTime[] } | undefined)?.over_time;
  const shot = shots.find((s) => t >= s.start_seconds && t < s.end_seconds);
  if (!Array.isArray(rows) || !shot) return null;
  const end = Math.min(t + AFTER_SECONDS, shot.end_seconds);
  if (end - t < MIN_AFTER_SECONDS) return null;
  const kits = (["team_b", "team_a"] as const).flatMap((team) => {
    const row = rows.find((r) => r.shot_id === shot.shot_id && r.team_cluster === team);
    if (!row) return [];
    const most = (n: number[]) => Math.max(0, ...n.filter((_, i) => row.timestamps[i] >= t - 1e-3 && row.timestamps[i] <= end + 1e-3));
    const [inside, running] = [most(row.in_penalty_area), most(row.running_together)];
    const parts = [inside >= 2 ? `at least ${inside} in one penalty area` : "", running >= 2 ? `at least ${running} running at once` : ""].filter(Boolean);
    return parts.length ? [{ kit: names[team], text: parts.join(", ") }] : [];
  });
  return kits.length ? { seconds: Math.floor((end - t) * 10 + 1e-6) / 10, kits: kits.reverse() } : null;
}

export interface Insight {
  text: string;
  detail: string;
  timestamp_seconds: number;
}

/** The insights as sentences, in the order the analysis gives them. Kinds this version doesn't know are left out. */
export function insightsFrom(metric: Metric | undefined, names: KitNames = KIT_LETTERS): Insight[] {
  if (!Array.isArray(metric?.value)) return [];
  return (metric.value as Record<string, unknown>[]).flatMap((v): Insight[] => {
    const at = { timestamp_seconds: Number(v.timestamp_seconds) };
    switch (v.kind) {
      case "more_running": {
        const other = names[v.team_cluster === "team_a" ? "team_b" : "team_a"];
        const rest = v.other_running === 0 ? `None of the ${v.other_measured} from ${other} were` : `${v.other_running} of ${v.other_measured} from ${other} were`;
        return [{ ...at, text: `${v.running} of ${v.measured} from ${nameOf(v.team_cluster, names)} were running. ${rest}.`, detail: "Of the people whose pace could be measured at that moment." }];
      }
      case "ran_together":
        return [{ ...at, text: `Two from ${nameOf(v.team_cluster, names)} ran together for at least ${Number(v.seconds).toFixed(1)} s.`, detail: `Never more than ${v.within_m} m apart.` }];
      case "long_run":
        return [{ ...at, text: `One from ${nameOf(v.team_cluster, names)} kept running for at least ${Number(v.seconds).toFixed(1)} s.`, detail: "The longest run SportIQ could follow. Others may have run for longer." }];
      case "towards_goal":
        return [{ ...at, text: `${v.runs} of ${v.of} measured runs went towards the goal.`, detail: "They ended at least 2 m nearer to it." }];
      case "ended_in_box":
        return [{ ...at, text: `${v.runs} of ${v.of} measured runs ended in the penalty area.`, detail: "Of the runs listed above." }];
      default:
        return [];
    }
  });
}
