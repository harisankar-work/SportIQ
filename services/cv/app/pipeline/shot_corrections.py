"""Shot corrections made by the user (Amendment 15).

The segmenter decides a shot's type from how much of the picture is grass, and that decides whether the shot is
used. A user who has watched the shot can change its type, leave it out, or use it when the rules would not.
Corrections are matched to shots by their time span, never by shot ID, and the automatic decision is always kept
next to the corrected one, so a person's decision is never shown as SportIQ's.
"""

from __future__ import annotations

from dataclasses import dataclass

from .shot_detection import Shot, ShotSegmenter, quality_for

MIN_SPAN_OVERLAP = 0.5  # intersection over union of the corrected span and the detected shot


@dataclass
class ShotDecision:
    shot_type: str
    quality: str
    flags: list[str]
    auto_shot_type: str
    auto_quality: str
    changed_type: bool = False  # the user's type differs from the automatic one
    use: bool | None = None  # the user's choice, only where the rules for the shot's type say otherwise

    @property
    def left_out(self) -> bool:
        return self.use is False

    @property
    def corrected(self) -> bool:
        return self.changed_type or self.use is not None

    def correction_row(self) -> dict | None:
        """What the user changed, for the results; None when the shot is as SportIQ decided it."""
        if not self.corrected:
            return None
        return {"shot_type": self.shot_type if self.changed_type else None, "use": self.use}


def _overlap(shot: Shot, c: dict) -> float:
    a, b = float(c["start_seconds"]), float(c["end_seconds"])
    inter = min(shot.end_seconds, b) - max(shot.start_seconds, a)
    union = max(shot.end_seconds, b) - min(shot.start_seconds, a)
    return inter / union if inter > 0 and union > 0 else 0.0


def match_corrections(shots: list[Shot], corrections: list[dict]) -> tuple[dict[str, dict], list[dict]]:
    """(shot_id -> correction, corrections that fit no detected shot). A later correction of a shot wins."""
    matched: dict[str, dict] = {}
    unmatched: list[dict] = []
    for c in corrections:
        best = max(shots, key=lambda s: _overlap(s, c), default=None)
        if best is None or _overlap(best, c) < MIN_SPAN_OVERLAP:
            unmatched.append(c)
        else:
            matched[best.shot_id] = c
    return matched, unmatched


def decide_shots(segmenter: ShotSegmenter, shots: list[Shot],
                 corrections: list[dict]) -> tuple[dict[str, ShotDecision], list[dict]]:
    """Type and quality of every shot after the user's corrections, and the corrections that fit no shot."""
    matched, unmatched = match_corrections(shots, corrections)
    out: dict[str, ShotDecision] = {}
    for s in shots:
        auto_type, auto_quality, flags = segmenter.classify(s)
        c = matched.get(s.shot_id) or {}
        shot_type = c.get("shot_type") or auto_type
        quality = quality_for(shot_type, flags)
        use = c.get("use")
        if use is not None and use == (quality != "unusable"):
            use = None  # the rules already say so: nothing was changed
        if use is False:
            quality = "unusable"
        elif use is True:
            quality = "limited"  # used on the user's word; never counted as good coverage
        out[s.shot_id] = ShotDecision(shot_type, quality, flags, auto_type, auto_quality,
                                      changed_type=shot_type != auto_type, use=use)
    return out, unmatched
