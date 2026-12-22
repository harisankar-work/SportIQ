# Data source register

Rule: nothing is downloaded, used or redistributed until its current terms have been read and recorded here.

| Source | URL | Retrieved | Licence / terms | Permitted use | Used in repo? |
|---|---|---|---|---|---|
| SportIQ synthetic clip | `services/cv/app/demo/synthetic.py` | generated on demand | Project-generated; no third-party content | Demo, tests, regression evaluation | ✅ Yes (generated, not committed) |
| SoccerNet (tracking, camera shots, calibration tasks) | https://www.soccer-net.org/ | not retrieved | Per-task terms and NDA-style agreements; check before download | Research evaluation, if terms allow | ❌ No |
| Metrica Sports sample data | https://github.com/metrica-sports/sample-data | not retrieved | Check the repository licence and which files are included | Validating pitch-coordinate visualisation | ❌ No |
| Roboflow Universe football datasets | https://universe.roboflow.com/ | not retrieved | Varies per dataset; check each one and its annotation quality | Detector training or evaluation | ❌ No |
| StatsBomb Open Data | https://github.com/statsbomb/open-data | not retrieved | StatsBomb public data user agreement | Event-data visualisation only. Not video labels. | ❌ No |

When adding a source, record the URL, retrieval date, licence or terms, permitted use, fields, known limitations, and how the split by match was made.
