// Picking the two kits by hand (PRODUCT_SPEC Amendment 14). Pure functions; tested in tests/kits.test.ts.
// The user clicks players on analysed frames; a new analysis measures their shirt colour from the video
// and puts each track segment in the picked kit it is clearly closest to.

export type PickedKit = "team_a" | "team_b";

/** Most picks one analysis accepts (the API's limit). */
export const MAX_KIT_PICKS = 20;

export interface FrameBox {
  trackId: string;
  bbox: [number, number, number, number]; // source pixels
  kit: string | null; // the segment's kit group in this analysis
}

export interface AnalysedFrame {
  t: number; // timestamp of an analysed frame, seconds
  boxes: FrameBox[];
}

export interface KitPick {
  t: number;
  bbox_xyxy: [number, number, number, number];
  kit: PickedKit;
  trackId: string; // for the picker only; the API does not need it
}

interface TrackLike {
  track_id: string;
  shot_id: string;
  stable: boolean;
  team_cluster: string | null;
  observations: { timestamp_seconds: number; bbox_xyxy: [number, number, number, number] }[];
}

/** Analysed frames of one shot, in time order, with the boxes of the stable segments seen on each. */
export function analysedFrames(tracks: TrackLike[], shotId: string): AnalysedFrame[] {
  const byTime = new Map<number, FrameBox[]>();
  for (const tr of tracks) {
    if (!tr.stable || tr.shot_id !== shotId) continue;
    for (const o of tr.observations) {
      const list = byTime.get(o.timestamp_seconds) ?? [];
      list.push({ trackId: tr.track_id, bbox: o.bbox_xyxy, kit: tr.team_cluster });
      byTime.set(o.timestamp_seconds, list);
    }
  }
  return [...byTime.entries()].sort((a, b) => a[0] - b[0]).map(([t, boxes]) => ({ t, boxes }));
}

/** Index of the frame showing the most segments (the earliest on a tie), or -1 when there are none. */
export function busiestFrame(frames: AnalysedFrame[]): number {
  let best = -1;
  frames.forEach((f, i) => {
    if (best < 0 || f.boxes.length > frames[best].boxes.length) best = i;
  });
  return best;
}

/** Click on a box: picks it for `kit`, moves it to `kit` if it was picked for the other kit, or unpicks it. */
export function togglePick(picks: KitPick[], t: number, box: FrameBox, kit: PickedKit): KitPick[] {
  const same = (p: KitPick) => p.t === t && p.trackId === box.trackId;
  const existing = picks.find(same);
  const rest = picks.filter((p) => !same(p));
  if (existing && existing.kit === kit) return rest;
  if (!existing && picks.length >= MAX_KIT_PICKS) return picks;
  return [...rest, { t, bbox_xyxy: box.bbox, kit, trackId: box.trackId }];
}

export function pickCounts(picks: KitPick[]): Record<PickedKit, number> {
  return {
    team_a: picks.filter((p) => p.kit === "team_a").length,
    team_b: picks.filter((p) => p.kit === "team_b").length,
  };
}

export function canSubmit(picks: KitPick[]): { ok: true } | { ok: false; reason: string } {
  const n = pickCounts(picks);
  if (n.team_a === 0 && n.team_b === 0) return { ok: false, reason: "Click a player wearing each team's kit." };
  if (n.team_a === 0) return { ok: false, reason: "Pick at least one player for kit A." };
  if (n.team_b === 0) return { ok: false, reason: "Pick at least one player for kit B." };
  return { ok: true };
}

/** A kit set by a single pick depends on that one box; say so without blocking the re-run. */
export function pickAdvice(picks: KitPick[]): string | null {
  const n = pickCounts(picks);
  const single = (["team_a", "team_b"] as PickedKit[]).filter((k) => n[k] === 1).map((k) => (k === "team_a" ? "A" : "B"));
  if (single.length === 0 || !canSubmit(picks).ok) return null;
  return `Only one player for kit ${single.join(" and kit ")}. If that box shows little of the shirt, the whole kit colour can be off: add another to be safer.`;
}

/**
 * Config for the new analysis: the previous one with these picks (or none, to go back to automatic kit
 * grouping). Everything else, such as pitch calibrations, is kept.
 */
export function withKitPicks(previous: Record<string, unknown>, picks: KitPick[]): Record<string, unknown> {
  const next: Record<string, unknown> = { ...previous };
  if (picks.length === 0) delete next.kit_picks;
  else next.kit_picks = picks.map((p) => ({ t: p.t, bbox_xyxy: p.bbox_xyxy, kit: p.kit }));
  next.enable_team_clustering = true;
  return next;
}
