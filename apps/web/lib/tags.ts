// Manual match tagging: pure logic, no React and no network.
// Tags are the user's own observations made while watching a video in the
// official YouTube player. Nothing here touches YouTube media.

export const EVENTS = [
  { type: "goal", key: "g", label: "Goal", color: "#c7f464" },
  { type: "shot", key: "s", label: "Shot", color: "#7dd3fc" },
  { type: "save", key: "v", label: "Save", color: "#a5b4fc" },
  { type: "chance", key: "h", label: "Big chance", color: "#5eead4" },
  { type: "corner", key: "c", label: "Corner", color: "#fcd34d" },
  { type: "free_kick", key: "k", label: "Free kick", color: "#fda4af" },
  { type: "foul", key: "f", label: "Foul", color: "#fdba74" },
  { type: "offside", key: "o", label: "Offside", color: "#d8b4fe" },
  { type: "yellow", key: "y", label: "Yellow card", color: "#facc15" },
  { type: "red", key: "r", label: "Red card", color: "#f87171" },
  { type: "sub", key: "u", label: "Substitution", color: "#94a3b8" },
  { type: "moment", key: "m", label: "Key moment", color: "#f0abfc" },
] as const;

export type EventType = (typeof EVENTS)[number]["type"];
export type Side = "home" | "away" | null;

export interface Tag {
  id: string;
  t: number; // seconds into the video
  type: EventType;
  side: Side;
  number: number | null; // shirt number typed by the user, 1-99
  note: string;
}

export interface TagSession {
  schema: "sportiq-tags/1";
  videoId: string;
  sides: { home: string; away: string };
  tags: Tag[];
  updatedAt: string;
}

export const MAX_TAGS = 5000;
export const MAX_NOTE = 200;
const VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;
const TYPES = new Set<string>(EVENTS.map((e) => e.type));

export function isVideoId(v: unknown): v is string {
  return typeof v === "string" && VIDEO_ID.test(v);
}

export function storageKey(videoId: string): string {
  return `sportiq.tags.v1.${videoId}`;
}

export function eventForKey(key: string) {
  const k = key.toLowerCase();
  return EVENTS.find((e) => e.key === k) ?? null;
}

export function eventInfo(type: EventType) {
  return EVENTS.find((e) => e.type === type)!;
}

export function newSession(videoId: string, now = new Date()): TagSession {
  return { schema: "sportiq-tags/1", videoId, sides: { home: "Home", away: "Away" }, tags: [], updatedAt: now.toISOString() };
}

let counter = 0;
export function makeId(): string {
  counter = (counter + 1) % 1e6;
  return `tag_${Date.now().toString(36)}_${counter.toString(36)}`;
}

function cleanNumber(n: unknown): number | null {
  return typeof n === "number" && Number.isInteger(n) && n >= 1 && n <= 99 ? n : null;
}

function cleanTime(t: unknown): number {
  return typeof t === "number" && Number.isFinite(t) && t > 0 ? Math.round(t * 10) / 10 : 0;
}

function byTime(a: Tag, b: Tag) {
  return a.t - b.t || a.id.localeCompare(b.id);
}

export function addTag(
  s: TagSession,
  input: { t: number; type: EventType; side: Side; number: number | null; note?: string },
  id: string = makeId(),
  now = new Date(),
): TagSession {
  if (s.tags.length >= MAX_TAGS) return s;
  const tag: Tag = { id, t: cleanTime(input.t), type: input.type, side: input.side, number: cleanNumber(input.number), note: (input.note ?? "").slice(0, MAX_NOTE) };
  return { ...s, tags: [...s.tags, tag].sort(byTime), updatedAt: now.toISOString() };
}

export function updateTag(s: TagSession, id: string, patch: Partial<Omit<Tag, "id">>, now = new Date()): TagSession {
  const tags = s.tags.map((tag) => {
    if (tag.id !== id) return tag;
    const next = { ...tag, ...patch };
    return {
      ...next,
      t: cleanTime(next.t),
      number: cleanNumber(next.number),
      note: String(next.note ?? "").slice(0, MAX_NOTE),
      type: TYPES.has(next.type) ? next.type : tag.type,
      side: next.side === "home" || next.side === "away" ? next.side : null,
    };
  });
  return { ...s, tags: tags.sort(byTime), updatedAt: now.toISOString() };
}

