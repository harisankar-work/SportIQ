// Client-side mirror of services/cv/app/youtube.py for instant feedback.
// The backend remains authoritative. This never fetches or extracts media.

const VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;
const WATCH_HOSTS = new Set(["youtube.com", "www.youtube.com", "m.youtube.com"]);
const SHORT_HOSTS = new Set(["youtu.be", "www.youtu.be"]);
const NOCOOKIE_HOSTS = new Set(["youtube-nocookie.com", "www.youtube-nocookie.com"]);

export type ParseResult = { ok: true; videoId: string; startSeconds: number | null } | { ok: false; error: string };

function parseTimestamp(raw: string | null): number | null {
  if (!raw) return null;
  const v = raw.trim().toLowerCase();
  if (/^\d+$/.test(v)) return Number(v);
  const m = v.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$/);
  if (!m || !(m[1] || m[2] || m[3])) return null;
  return Number(m[1] ?? 0) * 3600 + Number(m[2] ?? 0) * 60 + Number(m[3] ?? 0);
}

export function parseYouTubeUrl(input: string): ParseResult {
  let raw = (input ?? "").trim();
  if (!raw || raw.length > 2048) return { ok: false, error: "Enter a YouTube video URL." };
  if (!raw.includes("://")) raw = "https://" + raw;
  let u: URL;
  try {
    u = new URL(raw);
  } catch {
    return { ok: false, error: "That does not look like a valid URL." };
  }
  if (u.protocol !== "https:" && u.protocol !== "http:") return { ok: false, error: "Only http(s) YouTube links are supported." };
  if (u.username || u.password) return { ok: false, error: "That does not look like a YouTube link." };
  const host = u.hostname.toLowerCase().replace(/\.$/, "");
  const parts = u.pathname.split("/").filter(Boolean);
  const start = parseTimestamp(u.searchParams.get("t") ?? u.searchParams.get("start"));
  let id: string | null = null;
  if (SHORT_HOSTS.has(host)) id = parts[0] ?? null;
  else if (WATCH_HOSTS.has(host) || NOCOOKIE_HOSTS.has(host)) {
    const head = parts[0] ?? "";
    if (head === "watch" && WATCH_HOSTS.has(host)) id = u.searchParams.get("v");
    else if ((head === "shorts" || head === "embed") && parts.length >= 2) id = parts[1];
    else if (head === "live") return { ok: false, error: "Live streams are not supported in this version." };
    else if (head === "playlist") return { ok: false, error: "Playlists are not supported. Paste a single video link." };
    else return { ok: false, error: "Unsupported YouTube link. Paste a single video link." };
  } else return { ok: false, error: "Only youtube.com and youtu.be links are supported." };
  if (!id || !VIDEO_ID.test(id)) return { ok: false, error: "Could not find a valid YouTube video ID in that link." };
  return { ok: true, videoId: id, startSeconds: start };
}
