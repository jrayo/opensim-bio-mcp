# Evidence for D-026: muscle-path audit, phase 1

Every number quoted in `docs/DECISIONS.md` D-026 can be recomputed from this folder with
`python compare.py` (output in `comparison_output.txt`). No OpenSim is needed for that.

## Runs

Four audit specs (`spec_*.json`, identical to `experiments/audit_*/spec.json`), each run on two OpenSim
builds with the same package code:

| Folder | OpenSim |
|---|---|
| `release-4.6/` | `4.6-2026-04-01-ba89560bc`, conda `opensim-org::opensim 4.6` |
| `main-8e2c950/` | `4.6-2026-11-30-8e2c950`, the opensim-core CI wheel described in `../d-024/README.md` |

| Spec | Model | Coordinates | Reference postures | Muscles |
|---|---|---|---|---|
| `rajagopal2016-knee-golden` | Rajagopal2016 | knee 0–110° (56 samples) | the knee experiment's three conditions | the experiment's 12 |
| `rajagopal2016-lower-limb-r` | Rajagopal2016 | right hip (3), knee, ankle; 41 samples over each range | default; flexed (hip 45°, knee 60°, ankle 10°) | all 80 |
| `rajagopallaiuhlrich2023-lower-limb-r` | RajagopalLaiUhlrich2023 | as above | as above | all 80 |
| `arm26` | arm26 | shoulder elevation, elbow flexion; 41 samples | default; flexed (shoulder 30°, elbow 90°) | all 6 |

Each run folder holds the run's own `summary.json`, `findings.jsonl`, `verification.json` and
`inventory.json` (and, for the golden spec, `samples.csv`), a `provenance.json` extract of its manifest
(local interpreter path removed) with the sha256 the manifest records for each of those files, and
`cross_check.json`: the output of `scripts/verify_audit_direct.py`, which recomputes every flagged row
and every 10th sample with the raw OpenSim API, without this package's code.

## What this shows and does not show

* The audit reproduces the knee experiment's check exactly on both builds (golden cases 1 and 2), finds
  the uncrossed-coordinate moment arm of gasmed_r (golden case 3), raises nothing for the 38 muscles
  without wrap objects (negative control), and reports what OpenSim computes (cross-checks).
* It is numerical self-consistency only, for these models and builds, on macOS arm64. Nothing here
  concerns biomechanical validity, and "unexplained" findings have no established cause.
* These are numbers computed by OpenSim from the pinned models; the model files are not included.
