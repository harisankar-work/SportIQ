// The StatsBomb Public Data User Agreement asks that published analysis carries
// the StatsBomb logo. Add the logo from statsbomb.com/media-pack as
// public/statsbomb-logo.png before sharing screenshots; until then we credit in text.
export function Attribution({ compact = false }: { compact?: boolean }) {
  return (
    <p className={`text-xs text-muted ${compact ? "" : "rounded-lg border border-line bg-panel/60 px-3 py-2"}`}>
      Data: <a href="https://github.com/statsbomb/open-data" target="_blank" rel="noreferrer" className="font-semibold text-text underline">StatsBomb open data</a>
      {" "}(free for analysis and research, not for redistribution or commercial use). Fetched from StatsBomb each time; SportIQ does not store it.
      {!compact && " xG values are StatsBomb's model, not SportIQ's."}
    </p>
  );
}
