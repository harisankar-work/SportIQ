"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { api } from "@/lib/api";
import {
  EVENTS, addTag, eventForKey, eventInfo, fmtClock, isVideoId, newSession, parseSession, pushDigit, removeTag,
  storageKey, summarise, toCSV, updateTag, type EventType, type Side, type TagSession,
} from "@/lib/tags";
import { loadYouTubeApi, playerErrorMessage, type YTPlayer } from "@/lib/youtubePlayer";
import { Card, ErrorNote, SectionTitle } from "../ui";

function download(name: string, body: string, type: string) {
  const url = URL.createObjectURL(new Blob([body], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function loadSession(videoId: string): TagSession {
  try {
    const raw = localStorage.getItem(storageKey(videoId));
    if (raw) {
      const r = parseSession(raw, videoId);
      if (r.ok) return r.session;
    }
  } catch {
    /* storage unavailable: start empty */
  }
  return newSession(videoId);
}

function isTyping(el: EventTarget | null) {
  const t = el as HTMLElement | null;
  return !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
}

export function Tagger({ videoId }: { videoId: string }) {
  const valid = isVideoId(videoId);
  const host = useRef<HTMLDivElement>(null);
  const player = useRef<YTPlayer | null>(null);
  const [ready, setReady] = useState(false);
  const [playerError, setPlayerError] = useState<string | null>(null);
  const [now, setNow] = useState(0);
  const [duration, setDuration] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [title, setTitle] = useState<string | null>(null);

  // Rendered client-side only (see TagView), so browser storage is available here.
  const [session, setSession] = useState<TagSession | null>(() => (valid ? loadSession(videoId) : null));
  const [side, setSide] = useState<Side>("home");
  const [digits, setDigits] = useState("");
  const [flash, setFlash] = useState("");
  const [lastId, setLastId] = useState<string | null>(null);
  const [shortcutsPaused, setShortcutsPaused] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);
  const undoStack = useRef<string[]>([]);

  useEffect(() => {
    if (!session) return;
    try {
      localStorage.setItem(storageKey(videoId), JSON.stringify(session));
    } catch {
      /* quota or private mode: tags still work for this visit */
    }
  }, [session, videoId]);

  // Official YouTube player (privacy-enhanced host).
  useEffect(() => {
    if (!valid || !host.current) return;
    const wrapper = host.current;
    const mount = document.createElement("div");
    wrapper.appendChild(mount);
    let cancelled = false;
    const start = Number(new URLSearchParams(window.location.search).get("t") ?? 0);
    loadYouTubeApi()
      .then((YT) => {
        if (cancelled) return;
        player.current = new YT.Player(mount, {
          host: "https://www.youtube-nocookie.com",
          videoId,
          width: "100%",
          height: "100%",
          playerVars: { playsinline: 1, rel: 0, ...(Number.isFinite(start) && start > 0 ? { start: Math.floor(start) } : {}) },
          events: {
            onReady: (e) => {
              setReady(true);
              setDuration(e.target.getDuration() || 0);
            },
            onStateChange: (e) => {
              setPlaying(e.data === YT.PlayerState.PLAYING);
              const d = e.target.getDuration();
              if (d) setDuration(d);
            },
            onError: (e) => setPlayerError(playerErrorMessage(e.data)),
          },
        });
      })
      .catch((err: Error) => !cancelled && setPlayerError(err.message));
    return () => {
      cancelled = true;
      player.current?.destroy();
      player.current = null;
      wrapper.innerHTML = "";
    };
  }, [videoId, valid]);

  useEffect(() => {
    if (!ready) return;
    const id = window.setInterval(() => setNow(player.current?.getCurrentTime() ?? 0), 250);
    return () => window.clearInterval(id);
  }, [ready]);

  useEffect(() => {
    if (!valid) return;
    api.resolveYouTube(`https://www.youtube.com/watch?v=${videoId}`).then((r) => setTitle(r.metadata?.title ?? null)).catch(() => {});
  }, [videoId, valid]);

  // Keyboard shortcuts stop working while the YouTube iframe has focus; say so.
  useEffect(() => {
    const onBlur = () => setTimeout(() => setShortcutsPaused(document.activeElement instanceof HTMLIFrameElement), 0);
    const onFocus = () => setShortcutsPaused(false);
    window.addEventListener("blur", onBlur);
    window.addEventListener("focus", onFocus);
    return () => {
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("focus", onFocus);
    };
  }, []);

  const seek = useCallback((t: number) => {
    player.current?.seekTo(Math.max(0, t), true);
    setNow(Math.max(0, t));
  }, []);

  const tag = useCallback(
    (type: EventType) => {
      const t = player.current?.getCurrentTime() ?? now;
      const number = digits ? Number(digits) : null;
      const id = `tag_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
      setSession((s) => (s ? addTag(s, { t, type, side, number }, id) : s));
      undoStack.current.push(id);
      setLastId(id);
      setDigits("");
      const sideName = side && session ? session.sides[side] : "No side";
      setFlash(`${eventInfo(type).label} · ${sideName}${number ? ` #${number}` : ""} at ${fmtClock(t)}`);
    },
    [digits, now, side, session],
  );

  const undo = useCallback(() => {
    const id = undoStack.current.pop();
    if (!id) return;
    setSession((s) => (s ? removeTag(s, id) : s));
    setFlash("Removed the last tag");
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e.target)) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        undo();
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const p = player.current;
      if (e.key === " ") {
        e.preventDefault();
        if (p && p.getPlayerState() === 1) p.pauseVideo();
        else p?.playVideo();
      } else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        const step = (e.shiftKey ? 1 : 5) * (e.key === "ArrowLeft" ? -1 : 1);
        seek((p?.getCurrentTime() ?? 0) + step);
      } else if (/^\d$/.test(e.key)) {
        setDigits((d) => pushDigit(d, e.key));
      } else if (e.key === "Backspace") {
        setDigits((d) => d.slice(0, -1));
      } else if (e.key === "Escape") {
        setDigits("");
      } else if (e.key.toLowerCase() === "a") {
        setSide("home");
      } else if (e.key.toLowerCase() === "b") {
        setSide("away");
      } else if (e.key.toLowerCase() === "n") {
        setSide(null);
      } else {
        const ev = eventForKey(e.key);
        if (ev && !e.shiftKey) {
          e.preventDefault();
          tag(ev.type);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [seek, tag, undo]);

  const summary = useMemo(() => (session ? summarise(session) : []), [session]);
  const goals = summary.find((r) => r.type === "goal");

  async function onImport(e: ChangeEvent<HTMLInputElement>) {
    setImportError(null);
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > 2_000_000) return setImportError("That file is too large for a tag export.");
    const r = parseSession(await file.text(), videoId);
    if (!r.ok) return setImportError(r.error);
    if (session?.tags.length && !window.confirm(`Replace your ${session.tags.length} current tags with the ${r.session.tags.length} in this file?`)) return;
    undoStack.current = [];
    setSession(r.session);
    setFlash(`Imported ${r.session.tags.length} tags`);
  }

  function clearAll() {
    if (!session?.tags.length) return;
    if (!window.confirm(`Delete all ${session.tags.length} tags for this video from this browser? This can't be undone unless you exported them.`)) return;
    undoStack.current = [];
    setSession(newSession(videoId));
    setFlash("All tags deleted");
  }

  if (!valid) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-10">
        <ErrorNote>That is not a valid YouTube video ID.</ErrorNote>
        <Link href="/tag" className="mt-4 inline-block text-lime underline">Paste a YouTube link</Link>
      </div>
    );
  }

  const sideName = (s: Side) => (s && session ? session.sides[s] : "No side");

  return (
    <div className="mx-auto max-w-7xl space-y-6 px-4 py-8">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <Link href="/tag" className="text-sm text-muted hover:text-text">← Tag another match</Link>
          <h1 className="mt-1 break-words text-2xl font-bold tracking-tight">{title ?? `YouTube video ${videoId}`}</h1>
          <p className="text-sm text-muted">
            Manual tagging · your tags are saved in this browser only · SportIQ never downloads YouTube videos
          </p>
        </div>
        {goals && (
          <p className="shrink-0 rounded-xl border border-line bg-panel px-4 py-2 font-mono text-lg" aria-label="Goals tagged">
            {session?.sides.home} {goals.home} – {goals.away} {session?.sides.away}
          </p>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-[1.5fr_1fr]">
        <div className="space-y-4">
          <div className="overflow-hidden rounded-2xl border border-line bg-ink">
            <div ref={host} className="aspect-video w-full [&>div]:h-full [&_iframe]:h-full [&_iframe]:w-full" />
            {playerError && <div className="border-t border-line p-3"><ErrorNote>{playerError}</ErrorNote></div>}
          </div>

          <Timeline session={session} duration={duration} now={now} onSeek={seek} lastId={lastId} />

          {shortcutsPaused && (
            <p role="status" className="rounded-lg border border-limited/50 bg-limited/10 px-3 py-2 text-sm text-limited">
              Keyboard shortcuts are paused while the YouTube player has focus. Click anywhere outside the video to resume.
            </p>
          )}

          <Card>
            <div className="flex flex-wrap items-center gap-2">
              <span className="mr-1 text-sm text-muted">Side</span>
              {(["home", "away", null] as Side[]).map((s) => (
                <button
                  key={String(s)}
                  type="button"
                  onClick={() => setSide(s)}
                  aria-pressed={side === s}
                  className={`rounded-lg border px-3 py-1.5 text-sm ${side === s ? "border-lime bg-lime text-ink" : "border-line hover:border-lime"}`}
                >
                  {sideName(s)} <kbd className="ml-1 font-mono text-xs opacity-70">{s === "home" ? "A" : s === "away" ? "B" : "N"}</kbd>
                </button>
              ))}
              <span className="ml-auto flex items-center gap-2 text-sm">
                <span className="text-muted">Shirt #</span>
                <span className="min-w-[2.5rem] rounded-md border border-line px-2 py-1 text-center font-mono" aria-live="polite">{digits || "–"}</span>
                {digits && <button type="button" onClick={() => setDigits("")} className="text-xs text-muted underline">clear</button>}
              </span>
            </div>
            <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {EVENTS.map((e) => (
                <button
                  key={e.type}
                  type="button"
                  disabled={!ready}
                  onClick={() => tag(e.type)}
                  className="flex items-center justify-between rounded-lg border border-line px-3 py-2 text-left text-sm hover:border-lime disabled:opacity-50"
                >
                  <span className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full" style={{ background: e.color }} />
                    {e.label}
                  </span>
                  <kbd className="font-mono text-xs text-muted">{e.key.toUpperCase()}</kbd>
                </button>
              ))}
            </div>
            <p className="mt-3 min-h-5 text-sm text-lime" aria-live="polite">{flash}</p>
            <details className="mt-2 text-xs text-muted">
              <summary className="cursor-pointer">Keyboard shortcuts</summary>
              <ul className="mt-2 grid gap-1 sm:grid-cols-2">
                <li><kbd>Space</kbd> play / pause</li>
                <li><kbd>←</kbd> <kbd>→</kbd> back / forward 5 s (<kbd>Shift</kbd>: 1 s)</li>
                <li><kbd>A</kbd> / <kbd>B</kbd> / <kbd>N</kbd> home / away / no side</li>
                <li><kbd>0–9</kbd> shirt number for the next tag, <kbd>Esc</kbd> clears</li>
                <li>Event letters shown on the buttons tag the current time</li>
                <li><kbd>Ctrl</kbd>/<kbd>⌘</kbd>+<kbd>Z</kbd> undo the last tag</li>
              </ul>
            </details>
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <SectionTitle aside={<span className="text-xs text-muted">{session?.tags.length ?? 0} tags</span>}>Tags</SectionTitle>
            {!session || session.tags.length === 0 ? (
              <p className="text-sm text-muted">No tags yet. Play the video and press a letter, or click an event button, when something happens.</p>
            ) : (
              <ul className="max-h-[28rem] space-y-1.5 overflow-y-auto pr-1">
                {session.tags.map((t) => {
                  const info = eventInfo(t.type);
                  return (
                    <li key={t.id} className={`rounded-lg border p-2 text-sm ${t.id === lastId ? "border-lime/70" : "border-line"}`}>
                      <div className="flex items-center gap-2">
                        <button type="button" onClick={() => seek(t.t)} className="font-mono text-lime hover:underline" title="Jump to this moment">
                          {fmtClock(t.t)}
                        </button>
                        <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: info.color }} />
                        <span className="font-medium">{info.label}</span>
                        <select
                          aria-label="Side"
                          value={t.side ?? ""}
                          onChange={(e) => setSession((s) => s && updateTag(s, t.id, { side: (e.target.value || null) as Side }))}
                          className="ml-auto rounded border border-line bg-ink px-1 py-0.5 text-xs"
                        >
                          <option value="home">{session.sides.home}</option>
                          <option value="away">{session.sides.away}</option>
                          <option value="">No side</option>
                        </select>
                        <button type="button" onClick={() => setSession((s) => s && removeTag(s, t.id))} className="text-xs text-muted hover:text-danger" aria-label={`Delete ${info.label} at ${fmtClock(t.t)}`}>
                          ✕
                        </button>
                      </div>
                      <div className="mt-1.5 flex items-center gap-2">
                        <label className="flex items-center gap-1 text-xs text-muted">
                          #
                          <input
                            inputMode="numeric"
                            value={t.number ?? ""}
                            onChange={(e) => setSession((s) => s && updateTag(s, t.id, { number: e.target.value ? Number(e.target.value.replace(/\D/g, "").slice(0, 2)) : null }))}
                            className="w-10 rounded border border-line bg-ink px-1 py-0.5 text-text"
                            aria-label="Shirt number"
                          />
                        </label>
                        <input
                          value={t.note}
                          placeholder="Note"
                          maxLength={200}
                          onChange={(e) => setSession((s) => s && updateTag(s, t.id, { note: e.target.value }))}
                          className="min-w-0 flex-1 rounded border border-line bg-ink px-2 py-0.5 text-xs"
                          aria-label="Note"
                        />
                        <button type="button" onClick={() => setSession((s) => s && updateTag(s, t.id, { t: t.t - 1 }))} className="text-xs text-muted hover:text-text" aria-label="One second earlier">−1s</button>
                        <button type="button" onClick={() => setSession((s) => s && updateTag(s, t.id, { t: t.t + 1 }))} className="text-xs text-muted hover:text-text" aria-label="One second later">+1s</button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>

          <Card>
            <SectionTitle>Summary</SectionTitle>
            {session && (
              <div className="mb-3 grid grid-cols-2 gap-2">
                {(["home", "away"] as const).map((s) => (
                  <label key={s} className="text-xs text-muted">
                    {s === "home" ? "Side A name" : "Side B name"}
                    <input
                      value={session.sides[s]}
                      maxLength={40}
                      onChange={(e) => setSession((x) => x && { ...x, sides: { ...x.sides, [s]: e.target.value || (s === "home" ? "Home" : "Away") } })}
                      className="mt-1 w-full rounded border border-line bg-ink px-2 py-1 text-sm text-text"
                    />
                  </label>
                ))}
              </div>
            )}
            {summary.length === 0 ? (
              <p className="text-sm text-muted">Counts appear here as you tag.</p>
            ) : (
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-muted">
                  <tr><th className="py-1 font-normal">Event</th><th className="font-normal">{session?.sides.home}</th><th className="font-normal">{session?.sides.away}</th><th className="font-normal">No side</th></tr>
                </thead>
                <tbody className="tabular">
                  {summary.map((r) => (
                    <tr key={r.type} className="border-t border-line/60">
                      <td className="py-1">{r.label}</td><td>{r.home}</td><td>{r.away}</td><td className="text-muted">{r.none || ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <p className="mt-3 text-xs text-muted">These counts are your own tags, not measured statistics.</p>
            <div className="no-print mt-4 flex flex-wrap gap-2 text-sm">
              <button type="button" disabled={!session?.tags.length} onClick={() => session && download(`sportiq-tags-${videoId}.csv`, toCSV(session), "text/csv")} className="rounded-lg border border-line px-3 py-1.5 hover:border-lime disabled:opacity-50">Export CSV</button>
              <button type="button" disabled={!session?.tags.length} onClick={() => session && download(`sportiq-tags-${videoId}.json`, JSON.stringify(session, null, 2), "application/json")} className="rounded-lg border border-line px-3 py-1.5 hover:border-lime disabled:opacity-50">Export JSON</button>
              <label className="cursor-pointer rounded-lg border border-line px-3 py-1.5 hover:border-lime">
                Import JSON
                <input type="file" accept="application/json,.json" onChange={onImport} className="sr-only" />
              </label>
              <button type="button" disabled={!session?.tags.length} onClick={clearAll} className="rounded-lg border border-line px-3 py-1.5 text-muted hover:border-danger hover:text-danger disabled:opacity-50">Delete all</button>
            </div>
            {importError && <div className="mt-3"><ErrorNote>{importError}</ErrorNote></div>}
          </Card>
        </div>
      </div>
      <span className="sr-only" aria-live="polite">{playing ? "Playing" : "Paused"}</span>
    </div>
  );
}

function Timeline({ session, duration, now, onSeek, lastId }: { session: TagSession | null; duration: number; now: number; onSeek: (t: number) => void; lastId: string | null }) {
  if (!duration) return <div className="h-10 rounded-lg border border-line bg-panel" aria-hidden />;
  return (
    <div
      className="relative h-10 cursor-pointer rounded-lg border border-line bg-panel"
      role="slider"
      tabIndex={0}
      aria-label="Video timeline with tags"
      aria-valuemin={0}
      aria-valuemax={Math.round(duration)}
      aria-valuenow={Math.round(now)}
      aria-valuetext={fmtClock(now)}
      onClick={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        onSeek(((e.clientX - r.left) / r.width) * duration);
      }}
      onKeyDown={(e) => e.stopPropagation()}
    >
      <div className="absolute inset-y-0 left-0 rounded-l-lg bg-lime/10" style={{ width: `${Math.min(100, (now / duration) * 100)}%` }} />
      {session?.tags.map((t) => (
        <button
          key={t.id}
          type="button"
          title={`${eventInfo(t.type).label} ${fmtClock(t.t)}`}
          onClick={(e) => {
            e.stopPropagation();
            onSeek(t.t);
          }}
          className={`absolute top-1.5 h-7 w-1.5 -translate-x-1/2 rounded-full ${t.id === lastId ? "ring-2 ring-text" : ""}`}
          style={{ left: `${Math.min(100, (t.t / duration) * 100)}%`, background: eventInfo(t.type).color }}
        />
      ))}
      <div className="absolute inset-y-0 w-0.5 bg-text" style={{ left: `${Math.min(100, (now / duration) * 100)}%` }} />
    </div>
  );
}
