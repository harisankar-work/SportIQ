// Typed client for the SportIQ CV service (/api/v1). The API base URL is not a secret.
import type { AnalysisList } from "./recent";

export const API_BASE = (process.env.NEXT_PUBLIC_SPORTIQ_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export const apiUrl = (path: string | null | undefined) => (path ? `${API_BASE}${path}` : null);

export type Quality = "good" | "limited" | "unavailable" | "unusable";

export interface YouTubeResolve {
  valid: boolean;
  video_id: string | null;
  embed_url: string | null;
  watch_url: string | null;
  start_seconds: number | null;
  metadata: { title: string | null; channel_title: string | null; duration_seconds: number | null; thumbnail_url: string | null };
  analysis_mode: "preview_only";
  message: string;
}

export interface MediaMetadata {
  container: string;
  duration_seconds: number;
  width: number;
  height: number;
  fps: number;
  frame_count: number;
  video_codec: string | null;
  size_bytes: number;
  probe: string;
}

export interface VideoOut {
  video_id: string;
  filename: string;
  metadata: MediaMetadata;
  stream_url: string;
  suggested_config?: Record<string, unknown>;
}

export interface AnalysisStatus {
  analysis_id: string;
  video_id: string;
  status: "queued" | "processing" | "completed" | "completed_with_limitations" | "failed" | "cancelled";
  stage: string | null;
  progress_percent: number | null;
  message: string | null;
  error: string | null;
  created_at: string;
  completed_at: string | null;
  config?: Record<string, unknown>;
}

export interface Observation {
  timestamp_seconds: number;
  bbox_xyxy: [number, number, number, number];
  footpoint_image_xy: [number, number];
  pitch_xy_m: [number, number] | null;
  confidence: number;
}

export interface Track {
  track_id: string;
  shot_id: string;
  team_cluster: string | null;
  team_confidence: number | null;
  observed_duration_seconds: number;
  observed_frames: number;
  mean_detection_confidence: number;
  quality_flags: string[];
  rejoins?: number; // times this segment picked its player back up after losing them (tracker 0.2.0+)
  split_from?: string | null; // a later piece of a segment cut where the shirt switched kit (tracker 0.3.0+)
  stable: boolean;
  jersey_number?: JerseyNumber;
  observations: Observation[];
}

export interface JerseyNumber {
  value: number | null;
  confidence: number | null;
  status: "read" | "too_small" | "unreadable" | "ambiguous" | "not_attempted" | "disabled";
  reads: number;
  attempts: number;
  candidates: { value: number; count: number }[];
}

export interface NumberGroup {
  kit_group: string;
  number: number;
  track_ids: string[];
  shot_ids: string[];
  observed_seconds: number;
  first_seen_seconds: number;
  conflict: boolean;
}

export interface JerseyNumbersValue {
  groups: NumberGroup[];
  unlinked_track_ids: string[];
  tracks_with_number: number;
  stable_tracks: number;
  too_small_tracks: number;
}

export interface Shot {
  shot_id: string;
  start_seconds: number;
  end_seconds: number;
  duration_seconds: number;
  shot_type: "wide" | "medium_or_unknown" | "close_up_or_non_pitch";
  quality: Quality;
  flags: string[];
  stable_tracks: number;
  peak_visible_tracks?: number | null;
  mean_pitch_green_ratio?: number;
  // From Amendment 15 on: SportIQ's own decision, and what the user changed about it (null when nothing).
  automatic?: { shot_type: Shot["shot_type"]; quality: Quality };
  user_correction?: { shot_type: Shot["shot_type"] | null; use: boolean | null } | null;
  thumbnail: string | null;
  pitch_calibration: {
    status: string;
    reprojection_error: number | null;
    holdout_error?: number | null;
    calibrated_at_seconds?: number;
    source?: "user" | "demo_generator";
    projected_frames?: number;
    points?: number;
    fit_check?: "checked" | "unverified_minimum_points";
    camera_motion?: { status: string; frames: number; lost_frames: number; median_inliers: number | null };
    reason?: string;
  };
}

export interface MetricValue<T = unknown> {
  value: T | null;
  quality?: Quality;
  status?: string;
  definition?: string;
  [k: string]: unknown;
}

export interface Results {
  schema_version: string;
  pipeline_version: string;
  analysis_id: string;
  video_id: string;
  source: { filename: string; duration_seconds: number; width: number; height: number; fps: number; video_codec: string | null };
  analysis: {
    status: string;
    sample_fps: number;
    detector_confidence: number;
    model_name: string;
    model_version: string;
    tracker: string;
    sampled_frames: number;
    raw_detections: number;
    processing_seconds: number;
    completed_at: string;
  };
  coverage: { analysed_seconds: number; usable_shot_seconds: number; wide_shot_seconds: number; coverage_ratio: number | null };
  shots: Shot[];
  tracks: Track[];
  metrics: Record<string, MetricValue>;
  limitations: string[];
  artifacts: {
    annotated_preview_url: string | null;
    source_video_url: string;
    heatmap_urls: { label: string; key: string; url: string }[];
    observations_csv_url: string;
    results_json_url: string;
    broadcast_video_url?: string | null;
    tactical_snapshot_url?: string | null;
    runs_view_url?: string | null;
  };
  runs_view?: { status: "rendered" | "disabled" | "failed" | "writer_unavailable" | "no_calibrated_shots" };
  broadcast?: {
    status: "rendered" | "disabled" | "failed" | "writer_unavailable";
    renderer?: string;
    codec?: string | null;
    fps?: number;
    size?: [number, number];
    mini_map?: "calibrated_shots_only" | "no_calibrated_shots";
    snapshot?: {
      timestamp_seconds: number;
      shot_id: string;
      team_shape_visible: Record<string, { visible_players: number; width_m: number | null; depth_m: number | null }>;
    } | null;
    reason?: string;
  };
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/** What to tell the user when a request fails. The browser itself only says "Failed to fetch" when the service is down. */
export function errorText(e: unknown, fallback: string): string {
  if (!(e instanceof Error)) return fallback;
  return e.message === "Failed to fetch" ? "Could not reach the SportIQ analysis service. Check that it is running, then try again." : e.message;
}

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {}
    throw new ApiError(detail, res.status);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => fetch(`${API_BASE}/health`).then((r) => handle<{ status: string; worker_alive: boolean | null }>(r)),
  resolveYouTube: (url: string) =>
    fetch(`${API_BASE}/api/v1/youtube/resolve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    }).then((r) => handle<YouTubeResolve>(r)),
  createDemo: () => fetch(`${API_BASE}/api/v1/demo`, { method: "POST" }).then((r) => handle<VideoOut>(r)),
  startAnalysis: (video_id: string, config: Record<string, unknown>) =>
    fetch(`${API_BASE}/api/v1/analyses`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ video_id, config }),
    }).then((r) => handle<{ analysis_id: string; status: string }>(r)),
  listAnalyses: (limit = 8, offset = 0) =>
    fetch(`${API_BASE}/api/v1/analyses?limit=${limit}&offset=${offset}`, { cache: "no-store" }).then((r) => handle<AnalysisList>(r)),
  status: (id: string) => fetch(`${API_BASE}/api/v1/analyses/${encodeURIComponent(id)}`, { cache: "no-store" }).then((r) => handle<AnalysisStatus>(r)),
  results: (id: string) => fetch(`${API_BASE}/api/v1/analyses/${encodeURIComponent(id)}/results`).then((r) => handle<Results>(r)),
  cancel: (id: string) => fetch(`${API_BASE}/api/v1/analyses/${encodeURIComponent(id)}/cancel`, { method: "POST" }).then((r) => handle<AnalysisStatus>(r)),
  retry: (id: string) =>
    fetch(`${API_BASE}/api/v1/analyses/${encodeURIComponent(id)}/retry`, { method: "POST" }).then((r) => handle<{ analysis_id: string }>(r)),
  deleteAnalysis: (id: string) =>
    fetch(`${API_BASE}/api/v1/analyses/${encodeURIComponent(id)}`, { method: "DELETE" }).then((r) => handle<{ deleted: boolean }>(r)),
  deleteVideo: (id: string) => fetch(`${API_BASE}/api/v1/videos/${encodeURIComponent(id)}`, { method: "DELETE" }).then((r) => handle<{ deleted: boolean }>(r)),
};

/** Upload with real progress events (fetch has no upload progress). */
export function uploadVideo(file: File, confirmRights: boolean, onProgress: (pct: number) => void): Promise<VideoOut> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append("file", file);
    form.append("confirm_rights", confirmRights ? "true" : "false");
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}/api/v1/videos`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress((e.loaded / e.total) * 100);
    xhr.onload = () => {
      let body: { detail?: string } & Partial<VideoOut> = {};
      try {
        body = JSON.parse(xhr.responseText);
      } catch {}
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as VideoOut);
      else reject(new Error(typeof body.detail === "string" ? body.detail : `Upload failed (${xhr.status})`));
    };
    xhr.onerror = () => reject(new Error("Could not reach the SportIQ analysis service. Is it running on " + API_BASE + "?"));
    xhr.send(form);
  });
}

export const fmtSeconds = (s: number | null | undefined) => {
  if (s == null || !Number.isFinite(s)) return "—";
  if (Number(s.toFixed(1)) < 60) return `${s.toFixed(1)}s`;
  const whole = Math.round(s); // round first, so 119.7 s is 2:00 and not 1:60
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
};
