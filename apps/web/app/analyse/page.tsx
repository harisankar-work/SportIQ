"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type DragEvent } from "react";
import { DemoButton } from "@/components/DemoButton";
import { Card, ErrorNote, Spinner } from "@/components/ui";
import { api, errorText, fmtSeconds, uploadVideo, type VideoOut } from "@/lib/api";

const MAX_MB = 500;
const LOW_RESOLUTION_LINES = 720; // same limit as the results' warning (services/cv/app/pipeline/runner.py)
const ACCEPT = ["video/mp4", "video/quicktime", "video/webm"];

export default function AnalysePage() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [rights, setRights] = useState(false);
  const [drag, setDrag] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [video, setVideo] = useState<VideoOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sampleFps, setSampleFps] = useState(5);
  const [teams, setTeams] = useState(true);
  const [numbers, setNumbers] = useState(true);
  const [broadcast, setBroadcast] = useState(true);
  const [starting, setStarting] = useState(false);

  useEffect(() => () => { if (previewUrl) URL.revokeObjectURL(previewUrl); }, [previewUrl]);

  const uploading = progress !== null && !video;

  function choose(f: File | undefined) {
    if (!f || uploading || starting) return; // the settings below must always belong to the file shown
    setError(null);
    const okType = ACCEPT.includes(f.type) || /\.(mp4|mov|webm)$/i.test(f.name);
    if (!okType) return setError("Unsupported file type. Choose an MP4, MOV or WebM video.");
    if (f.size > MAX_MB * 1024 * 1024) return setError(`That file is ${(f.size / 1e6).toFixed(0)} MB. The limit is ${MAX_MB} MB.`);
    if (f.size === 0) return setError("That file is empty.");
    if (video) api.deleteVideo(video.video_id).catch(() => undefined); // replaced before it was analysed
    setVideo(null);
    setProgress(null);
    setRights(false); // permission is confirmed for one file at a time
    setFile(f);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(URL.createObjectURL(f));
  }

  async function doUpload() {
    if (!file || !rights) return;
    setError(null);
    setProgress(0);
    try {
      setVideo(await uploadVideo(file, rights, setProgress));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed.");
      setProgress(null);
    }
  }

  async function start() {
    if (!video) return;
    setStarting(true);
    try {
      const a = await api.startAnalysis(video.video_id, {
        sample_fps: sampleFps,
        enable_team_clustering: teams,
        enable_jersey_numbers: numbers,
        enable_broadcast_render: broadcast,
      });
      router.push(`/analysis/${a.analysis_id}`);
    } catch (e) {
      setError(errorText(e, "Could not start the analysis."));
      setStarting(false);
    }
  }

  async function discard() {
    setError(null);
    try {
      if (video) await api.deleteVideo(video.video_id);
    } catch (e) {
      return setError(`The upload was not deleted. ${errorText(e, "")}`);
    }
    setVideo(null);
    setRights(false);
    setFile(null);
    setProgress(null);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDrag(false);
    choose(e.dataTransfer.files?.[0]);
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6 px-4 py-10">
      <header className="space-y-2">
        <h1 className="text-3xl font-bold tracking-tight">Analyse a video</h1>
        <p className="text-muted">Upload football footage you have permission to process. MP4, MOV or WebM, up to {MAX_MB} MB and 20 minutes.</p>
      </header>

      <Card>
        <div
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={onDrop}
          className={`flex flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed px-4 py-10 text-center transition-colors ${drag ? "border-lime bg-lime/5" : "border-line"}`}
        >
          <p className="text-sm">{file ? <span className="font-medium">{file.name}</span> : "Drag and drop a video here"}</p>
          <p className="text-xs text-muted">{file ? `${(file.size / 1e6).toFixed(1)} MB` : "or"}</p>
          <button type="button" onClick={() => inputRef.current?.click()} disabled={uploading || starting} className="rounded-lg border border-line bg-panel-2 px-4 py-2 text-sm hover:border-lime disabled:opacity-50">
            {file ? "Choose a different file" : "Choose a file"}
          </button>
          <input ref={inputRef} type="file" accept=".mp4,.mov,.webm,video/mp4,video/quicktime,video/webm" className="sr-only" aria-label="Video file" disabled={uploading || starting} onChange={(e) => {
            choose(e.target.files?.[0]);
            e.target.value = ""; // so picking the same file again still counts as a change
          }} />
        </div>

        {previewUrl && (
          <video src={previewUrl} controls muted className="mt-4 aspect-video w-full rounded-xl bg-ink" aria-label="Local preview of the selected video" />
        )}

        {file && !video && (
          <div className="mt-4 space-y-3">
            <label className="flex items-start gap-3 text-sm">
              <input type="checkbox" checked={rights} onChange={(e) => setRights(e.target.checked)} className="mt-0.5 h-4 w-4 accent-lime" />
              <span>
                I confirm I own this footage or have permission to process it. I understand SportIQ does not identify people and that I can delete the video and results at any time.
              </span>
            </label>
            <button type="button" onClick={doUpload} disabled={!rights || progress !== null} className="inline-flex items-center gap-2 rounded-xl bg-lime px-5 py-2.5 text-sm font-semibold text-ink hover:bg-lime-dim disabled:opacity-50">
              {progress !== null && <Spinner />} {progress !== null ? `Uploading… ${progress.toFixed(0)}%` : "Upload and validate"}
            </button>
            {progress !== null && (
              <div className="h-1.5 w-full overflow-hidden rounded bg-line" role="progressbar" aria-valuenow={Math.round(progress)} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress">
                <div className="h-full bg-lime transition-all" style={{ width: `${progress}%` }} />
              </div>
            )}
          </div>
        )}
        {error && <div className="mt-4"><ErrorNote>{error}</ErrorNote></div>}
      </Card>

      {video && (
        <Card>
          <h2 className="mb-3 text-base font-semibold">Video validated</h2>
          <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            {[
              ["Duration", fmtSeconds(video.metadata.duration_seconds)],
              ["Dimensions", `${video.metadata.width}×${video.metadata.height}`],
              ["Frame rate", `${video.metadata.fps.toFixed(2)} fps`],
              ["File size", `${(video.metadata.size_bytes / 1e6).toFixed(1)} MB`],
            ].map(([k, v]) => (
              <div key={k} className="rounded-lg border border-line bg-ink/40 p-3">
                <dt className="text-xs text-muted">{k}</dt>
                <dd className="tabular mt-1 font-medium">{v}</dd>
              </div>
            ))}
          </dl>
          {Math.min(video.metadata.width, video.metadata.height) < LOW_RESOLUTION_LINES && (
            <p className="mt-3 rounded-lg border border-limited/40 bg-limited/10 px-3 py-2 text-sm">
              This video is small. Below {LOW_RESOLUTION_LINES} lines, players in wide views are often too small to find, so many or all of them can be missing. Use a larger copy if you have one.
            </p>
          )}
          <fieldset className="mt-5 grid gap-4 sm:grid-cols-2">
            <legend className="sr-only">Analysis settings</legend>
            <label className="text-sm">
              <span className="mb-1 block text-muted">Frames analysed per second</span>
              <select value={sampleFps} onChange={(e) => setSampleFps(Number(e.target.value))} className="w-full rounded-lg border border-line bg-ink/70 px-3 py-2">
                <option value={2}>2 fps (fastest)</option>
                <option value={5}>5 fps (recommended)</option>
                <option value={10}>10 fps (slower, finer trails)</option>
              </select>
            </label>
            <label className="flex items-center gap-3 self-end text-sm">
              <input type="checkbox" checked={teams} onChange={(e) => setTeams(e.target.checked)} className="h-4 w-4 accent-lime" />
              Estimate kit-colour groups (abstains when unclear)
            </label>
            <label className="flex items-center gap-3 text-sm sm:col-span-2">
              <input type="checkbox" checked={numbers} onChange={(e) => setNumbers(e.target.checked)} className="h-4 w-4 accent-lime" />
              Read shirt numbers (experimental; needs players large on screen)
            </label>
            <label className="flex items-start gap-3 text-sm sm:col-span-2">
              <input type="checkbox" checked={broadcast} onChange={(e) => setBroadcast(e.target.checked)} className="mt-0.5 h-4 w-4 accent-lime" />
              <span>
                Render the broadcast view and runs videos
                <span className="block text-xs text-muted">
                  Encoding it can take as long as the analysis itself. Untick for a faster run: every other result is the same.
                </span>
              </span>
            </label>
          </fieldset>
          <div className="mt-5 flex flex-wrap gap-3">
            <button type="button" onClick={start} disabled={starting} className="inline-flex items-center gap-2 rounded-xl bg-lime px-5 py-2.5 text-sm font-semibold text-ink hover:bg-lime-dim disabled:opacity-50">
              {starting && <Spinner />} Start analysis
            </button>
            <button type="button" onClick={discard} disabled={starting} className="rounded-xl border border-line px-4 py-2.5 text-sm text-muted hover:text-text disabled:opacity-50">
              Delete upload
            </button>
          </div>
        </Card>
      )}

      <Card className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="font-semibold">No footage to hand?</h2>
          <p className="text-sm text-muted">Run the demo on a synthetic, rights-free clip generated with OpenCV.</p>
        </div>
        <DemoButton />
      </Card>
    </div>
  );
}
