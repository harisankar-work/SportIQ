# Annotations

Held-out labels for evaluation go here, split **by match/video source**, never by random frames of one clip.
The synthetic clip's ground truth is generated alongside it (`*.groundtruth.json`) and is not committed.

`<name>.marks.json` files come from `scripts/accuracy_test.py`: one click per person on the pitch, made by a person,
with each frame's time and checksum. They hold no pictures; the frames stay in the git-ignored `data/accuracy/`.
`<name>.follow.json` files come from `scripts/tracking_test.py`: one person followed through five seconds, one click a second.

Marks must be made by a person and never by a detector or a coding agent. See docs/EVALUATION.md.