export function removeTag(s: TagSession, id: string, now = new Date()): TagSession {
  return { ...s, tags: s.tags.filter((t) => t.id !== id), updatedAt: now.toISOString() };
}

/** Typed shirt number: up to two digits, no leading zero. */
export function pushDigit(buffer: string, digit: string): string {
  if (!/^\d$/.test(digit)) return buffer;
  if (buffer === "" && digit === "0") return buffer;
  return buffer.length >= 2 ? digit === "0" ? buffer : digit : buffer + digit;
}

export interface SummaryRow {
  type: EventType;
  label: string;
  home: number;
  away: number;
  none: number;
  total: number;
}

export function summarise(s: TagSession): SummaryRow[] {
  return EVENTS.map((e) => {
    const rows = s.tags.filter((t) => t.type === e.type);
    const home = rows.filter((t) => t.side === "home").length;
    const away = rows.filter((t) => t.side === "away").length;
    return { type: e.type, label: e.label, home, away, none: rows.length - home - away, total: rows.length };
  }).filter((r) => r.total > 0);
}

export function fmtClock(t: number): string {
  const s = Math.max(0, Math.floor(t));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

export function csvCell(v: string | number | null): string {
  let s = v == null ? "" : String(v);
  if (/^[=+\-@\t\r]/.test(s)) s = "'" + s; // stop spreadsheets treating notes as formulas
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function toCSV(s: TagSession): string {
  const lines = [["time_seconds", "clock", "event", "side", "side_name", "shirt_number", "note"].join(",")];
  for (const t of s.tags) {
    const sideName = t.side ? s.sides[t.side] : "";
    lines.push([t.t, fmtClock(t.t), eventInfo(t.type).label, t.side ?? "", sideName, t.number, t.note].map(csvCell).join(","));
  }
  return lines.join("\r\n") + "\r\n";
}

export type ParseOutcome = { ok: true; session: TagSession } | { ok: false; error: string };

/** Validate an imported or stored session. Unknown fields are dropped, bad tags rejected. */
export function parseSession(raw: string | unknown, expectedVideoId?: string): ParseOutcome {
  let data: unknown = raw;
  if (typeof raw === "string") {
    try {
      data = JSON.parse(raw);
    } catch {
      return { ok: false, error: "That file is not valid JSON." };
    }
  }
  if (!data || typeof data !== "object") return { ok: false, error: "That file is not a SportIQ tag export." };
  const d = data as Record<string, unknown>;
  if (d.schema !== "sportiq-tags/1") return { ok: false, error: "That file is not a SportIQ tag export (schema sportiq-tags/1)." };
  if (!isVideoId(d.videoId)) return { ok: false, error: "The export has no valid YouTube video ID." };
  if (expectedVideoId && d.videoId !== expectedVideoId) return { ok: false, error: `These tags belong to a different video (${d.videoId}).` };
  if (!Array.isArray(d.tags) || d.tags.length > MAX_TAGS) return { ok: false, error: `The export must contain a list of at most ${MAX_TAGS} tags.` };
  const sides = (d.sides ?? {}) as Record<string, unknown>;
  const name = (v: unknown, fallback: string) => (typeof v === "string" && v.trim() ? v.trim().slice(0, 40) : fallback);
  const tags: Tag[] = [];
  for (const [i, x] of (d.tags as unknown[]).entries()) {
    const t = (x ?? {}) as Record<string, unknown>;
    if (typeof t.type !== "string" || !TYPES.has(t.type)) return { ok: false, error: `Tag ${i + 1} has an unknown event type.` };
    if (typeof t.t !== "number" || !Number.isFinite(t.t) || t.t < 0) return { ok: false, error: `Tag ${i + 1} has an invalid time.` };
    tags.push({
      id: typeof t.id === "string" && t.id.length <= 64 ? t.id : `tag_import_${i}`,
      t: cleanTime(t.t),
      type: t.type as EventType,
      side: t.side === "home" || t.side === "away" ? t.side : null,
      number: cleanNumber(t.number),
      note: typeof t.note === "string" ? t.note.slice(0, MAX_NOTE) : "",
    });
  }
  return {
    ok: true,
    session: {
      schema: "sportiq-tags/1",
      videoId: d.videoId,
      sides: { home: name(sides.home, "Home"), away: name(sides.away, "Away") },
      tags: tags.sort(byTime),
      updatedAt: typeof d.updatedAt === "string" ? d.updatedAt : new Date(0).toISOString(),
    },
  };
}
