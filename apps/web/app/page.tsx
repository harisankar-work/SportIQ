import Link from "next/link";
import { DemoButton } from "@/components/DemoButton";
import { RecentAnalyses } from "@/components/RecentAnalyses";
import { YouTubeTagStart } from "@/components/YouTubeTagStart";

const STEPS = [
  { n: "01", t: "Detect camera cuts", d: "Colour-histogram signals split the clip into shots. Tracking restarts at every cut." },
  { n: "02", t: "Find visible players", d: "An OpenCV detector finds people on sampled frames of wide pitch views." },
  { n: "03", t: "Track within each shot", d: "Kalman-filter tracking links detections into short, shot-local movement paths." },
  { n: "04", t: "Show only what's supported", d: "Activity maps, kit-colour groups and a clear coverage report. No invented numbers." },
];

const MEASURED = [
  "Usable footage coverage",
  "Tracked appearances (shot-local)",
  "Screen-space activity maps",
  "Observed movement trails",
  "Kit-colour groups, if clearly separable",
  "Shirt numbers, when large enough to read (experimental)",
  "Running speeds, on shots where you mark the pitch",
  "Shot timeline with excluded segments",
];
const NOT_MEASURED = ["Possession %", "Pass counts", "Distance or match top speed", "Player identity", "Ratings or xG"];

export default function Home() {
  return (
    <div className="mx-auto max-w-6xl px-4">
      <section className="grid gap-10 py-14 lg:grid-cols-[1.1fr_1fr] lg:py-20">
        <div className="space-y-6">
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-lime">Football footage, explained</p>
          <h1 className="text-4xl font-bold leading-[1.05] tracking-tight sm:text-5xl">
            See the game behind the <span className="text-lime">highlights.</span>
          </h1>
          <p className="max-w-xl text-lg text-muted">
            Turn football footage into player movement maps, visual breakdowns and match insights, with an honest report of what the footage can and can&apos;t support.
          </p>
          <div className="flex flex-wrap items-center gap-3 pt-2">
            <Link href="/analyse" className="rounded-xl bg-lime px-5 py-2.5 text-sm font-semibold text-ink hover:bg-lime-dim">
              Upload a video
            </Link>
            <DemoButton />
          </div>
          <p className="text-xs text-muted">Automatic analysis runs on video files you own or are authorised to process.</p>
          <Link href="/matches" className="block rounded-2xl border border-lime/40 bg-lime/5 p-5 hover:border-lime">
            <h2 className="font-semibold">Analyse a real match, no clicking →</h2>
            <p className="mt-1 text-sm text-muted">
              World Cups, Euros, Messi&apos;s Barcelona and more: shot maps, xG race, passing networks and pressing maps from StatsBomb&apos;s free match data, with the YouTube highlights alongside.
            </p>
          </Link>
          <div className="rounded-2xl border border-line bg-panel/70 p-5">
            <h2 className="font-semibold">Watching a match on YouTube?</h2>
            <p className="mb-3 mt-1 text-sm text-muted">
              Tag goals, shots, cards and key moments with keyboard shortcuts while it plays, then get a timeline, counts and an export.
            </p>
            <YouTubeTagStart />
          </div>
        </div>
        <div aria-hidden className="relative hidden lg:block">
          <PitchIllustration />
        </div>
      </section>

      <RecentAnalyses />

      <section aria-labelledby="how" className="border-t border-line/70 py-12">
        <h2 id="how" className="mb-6 text-2xl font-semibold tracking-tight">How it works</h2>
        <ol className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map((s) => (
            <li key={s.n} className="rounded-2xl border border-line bg-panel/70 p-5">
              <span className="font-mono text-xs text-lime">{s.n}</span>
              <h3 className="mt-2 font-semibold">{s.t}</h3>
              <p className="mt-1 text-sm text-muted">{s.d}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="honest" className="grid gap-4 border-t border-line/70 py-12 md:grid-cols-2">
        <div className="rounded-2xl border border-line bg-panel/70 p-6">
          <h2 id="honest" className="text-lg font-semibold">What SportIQ measures</h2>
          <ul className="mt-3 space-y-2 text-sm">
            {MEASURED.map((m) => (
              <li key={m} className="flex gap-2"><span aria-hidden className="text-good">✓</span>{m}</li>
            ))}
          </ul>
        </div>
        <div className="rounded-2xl border border-line bg-panel/70 p-6">
          <h2 className="text-lg font-semibold">What highlights can&apos;t tell you</h2>
          <p className="mt-1 text-sm text-muted">Highlights are an incomplete sample, so these stay switched off rather than guessed.</p>
          <ul className="mt-3 flex flex-wrap gap-2 text-sm">
            {NOT_MEASURED.map((m) => (
              <li key={m} className="rounded-full border border-line px-3 py-1 text-muted line-through decoration-muted/60">{m}</li>
            ))}
          </ul>
        </div>
      </section>
    </div>
  );
}

function PitchIllustration() {
  const dots = [
    [120, 90, "#e94b4b"], [190, 170, "#e94b4b"], [250, 110, "#e94b4b"], [300, 220, "#e94b4b"], [160, 250, "#e94b4b"],
    [330, 140, "#3f8ef0"], [380, 200, "#3f8ef0"], [420, 100, "#3f8ef0"], [270, 280, "#3f8ef0"], [440, 260, "#3f8ef0"],
  ] as const;
  return (
    <svg viewBox="0 0 520 340" className="w-full drop-shadow-2xl">
      <defs>
        <radialGradient id="heat" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#c4f141" stopOpacity="0.55" />
          <stop offset="100%" stopColor="#c4f141" stopOpacity="0" />
        </radialGradient>
      </defs>
      <rect x="0" y="0" width="520" height="340" rx="18" fill="#0f2a1c" />
      {Array.from({ length: 8 }).map((_, i) => (
        <rect key={i} x={20 + i * 60} y="20" width="30" height="300" fill="#12321f" />
      ))}
      <g fill="none" stroke="#d8e6d8" strokeOpacity="0.55" strokeWidth="2">
        <rect x="20" y="20" width="480" height="300" />
        <line x1="260" y1="20" x2="260" y2="320" />
        <circle cx="260" cy="170" r="45" />
        <rect x="20" y="95" width="70" height="150" />
        <rect x="430" y="95" width="70" height="150" />
      </g>
      <ellipse cx="230" cy="170" rx="120" ry="80" fill="url(#heat)" />
      <path d="M120 90 C150 120 170 150 190 170" stroke="#e94b4b" strokeWidth="2" fill="none" strokeDasharray="4 4" />
      <path d="M420 100 C400 140 390 170 380 200" stroke="#3f8ef0" strokeWidth="2" fill="none" strokeDasharray="4 4" />
      {dots.map(([x, y, c], i) => (
        <g key={i}>
          <rect x={x - 9} y={y - 22} width="18" height="26" rx="3" fill="none" stroke={c} strokeWidth="2" />
          <circle cx={x} cy={y} r="3" fill={c} />
        </g>
      ))}
      <rect x="20" y="20" width="160" height="24" rx="6" fill="#070d1a" opacity="0.85" />
      <text x="30" y="36" fill="#c4f141" fontSize="11" fontFamily="monospace">shot_003 · 14 tracks</text>
    </svg>
  );
}
