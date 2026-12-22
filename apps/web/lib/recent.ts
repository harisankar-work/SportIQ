// Formatting for the "Recent analyses" list. Pure functions so they can be unit-tested (tests/recent.test.ts).
export type AnalysisStatusValue = "queued" | "processing" | "completed" | "completed_with_limitations" | "failed" | "cancelled";

export interface AnalysisListItem {
  analysis_id: string;
  video_id: string;
  filename: string;
  duration_seconds: number | null;
  status: AnalysisStatusValue;
  created_at: string;
  completed_at: string | null;
}

export interface AnalysisList {
  analyses: AnalysisListItem[];
  total: number;
  limit: number;
  offset: number;
}

export type StatusTone = "good" | "warn" | "busy" | "bad" | "muted";

const STATUS: Record<AnalysisStatusValue, { label: string; tone: StatusTone }> = {
  completed: { label: "Complete", tone: "good" },
  completed_with_limitations: { label: "Complete, with limitations", tone: "warn" },
  processing: { label: "Processing", tone: "busy" },
  queued: { label: "Queued", tone: "busy" },
  failed: { label: "Failed", tone: "bad" },
  cancelled: { label: "Cancelled", tone: "muted" },
};

export function statusInfo(status: string): { label: string; tone: StatusTone } {
  return STATUS[status as AnalysisStatusValue] ?? { label: status, tone: "muted" };
}

export function isActive(status: string): boolean {
  return status === "queued" || status === "processing";
}

/** "0:22", "3:30", "1:02:05"; null when the duration is unknown (never shown as 0:00). */
export function formatDuration(seconds: number | null | undefined): string | null {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return null;
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

/** "just now", "5 min ago", "3 h ago", "2 days ago"; falls back to the date for anything older than a week. */
export function formatAgo(iso: string, now: Date = new Date()): string {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return "";
  const secs = Math.max(0, Math.round((now.getTime() - t) / 1000));
  if (secs < 60) return "just now";
  if (secs < 3600) return `${Math.floor(secs / 60)} min ago`;
  if (secs < 86400) return `${Math.floor(secs / 3600)} h ago`;
  const days = Math.floor(secs / 86400);
  if (days < 7) return `${days} day${days === 1 ? "" : "s"} ago`;
  return new Date(t).toISOString().slice(0, 10);
}
