"use client";

import { useId, useState, type ReactNode } from "react";
import type { Quality } from "@/lib/api";

const QUALITY_STYLE: Record<string, { label: string; cls: string; dot: string }> = {
  good: { label: "Good coverage", cls: "text-good border-good/40 bg-good/10", dot: "bg-good" },
  limited: { label: "Limited coverage", cls: "text-limited border-limited/40 bg-limited/10", dot: "bg-limited" },
  unavailable: { label: "Unavailable", cls: "text-unavail border-unavail/40 bg-unavail/10", dot: "bg-unavail" },
  unusable: { label: "Excluded", cls: "text-unavail border-unavail/40 bg-unavail/10", dot: "bg-unavail" },
};

export function QualityBadge({ quality }: { quality: Quality | string | undefined }) {
  const q = QUALITY_STYLE[quality ?? "unavailable"] ?? QUALITY_STYLE.unavailable;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${q.cls}`}>
      <span aria-hidden className={`h-1.5 w-1.5 rounded-full ${q.dot}`} />
      {q.label}
    </span>
  );
}

export function InfoTip({ text, label = "How is this calculated?" }: { text: string; label?: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <span className="relative inline-block">
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
        onBlur={() => setOpen(false)}
        className="no-print grid h-6 w-6 place-items-center rounded-full border border-line text-[11px] text-muted hover:text-text"
      >
        ?
      </button>
      <span
        id={id}
        role="tooltip"
        className={`${open ? "block" : "hidden"} absolute right-0 top-6 z-20 w-64 rounded-lg border border-line bg-ink p-3 text-xs font-normal leading-relaxed text-muted shadow-xl`}
      >
        {text}
      </span>
    </span>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`print-plain rounded-2xl border border-line bg-panel/80 p-5 ${className}`}>{children}</section>;
}

export function SectionTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
      <h2 className="text-base font-semibold tracking-tight">{children}</h2>
      {aside}
    </div>
  );
}

export function Spinner() {
  return <span aria-hidden className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-lime border-t-transparent" />;
}

export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-danger">
      {children}
    </p>
  );
}
