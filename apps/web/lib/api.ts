// Typed client for the SportIQ CV service (/api/v1). The API base URL is not a secret.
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
  stable: boolean;
  observations: Observation[];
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
  thumbnail: string | null;
  pitch_calibration: { status: string; reprojection_error: number | null };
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
  };
}

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
    this.name = "ApiError";
  }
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
  status: (id: string) => fetch(`${API_BASE}/api/v1/analyses/${encodeURIComponent(id)}`, { cache: "no-store" }).then((r) => handle<AnalysisStatus>(r)),
  results: (id: string) => fetch(`${API_BASE}/api/v1/analyses/${encodeURIComponent(id)}/results`).then((r) => handle<Results>(r)),
  cancel: (id: string) => fetch(`${API_BASE}/api/v1/analyses/${encodeURIComponent(id)}/cancel`, { method: "POST" }).then((r) => handle<AnalysisStatus>(r)),
  retry: (id: string) =>
    fetch(`${API_BASE}/api/v1/analyses/${encodeURIComponent(id)}/retry`, { method: "POST" }).then((r) => handle<{ analysis_id: string }>(r)),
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
  const m = Math.floor(s / 60);
  const sec = s - m * 60;
  return m > 0 ? `${m}:${sec.toFixed(0).padStart(2, "0")}` : `${sec.toFixed(1)}s`;
};
