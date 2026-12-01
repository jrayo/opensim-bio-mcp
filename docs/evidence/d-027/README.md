# Evidence for D-027: phase-2 review of the muscle-path audit

Every number in `docs/design/model-audit-review.md` and D-027 is printed by `python compare.py`
(saved as `comparison_output.txt`; section numbers in the review refer to it). No OpenSim is needed.

## Contents

* `specs/`: the review-only audit specs (second-step comparison `fd01x`/`fd2x`; grid refinement
  `refine_*_x4`/`_x16`). The base audits use the specs in `experiments/audit_*`.
* `runs/<build>/<run>/`: for each of the 36 runs, the run's own `summary.json`, `findings.jsonl`,
  `verification.json`, `inventory.json`, the CSV outputs gzip-compressed (`samples.csv.gz`,
  `wrap_state.csv.gz`, `continuity.csv.gz`), `provenance.json` (manifest extract: versions, model hashes,
  source commit, cost, and the sha256 the manifest records for each file; local paths removed) and
  `cross_check.json` (output of `scripts/verify_audit_direct.py`, an independent recomputation with the
  raw OpenSim API).
* Builds: `release-4.6` = OpenSim `4.6-2026-04-01-ba89560bc` (conda); `main-8e2c950` = OpenSim
  `4.6-2026-11-30-8e2c950` (opensim-core CI wheel, see `../d-024/README.md`).

`compare.py` section 0 checks every copied file against the hash its manifest recorded (the hash is of
the uncompressed file). Runs were made with the package's development checkout; `provenance.json` gives
the commit and dirty flag (dirty = the review's uncommitted changes, committed together with this folder).

## What this shows and does not show

Numerical self-consistency of OpenSim's own muscle-path quantities, for four models on two builds, on
macOS arm64. Nothing here concerns biomechanical validity, and unexplained findings have no established
cause.
