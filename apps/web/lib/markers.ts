// Event markers on an analysed upload (PRODUCT_SPEC Amendment 16). Pure functions; tested in tests/markers.test.ts.
// Every marker is something the user saw and added. SportIQ detects no events. Markers belong to the uploaded
// video, not to one analysis of it, so they stay when it is analysed again. They live only in this browser.

import { EVENTS, csvCell, eventInfo, fmtClock, makeId, type EventType } from "./tags.ts";

export interface Marker {
  id: string;
  t: number; // seconds into the video
  type: EventType;
  note: string;
}

export interface MarkerSet {
  schema: "sportiq-markers/1";
  videoId: string; // SportIQ's ID of the upload
  markers: Marker[];
}

export const MAX_MARKERS = 500;
export const MAX_MARKER_NOTE = 200;
const TYPES = new Set<string>(EVENTS.map((e) => e.type));

export const markersKey = (videoId: string): string => `sportiq.markers.v1.${videoId}`;

export const newMarkerSet = (videoId: string): MarkerSet => ({ schema: "sportiq-markers/1", videoId, markers: [] });

/** A time inside the video, to a tenth of a second. */
function cleanTime(t: number, duration: number): number {
  if (!Number.isFinite(t)) return 0;
  return Math.round(Math.min(Math.max(t, 0), Math.max(duration, 0)) * 10) / 10;
}

const byTime = (a: Marker, b: Marker) => a.t - b.t || a.id.localeCompare(b.id);

export function addMarker(s: MarkerSet, type: EventType, t: number, duration: number, id: string = makeId()): MarkerSet {
  if (s.markers.length >= MAX_MARKERS) return s;
  return { ...s, markers: [...s.markers, { id, t: cleanTime(t, duration), type, note: "" }].sort(byTime) };
}

export function updateMarker(s: MarkerSet, id: string, patch: Partial<Omit<Marker, "id">>, duration: number): MarkerSet {
  const markers = s.markers.map((m) => {
    if (m.id !== id) return m;
    const next = { ...m, ...patch };
    return { ...next, t: cleanTime(next.t, duration), note: next.note.slice(0, MAX_MARKER_NOTE) };
  });
  return { ...s, markers: markers.sort(byTime) };
}

export function removeMarker(s: MarkerSet, id: string): MarkerSet {
  return { ...s, markers: s.markers.filter((m) => m.id !== id) };
}

interface ShotSpan {
  shot_id: string;
  start_seconds: number;
  end_seconds: number;
  quality: string;
}

interface TrackLike {
  stable: boolean;
  observations: { timestamp_seconds: number }[];
}

/** What the analysis has at a moment: the shot it falls in and how many track segments are on screen then. */
export function momentContext(shots: ShotSpan[], tracks: TrackLike[], t: number, sampleFps: number): { shot: number; used: boolean; segments: number } | null {
  let i = shots.findIndex((s) => t >= s.start_seconds && t < s.end_seconds);
  // The very end of the video belongs to its last shot.
  if (i < 0 && shots.length > 0 && t >= shots[shots.length - 1].end_seconds) i = shots.length - 1;
  if (i < 0) return null;
  const frame = Math.round(t * sampleFps);
  const segments = tracks.filter((tr) => tr.stable && tr.observations.some((o) => Math.round(o.timestamp_seconds * sampleFps) === frame)).length;
  return { shot: i + 1, used: shots[i].quality !== "unusable", segments };
}

export function markersToCSV(s: MarkerSet): string {
  const rows = s.markers.map((m) => [m.t, fmtClock(m.t), eventInfo(m.type).label, m.note, "user"].map(csvCell).join(","));
  return ["time_seconds,clock,event,note,added_by", ...rows].join("\r\n") + "\r\n";
}

export type MarkerParse = { ok: true; set: MarkerSet; otherVideo: boolean } | { ok: false; error: string };

/**
 * Validate a stored or imported marker file for this video. Markers made on another upload are accepted, because
 * uploading the same clip again gives it a new ID, but the caller is told so it can ask.
 */
export function parseMarkers(raw: string, videoId: string, duration: number): MarkerParse {
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return { ok: false, error: "That file is not valid JSON." };
  }
  const d = (data && typeof data === "object" ? data : {}) as Record<string, unknown>;
  if (d.schema !== "sportiq-markers/1") return { ok: false, error: "That file is not a SportIQ marker export." };
  if (!Array.isArray(d.markers) || d.markers.length > MAX_MARKERS) return { ok: false, error: `The file must contain a list of at most ${MAX_MARKERS} markers.` };
  const markers: Marker[] = [];
  const ids = new Set<string>();
  for (const [i, x] of (d.markers as unknown[]).entries()) {
    const m = (x && typeof x === "object" ? x : {}) as Record<string, unknown>;
    if (typeof m.type !== "string" || !TYPES.has(m.type)) return { ok: false, error: `Marker ${i + 1} has an unknown event type.` };
    if (typeof m.t !== "number" || !Number.isFinite(m.t) || m.t < 0) return { ok: false, error: `Marker ${i + 1} has an invalid time.` };
    if (m.t > duration + 0.1) return { ok: false, error: `Marker ${i + 1} is after the end of this video.` };
    const id = typeof m.id === "string" && m.id && m.id.length <= 64 && !ids.has(m.id) ? m.id : makeId();
    ids.add(id);
    markers.push({ id, t: cleanTime(m.t, duration), type: m.type as EventType, note: typeof m.note === "string" ? m.note.slice(0, MAX_MARKER_NOTE) : "" });
  }
  return { ok: true, otherVideo: d.videoId !== videoId, set: { ...newMarkerSet(videoId), markers: markers.sort(byTime) } };
}

/** The markers this browser holds for a video; empty when there are none or storage is unavailable. */
export function loadMarkers(videoId: string, duration: number): MarkerSet {
  try {
    const raw = localStorage.getItem(markersKey(videoId));
    const r = raw ? parseMarkers(raw, videoId, duration) : null;
    if (r?.ok) return r.set;
  } catch {}
  return newMarkerSet(videoId);
}
