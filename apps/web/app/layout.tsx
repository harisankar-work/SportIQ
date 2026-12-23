import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "SportIQ: see the game behind the highlights",
  description:
    "Turn football footage into player movement maps, visual breakdowns and honest, coverage-aware match insights. Open-source OpenCV pipeline.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col font-sans">
        <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:bg-lime focus:text-ink focus:px-3 focus:py-2 rounded">
          Skip to content
        </a>
        <header className="no-print border-b border-line/70 bg-ink/40 backdrop-blur">
          <nav className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-y-2 px-4 py-3" aria-label="Main">
            <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
              <span aria-hidden className="grid h-7 w-7 place-items-center rounded-md bg-lime text-ink text-sm font-black">IQ</span>
              <span>
                Sport<span className="text-lime">IQ</span>
              </span>
            </Link>
            {/* On phones the links take their own line; the logo already leads home. */}
            <div className="flex w-full items-center justify-between gap-1 whitespace-nowrap text-xs sm:w-auto sm:text-sm">
              <Link href="/" className="hidden rounded-md px-3 py-2 text-muted sm:block hover:text-text">Home</Link>
              <Link href="/matches" className="rounded-md px-2 sm:px-3 py-2 text-muted hover:text-text">Real matches</Link>
              <Link href="/tag" className="rounded-md px-2 sm:px-3 py-2 text-muted hover:text-text">Tag a match</Link>
              <Link href="/analyse" className="rounded-md bg-lime px-2 py-2 font-medium text-ink hover:bg-lime-dim sm:px-3">Analyse a video</Link>
            </div>
          </nav>
        </header>
        <main id="main" className="flex-1">{children}</main>
        <footer className="no-print border-t border-line/70 text-xs text-muted">
          <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-6 sm:flex-row sm:justify-between">
            <p>Only analyse footage you have the right to process. YouTube links are for watching and manual tagging only; they are never downloaded or analysed.</p>
            <p>
              No face recognition. Track IDs are shot-local, not player identities. ·{" "}
              <a className="underline hover:text-text" href="https://www.youtube.com/t/terms" target="_blank" rel="noreferrer">YouTube Terms</a> ·{" "}
              <a className="underline hover:text-text" href="https://policies.google.com/privacy" target="_blank" rel="noreferrer">Google Privacy Policy</a>
            </p>
          </div>
        </footer>
      </body>
    </html>
  );
}
