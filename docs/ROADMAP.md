# Roadmap

Nothing here is promised; items move as reviews finish.

## Now

* Review of the first real run (knee-flexion muscle geometry).
* When an OpenSim release includes opensim-core #4485 (D-024): move `environment.yml` to it and
  re-scope the F-001 xfails to the single-wrap cases.
* Single-wrap F-001 cases and other unexplained audit findings: documented as research opportunities
  (`docs/design/model-audit-review.md` section 7), not under investigation.
* Literature comparison of knee moment arms against the published model papers.
* First reviewed regression baseline (`scripts/record_baseline.py`).
* CI for the real-OpenSim tests (conda job).

## Next: muscle-path audit (D-025, `docs/design/model-audit.md`)

1. ~~Phase 1: library and CLI, golden cases, negative control, cross-check, cost.~~ Done 2026-11-30 (D-026).
2. Phase 2 review: ~~analysis of tolerances, continuity rule, spanned coordinates, pattern
   over-attribution; gait2392 added and audited.~~ Done 2026-11-30, `docs/design/model-audit-review.md`
   (D-027). **Researcher sign-off pending** on the changes it made and the decisions it lists.
3. Phase 3, after sign-off: MCP tool `audit_model_paths`, docs, reviewed baseline audits of the registry
   models.

## Next major milestone: a video from a real, reproducible muscle-driven simulation (D-027)

Goal: an anatomical video in which every frame comes from a muscle-driven OpenSim Moco solution of
measured human motion, produced end to end through this package, rerunnable from specs, with the
model audited first and every check reported.

Proposed input (to be confirmed with the researcher): the 3D walking example distributed with
opensim-core (`OpenSim/Examples/Moco/example3DWalking`: a scaled 80-muscle Rajagopal-derived model,
inverse-kinematics coordinates, ground reaction forces and EMG from the Rajagopal et al. 2016
distribution). The repository is Apache-2.0; the data originate from the SimTK full_body project,
whose licence text is still open (FEASIBILITY §6).

1. **Data and model pinning.** Pinned opensim-core commit, hashes for every file, licence notes;
   dataset entries in the registry (experiment spec v2 with hashed datasets).
2. **Model audit first.** `audit_model_paths` on the walking model; findings recorded in the
   simulation run, with the known OpenSim 4.6 two-wrap defect handled explicitly (report which moment
   arm the dynamics uses).
3. **Moco jobs.** `moco_inverse` as an asynchronous worker job with budget, timeout and progress;
   reproduces OpenSim's `exampleMocoInverse` setup before any change. Checks reported per run:
   convergence, residual and reserve magnitudes, dynamic consistency against inverse dynamics,
   mesh-refinement sensitivity, activations vs normalised EMG (qualitative only).
4. **Visualization export.** Per-frame body transforms, muscle path points and activations from the
   solution; pinned geometry meshes with licences; a known-pose test of frame conventions (OpenSim Y-up
   vs Blender Z-up) before any rendering.
5. **Blender rendering pipeline.** A versioned render spec; recorded Blender version and settings;
   deterministic output; provenance caption in the video (model, data, run id); checks that frame count
   and timing match the solution and that exported transforms round-trip.
6. **Review.** Researcher review of the simulation and the video before it is shown as a result.

Then: MocoTrack with foot-ground contact (GRFs become outputs), predictive simulation.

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

* PyPI release and MCP registry listing.

## Open questions

* License of each third-party model, and what derived outputs may be redistributed.
* Whether `run_experiment` should require explicit approval above a smaller budget than the current
  50 000-assembly cap.
* Whether to use the PyPI `opensim` wheel once its provenance is confirmed (pure `uv` install).
