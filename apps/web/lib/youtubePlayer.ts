// Loader for YouTube's official IFrame Player API (https://developers.google.com/youtube/iframe_api_reference).
// SportIQ only uses it to play the video and read the current playback time for tags.
// It never accesses video frames: the player runs in YouTube's own cross-origin iframe.

export interface YTPlayer {
  getCurrentTime(): number;
  getDuration(): number;
  getPlayerState(): number;
  playVideo(): void;
  pauseVideo(): void;
  seekTo(seconds: number, allowSeekAhead: boolean): void;
  destroy(): void;
}

interface YTNamespace {
  Player: new (
    el: HTMLElement,
    opts: {
      host?: string;
      videoId: string;
      width?: string | number;
      height?: string | number;
      playerVars?: Record<string, string | number>;
      events?: {
        onReady?: (e: { target: YTPlayer }) => void;
        onStateChange?: (e: { data: number; target: YTPlayer }) => void;
        onError?: (e: { data: number }) => void;
      };
    },
  ) => YTPlayer;
  PlayerState: { PLAYING: number; PAUSED: number; ENDED: number };
}

declare global {
  interface Window {
    YT?: YTNamespace;
    onYouTubeIframeAPIReady?: () => void;
  }
}

let loading: Promise<YTNamespace> | null = null;

export function loadYouTubeApi(timeoutMs = 15000): Promise<YTNamespace> {
  if (window.YT?.Player) return Promise.resolve(window.YT);
  if (loading) return loading;
  loading = new Promise<YTNamespace>((resolve, reject) => {
    const prev = window.onYouTubeIframeAPIReady;
    const timer = window.setTimeout(() => {
      loading = null;
      reject(new Error("The YouTube player did not load. Check your connection or content blockers."));
    }, timeoutMs);
    window.onYouTubeIframeAPIReady = () => {
      window.clearTimeout(timer);
      prev?.();
      resolve(window.YT!);
    };
    const s = document.createElement("script");
    s.src = "https://www.youtube.com/iframe_api";
    s.async = true;
    s.onerror = () => {
      window.clearTimeout(timer);
      loading = null;
      reject(new Error("The YouTube player could not be loaded."));
    };
    document.head.appendChild(s);
  });
  return loading;
}

// Error codes from the IFrame API reference.
export function playerErrorMessage(code: number): string {
  if (code === 2) return "YouTube rejected the video ID.";
  if (code === 5) return "This video cannot be played in the HTML5 player.";
  if (code === 100) return "This video was not found, or it is private or removed.";
  if (code === 101 || code === 150) return "The owner does not allow this video to be played in embedded players, so it can't be tagged here.";
  return `The YouTube player reported error ${code}.`;
}
