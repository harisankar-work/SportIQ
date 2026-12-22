import { YouTubeTagStart } from "@/components/YouTubeTagStart";

const STEPS = [
  { t: "Paste a match link", d: "The video plays in YouTube's official player, inside SportIQ." },
  { t: "Tag as you watch", d: "Press G for a goal, S for a shot, Y for a yellow card and more. A and B switch sides; type a shirt number first if you like." },
  { t: "Review and export", d: "Jump to any moment from the timeline, fix tags, see the counts, and export CSV or JSON." },
];

export default function TagStartPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-8 px-4 py-12">
      <div className="space-y-3">
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-lime">Manual match tagging</p>
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">Log a YouTube match as you watch it.</h1>
        <p className="text-muted">
          Automatic analysis needs a video file you have the right to process. For matches you can only watch on YouTube, tag the key moments yourself and SportIQ turns them into a timeline and counts.
        </p>
      </div>
      <YouTubeTagStart />
      <ol className="grid gap-3 sm:grid-cols-3">
        {STEPS.map((s, i) => (
          <li key={s.t} className="rounded-2xl border border-line bg-panel/70 p-4">
            <span className="font-mono text-xs text-lime">0{i + 1}</span>
            <h2 className="mt-1 font-semibold">{s.t}</h2>
            <p className="mt-1 text-sm text-muted">{s.d}</p>
          </li>
        ))}
      </ol>
      <p className="text-xs text-muted">
        Tags are your own observations, not measured statistics. They stay in this browser (local storage) until you export or delete them.
        Some videos can&apos;t be tagged because their owners turn off embedded playback.
      </p>
    </div>
  );
}
