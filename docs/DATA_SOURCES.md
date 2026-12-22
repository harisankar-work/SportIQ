# Data source register

Rule: nothing is downloaded, used or redistributed until its current terms have been read and recorded here.

| Source | URL | Retrieved | Licence / terms | Permitted use | Used in repo? |
|---|---|---|---|---|---|
| SportIQ synthetic clip | `services/cv/app/demo/synthetic.py` | generated on demand | Project-generated; no third-party content | Demo, tests, regression evaluation | ✅ Yes (generated, not committed) |
| SoccerNet (tracking, camera shots, calibration tasks) | https://www.soccer-net.org/ | not retrieved | Per-task terms and NDA-style agreements; check before download | Research evaluation, if terms allow | ❌ No |
| Metrica Sports sample data | https://github.com/metrica-sports/sample-data | not retrieved | Check the repository licence and which files are included | Validating pitch-coordinate visualisation | ❌ No |
| Roboflow Universe football datasets | https://universe.roboflow.com/ | not retrieved | Varies per dataset; check each one and its annotation quality | Detector training or evaluation | ❌ No |
| StatsBomb Open Data | https://github.com/statsbomb/open-data | fetched by the browser at runtime (agreement read 22 Dec 2026, version of 8 Sep 2023) | StatsBomb Public Data User Agreement: analysis and research allowed; no editing, distributing, reproducing or providing the data to third parties (1.2.1); no commercial use (1.2.2); published analysis must carry the StatsBomb logo (1.4); users are asked to register at statsbomb.com/resource-centre | Match explorer (`/matches`): shot maps, xG race, passing networks, defensive-action maps. Not video labels. | ❌ Never committed or stored: fetched from StatsBomb's GitHub on each visit; tests use hand-made events only |
| Wikimedia Commons real-footage spot-check clips (3) | [Qatar–Ecuador 2022 goal](https://commons.wikimedia.org/wiki/File:2022_FIFA_World_Cup%27s_first_goal_by_Enner_Valencia_of_Ecuador_against_Qatar.webm) · [Real Madrid–Juventus 2013 clips](https://commons.wikimedia.org/wiki/Category:Real_Madrid_v_Juventus_FC,_23_October_2013) · ["Thank you, Cristiano Ronaldo"](https://commons.wikimedia.org/wiki/File:THANK_YOU,_CRISTIANO_RONALDO_-_Real_Madrid_Official_Video.webm) | 22 Dec 2026 | CC BY 4.0 (Mehr News Agency) · CC BY-SA 3.0 (LauraHale, own work) · CC BY 3.0 (Real Madrid C.F., YouTube CC BY release); licences checked on each file page, two marked as reviewed by Commons | Hand spot check of the pipeline on real footage (docs/EVALUATION.md). Credit the authors if anything derived is published; CC BY-SA derivatives must keep that licence | ❌ Never committed: kept locally, outside the repository |

When adding a source, record the URL, retrieval date, licence or terms, permitted use, fields, known limitations, and how the split by match was made.
