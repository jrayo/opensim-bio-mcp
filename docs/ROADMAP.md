# Roadmap

Nothing here is promised; items move as reviews finish.

## Now

* Review of the first real run (knee-flexion muscle geometry).
* When an OpenSim release includes opensim-core #4485 (D-024): move `environment.yml` to it and
  re-scope the F-001 xfails to the single-wrap cases.
* Single-wrap F-001 cases: find the mechanism.
* Literature comparison of knee moment arms against the published model papers.
* First reviewed regression baseline (`scripts/record_baseline.py`).
* CI for the real-OpenSim tests (conda job).

## Next: muscle-path audit (D-025, `docs/design/model-audit.md`)

1. ~~Phase 1: library and CLI (`opensim-bio-mcp audit`), golden cases, negative control, independent
   cross-check, measured cost.~~ Done 2026-11-30 (D-026).
2. **Phase 2 (researcher):** review tolerances, the A4 rule, the spanned-coordinate rule, the known-pattern
   over-attribution case (arm26 TRIlong) and the phase-1 audits; add gait2392 (pinned) and audit it.
3. Phase 3: MCP tool `audit_model_paths`, docs, reviewed baseline audits of the registry models.

## Then: second model and model comparison

* Experiment kind `model_comparison`: the same sweep on several models, aligned by an explicit,
  reviewed anatomical muscle mapping (never name heuristics).
* Persistent worker with a model cache, if latency measurements justify it.

## Then: kinematics pipeline (IK/ID)

* Pinned example data with checked licenses.
* Tools `run_inverse_kinematics` and `run_inverse_dynamics` (worker jobs with timeouts). Marker
  errors and residuals are reported, never thresholded silently.
* Experiment spec v2 with hashed datasets as inputs.

## Later

* Moco jobs (inverse and predictive), as asynchronous jobs, after validation against published
  benchmarks.
* Visualization: per-frame body transforms for external renderers.
* PyPI release and MCP registry listing.

## Open questions

* License of each third-party model, and what derived outputs may be redistributed.
* Whether `run_experiment` should require explicit approval above a smaller budget than the current
  50 000-assembly cap.
* Whether to use the PyPI `opensim` wheel once its provenance is confirmed (pure `uv` install).
