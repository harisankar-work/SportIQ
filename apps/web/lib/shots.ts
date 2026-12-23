// Reviewing and correcting shots by hand (PRODUCT_SPEC Amendment 15). Pure functions; tested in tests/shots.test.ts.
// SportIQ types a shot by how much of the picture is grass. The user can change a shot's type, leave it out,
// or use it anyway; a new analysis applies that and keeps SportIQ's own decision next to theirs.

export type ShotType = "wide" | "medium_or_unknown" | "close_up_or_non_pitch";

export const SHOT_TYPES: ShotType[] = ["wide", "medium_or_unknown", "close_up_or_non_pitch"];

export const SHOT_TYPE_LABEL: Record<ShotType, string> = {
  wide: "Wide pitch view",
  medium_or_unknown: "Medium / unclear view",
  close_up_or_non_pitch: "Close-up or non-pitch",
};

/** What the user wants for one shot. */
export interface ShotChoice {
  type: ShotType;
  use: boolean;
}

/** One entry of the API's `config.shot_corrections`. */
export interface ShotCorrection {
  start_seconds: number;
  end_seconds: number;
  shot_type?: ShotType;
  use?: boolean;
}

export interface ShotLike {
  shot_id: string;
  start_seconds: number;
  end_seconds: number;
  shot_type: ShotType;
  quality: string;
  flags: string[];
  mean_pitch_green_ratio?: number;
  automatic?: { shot_type: ShotType; quality: string };
  user_correction?: { shot_type: ShotType | null; use: boolean | null } | null;
}

/** Whether shots of this type are used unless the user says otherwise (the pipeline's rule). */
export const usedByDefault = (type: ShotType): boolean => type !== "close_up_or_non_pitch";

/** SportIQ's own decision about a shot. Analyses from before Amendment 15 only have that one. */
export function automaticChoice(s: ShotLike): ShotChoice {
  const type = s.automatic?.shot_type ?? s.shot_type;
  return { type, use: usedByDefault(type) };
}

/** What this analysis did with a shot, the user's corrections included. */
export function currentChoice(s: ShotLike): ShotChoice {
  return { type: s.shot_type, use: s.quality !== "unusable" };
}

export const sameChoice = (a: ShotChoice, b: ShotChoice): boolean => a.type === b.type && a.use === b.use;

/** Choosing a type also sets "use" to what that type normally gets, as the pipeline would. */
export const withType = (type: ShotType): ShotChoice => ({ type, use: usedByDefault(type) });

/** Why SportIQ typed a shot the way it did. The limits are the pipeline's (ShotConfig in shot_detection.py). */
export function automaticReason(s: ShotLike): string {
  const { type } = automaticChoice(s);
  const seen = s.mean_pitch_green_ratio == null ? "" : `About ${Math.round(s.mean_pitch_green_ratio * 100)}% of the picture is grass-coloured. `;
  if (type === "wide") return `${seen}At 40% or more, SportIQ treats a shot as a wide pitch view and uses it.`;
  if (type === "medium_or_unknown") return `${seen}Between 15% and 40%, SportIQ uses a shot but doesn't count it as good coverage.`;
  return `${seen}Under 15%, SportIQ treats a shot as a close-up or a view off the pitch and skips it.`;
}

/** What the user changed about a shot in this analysis, in words, or null when nothing was. */
export function correctionText(s: ShotLike): string | null {
  const c = s.user_correction;
  if (!c) return null;
  const parts: string[] = [];
  if (c.shot_type) parts.push(`type was “${SHOT_TYPE_LABEL[automaticChoice(s).type]}”`);
  if (c.use != null) parts.push(c.use ? "used anyway" : "left out");
  return `Changed by you: ${parts.join(", ")}`;
}

/** The corrections to send: only where a choice differs from SportIQ's own decision. */
export function toCorrections(shots: ShotLike[], choices: Record<string, ShotChoice>): ShotCorrection[] {
  const out: ShotCorrection[] = [];
  for (const s of shots) {
    const choice = choices[s.shot_id] ?? currentChoice(s);
    const auto = automaticChoice(s);
    const c: ShotCorrection = { start_seconds: s.start_seconds, end_seconds: s.end_seconds };
    if (choice.type !== auto.type) c.shot_type = choice.type;
    if (choice.use !== usedByDefault(choice.type)) c.use = choice.use;
    if (c.shot_type !== undefined || c.use !== undefined) out.push(c);
  }
  return out;
}

/** Shots whose choice differs from what this analysis did: what a new analysis would change. */
export function changedShots<T extends ShotLike>(shots: T[], choices: Record<string, ShotChoice>): T[] {
  return shots.filter((s) => choices[s.shot_id] && !sameChoice(choices[s.shot_id], currentChoice(s)));
}

/** A new analysis needs a change, and at least one shot left to analyse. */
export function canRerun(shots: ShotLike[], choices: Record<string, ShotChoice>): { ok: true } | { ok: false; reason: string } {
  if (changedShots(shots, choices).length === 0) return { ok: false, reason: "Change a shot to re-run the analysis." };
  if (!shots.some((s) => (choices[s.shot_id] ?? currentChoice(s)).use)) return { ok: false, reason: "Keep at least one shot in the analysis." };
  return { ok: true };
}

/** Config for the new analysis: the previous one, picked kits and calibrations included, with these corrections. */
export function withShotCorrections(previous: Record<string, unknown>, corrections: ShotCorrection[]): Record<string, unknown> {
  const next: Record<string, unknown> = { ...previous };
  if (corrections.length === 0) delete next.shot_corrections;
  else next.shot_corrections = corrections;
  return next;
}
