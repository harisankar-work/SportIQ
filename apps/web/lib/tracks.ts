// Helpers for track segments (shot-local tracks). Pure functions; tested in tests/tracks.test.ts.

export interface PeakVisible {
  value: number;
  atSeconds: number;
  shotId: string;
  byShot: Record<string, number>;
}

interface TrackLike {
  shot_id: string;
  stable: boolean;
  observations: { timestamp_seconds: number }[];
}

/**
 * Most stable track segments seen in one analysed frame (players, referees and any false detections the
 * camera showed at once). Used for analyses made before the API reported `peak_visible_tracks`.
 */
export function peakVisible(tracks: TrackLike[]): PeakVisible | null {
  const perFrame = new Map<string, { n: number; t: number; shot: string }>();
  for (const tr of tracks) {
    if (!tr.stable) continue;
    for (const o of tr.observations) {
      const key = `${tr.shot_id}@${o.timestamp_seconds}`;
      const cur = perFrame.get(key);
      if (cur) cur.n += 1;
      else perFrame.set(key, { n: 1, t: o.timestamp_seconds, shot: tr.shot_id });
    }
  }
  let best: { n: number; t: number; shot: string } | null = null;
  const byShot: Record<string, number> = {};
  for (const f of perFrame.values()) {
    byShot[f.shot] = Math.max(byShot[f.shot] ?? 0, f.n);
    if (!best || f.n > best.n || (f.n === best.n && f.t < best.t)) best = f;
  }
  return best ? { value: best.n, atSeconds: best.t, shotId: best.shot, byShot } : null;
}

/** The API's peak metric when present, else computed from the tracks. */
export function peakFromResults(
  metric: { value: unknown; at_seconds?: unknown; shot_id?: unknown } | undefined,
  tracks: TrackLike[],
): PeakVisible | null {
  const computed = peakVisible(tracks);
  if (metric && typeof metric.value === "number" && typeof metric.at_seconds === "number" && typeof metric.shot_id === "string") {
    return { value: metric.value, atSeconds: metric.at_seconds, shotId: metric.shot_id, byShot: computed?.byShot ?? {} };
  }
  return computed;
}
