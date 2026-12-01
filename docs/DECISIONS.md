# Decision log

Format: ID · date · decision · why · alternatives · revisit when.
Rules for this log (numbering, evidence) are in `CONTRIBUTING.md`. Decisions that quote numbers cite
`docs/evidence/<id>/`. Entries before D-024 predate that rule; the run quoted in D-016 is
included in `docs/evidence/d-024/release-4.6/`.

**D-001 · 2026-11-26 · OpenSim 4.6 from the official `opensim-org` conda channel.**
Latest release, with native `osx-arm64` builds for py311–313. Alternatives:
4.5.2 (older); building from source (slow, unnecessary); PyPI wheel (D-003).
Revisit when 4.6 shows a blocking bug on arm64.

**D-002 · Python 3.12.** MCP SDK v2 needs ≥ 3.11; OpenSim 4.6 ships 3.11–3.13;
3.12 is the middle, well-supported choice.

**D-003 · Do not depend on the PyPI `opensim` wheel (yet).** PyPI flags its
files with "inconsistent provenance". It would also make pip pull a second,
differently built OpenSim next to the conda one. Revisit after confirming the
wheel's provenance with the OpenSim team. It would simplify installation to
`pip`/`uv` only.

**D-004 · MCP Python SDK v2 (`mcp>=2.3,<3`), `MCPServer`, stdio.** v2 is the
current stable line; v1 is maintenance-only. Verified locally (2.3.0): tools
with `structured_output=True` return `structured_content`; `ToolError` becomes
`is_error=True`; Python and raw-fd stdout writes do not corrupt stdio.

**D-005 · Every OpenSim operation runs in a worker subprocess.** Crash and hang
isolation, timeouts, a CPU rlimit, and a per-call log. The CPU limit is set
inside the child, because `preexec_fn` is unsafe in the threaded MCP server.
Cost: a model reload per call. Revisit with measured latency and a
persistent-worker design.

**D-006 · First model: Rajagopal 2016 (pinned commit), not gait2392.** It is
documented in a peer-reviewed paper, distributed with OpenSim 4.5+, and its
patellar coupling exercises constraint handling (a deliberate stress test of
the moment-arm path). gait2392 (Delp 1990) is the classic comparison and a
candidate for experiment 2.

**D-007 · Experiment 1 keeps the proposed question and adds two conditions.**
Hip flexed 45° and ankle +15° turn "hip/ankle influence" into a measured
comparison. They also produce a falsifiable internal check: monoarticular knee
muscles (vasti, BFSH) must be invariant across them. Range 0–110° stays inside
the model's 0–120° and avoids the deep-flexion path issues Lai et al. (2017)
report.

**D-008 · Moment arms verified by finite difference on every run.** Upstream
headers don't document the sign or the definition. Rather than assume r = −dL/dq,
we measure agreement (tolerance 0.1 mm, justified in the spec) and list every
disagreement.

**D-009 · Pydantic v2 for the experiment schema.** It is already a dependency of
the MCP SDK; it gives strict validation (`extra="forbid"`), JSON Schema export
for agents, and readable error paths.

**D-010 · Test double for plumbing tests, clearly fenced.** `tests/fakes/opensim`
is analytic, identifies itself as `0.0-TEST-DOUBLE` in manifests, and
`record_baseline.py` refuses its runs. It exists because the agent could not run
OpenSim. Its tests prove our code, not OpenSim's numbers.

**D-011 · No regression baselines shipped.** Baselines must come from a real,
human-reviewed run (`scripts/record_baseline.py`). No numbers are typed by hand.

**D-012 · License: not chosen yet (open).** Recommendation: **Apache-2.0**. It
matches OpenSim core, includes a patent grant, and is common in scientific
infrastructure. Third-party model licenses are independent of it, because the
project does not redistribute models. Needs your decision. **Resolved: Apache-2.0 (D-023).**

**D-013 · No git init by the agent.** In the shared folder, file deletion is
disabled for the agent, and git needs to delete lock files. Run `git init`
yourself (README).

**D-013 superseded (2026-11-26).** On the native Mac (Claude Code), git works
normally; the repository was initialised by the engineering agent with the
user's request. `workspace/` stays git-ignored.

**D-014 · 2026-11-26 · `nodefaults` in `environment.yml`.** The user's
Anaconda `~/.condarc` lists `defaults`; without `nodefaults` the solver took
`matplotlib-base` from `repo.anaconda.com` and everything else from
conda-forge (verified by `conda env create --dry-run`). Mixed-channel binaries
are not reproducible. With `nodefaults` the solve is conda-forge +
opensim-org only (115 packages, `opensim 4.6 py312np24`).

**D-015 · 2026-11-26 · Assembly accuracy 1e-13 (OpenSim default 1e-9).**
`Model.assemble()` treats every free coordinate's requested value as a weighted
goal and stops at `assembly_accuracy`. On Rajagopal2016 (OpenSim 4.6,
osx-arm64), whenever the knee coupler had to be re-solved, unrelated
independent coordinates (elbows, pronation, the contralateral knee and the
swept knee itself) moved by up to 9.53e-6 rad. Effects in the first real run:
`posture_held` failed (tol 1e-6), the monoarticular invariance checks failed
(4.4e-7 m vs tol 1e-7 = 9.5e-6 rad x ~4.6 cm moment arm), and the FD check at
0 deg was contaminated. Measured drift vs accuracy (112 postures): 1e-9 →
9.5e-6, 1e-11 → 9.5e-7, 1e-12 → 3.0e-7, 1e-13 → 9.0e-8, 1e-14 → 2.6e-8 rad;
assembly time 17 → 33 ms at 1e-13. Ruled out: unclamping coordinates,
locking free coordinates during assembly, assembling twice (no change).
Chosen: 1e-13 (11x margin under the 1e-6 posture tolerance). The setting is
applied in memory in `load_model` (model files untouched), recorded in each
run manifest under `numerics.assembly_accuracy`, and reused by
`scripts/verify_direct_opensim.py`. No tolerance was changed.

**D-016 · 2026-11-26 · Finding F-001: moment-arm solver ≠ −dL/dq while a wrap
object is engaged. Reported, not tuned away.** After D-015, the only failing
check in the first real run is `moment_arm_fd_agreement` (86/2016 rows above
0.1 mm): gasmed_r 0–24 deg and gaslat_r 0–12 deg (up to 18 mm), bfsh_r
96–110 deg (up to 0.3 mm), grac_r at 0 deg; arm26 BRA 5–25 deg (up to
0.12 mm). Evidence that the FD is right about L(q): it is stable to 1e-6 m over
h = 1e-2..1e-5 rad, and our pipeline matches the raw OpenSim API to 1e-14 m.
Every disagreement occurs while the path wraps (gasmed_r: 6 current path
points = both cylinders engaged; agreement returns when only one is). Not every
wrap configuration disagrees. Cause inside OpenSim not established
(hypothesis: wrapped path not stationary w.r.t. tangent-point positions, so
the virtual-work identity does not hold). Consequence: in these ranges the two
OpenSim quantities differ; which one a study should use is a scientific
decision (reviewer + researcher). The two integration assertions that expected
agreement everywhere are now `xfail(strict=True)` with reason F-001, so a
change in OpenSim's behaviour is flagged; all other assertions are unchanged.
Revisit after review, or with a literature/forum source on OpenSim wrapping
and MomentArmSolver.

*D-017 to D-022 record research work (exploratory and Moco squat simulations, an investigation of
F-001) that is kept outside this repository until it has been reviewed.*

**D-023 · 2026-11-30 · Name `opensim-bio-mcp`, Apache-2.0, public repository.**
* **Name:** distribution, CLI and MCP server `opensim-bio-mcp`; import package `opensim_bio_mcp`;
  environment variables `OPENSIM_BIO_MCP_*`. Several projects named `opensim-mcp` target
  OpenSimulator, the virtual-world server; "bio" separates this one. The project is unofficial and
  not affiliated with or endorsed by Stanford University or the OpenSim project.
* **Frozen format identifiers:** `opensim-mcp/experiment/v1`, `opensim-mcp/run-manifest/v1` and
  `opensim-mcp/model-registry/v1` predate the rename and keep their prefix, because existing specs
  and run manifests carry them. A new format gets a new version, not a new prefix.
* **License:** Apache-2.0 (resolves D-012). Third-party models are fetched from pinned upstream
  URLs into the user's workspace and never redistributed; their licenses are independent.
* **History:** this repository starts from a curated first commit. The development history is kept
  privately because it mixes the package with unreviewed research material.

**D-024 · 2026-11-30 · F-001, two-wrap case: an OpenSim 4.6 defect, fixed upstream.**
* opensim-core [#4485](https://github.com/opensim-org/opensim-core/pull/4485) (merged 2026-11-16,
  not in a release yet) fixes stale `PathWrapPoint` locations for paths with two or more wrap objects.
* Checked with OpenSim `main` `8e2c950` (the official CI wheel, digest-verified) on the example
  experiment, same spec and model:
  * the gastrocnemius rows that failed `moment_arm_fd_agreement` on 4.6 (gasmed_r 0–24°, gaslat_r
    0–12°, up to 18 mm) all pass;
  * the check still fails on the single-wrap rows, unchanged: bfsh_r 96–110° (max 0.303 mm) and
    grac_r at 0° (max 0.119 mm); 1990/2016 samples within 0.1 mm;
  * gasmed_r musculotendon length changes by 6.24 mm at full extension.
  Evidence: `docs/evidence/d-024/` (both runs' results and checks with their recorded hashes, the
  standalone reproduction and its output on each build, and a script that recomputes these numbers).
* **Consequences:** this package stays on the 4.6 release until a release contains the fix. The
  strict F-001 xfails stay; they will then need re-scoping to the single-wrap cases.

**D-025 · 2026-11-30 · Muscle-path audit design approved (`docs/design/model-audit.md`).**
* A new allowlisted job and MCP tool `audit_model_paths` with its own spec format
  (`opensim-mcp/audit/v1`): an inventory plus four checks (moment arm vs −dL/dq, moment arms about
  uncrossed coordinates, wrap arc vs chord, path continuity), findings matched against a cited
  known-pattern table, and run directories with the usual provenance.
* Findings never fail the run; only the audit's own checks (model integrity, posture held, FD
  convergence) decide run status.
* Defaults: model default plus one flexed reference posture; all muscles; moment-arm tolerance
  1e-4 m; no 2-D biarticular grids in v1; known-pattern entries need a reproduction and a decision
  record.
* Gates: phase 1 library and CLI with golden cases against existing runs (OpenSim 4.6 and `main`);
  phase 2 review of tolerances and thresholds; phase 3 MCP exposure. Not exposed before phase 2.
* Alternatives: a new kind inside the experiment spec (rejected: different inputs and outputs, and
  existing specs are frozen); audit only as a CLI script (rejected: agents are a main user).

**D-026 · 2026-11-30 · Muscle-path audit, phase 1: implemented as library and CLI; golden cases pass;
two design revisions; not exposed through MCP.**
* **Implemented:** `src/opensim_bio_mcp/audit/` (spec `opensim-mcp/audit/v1`, inventory, sweeps,
  checks A1–A4, known-pattern table, runner), CLI `opensim-bio-mcp audit SPEC -w W [--validate-only]`,
  `scripts/verify_audit_direct.py` (independent recomputation with the raw OpenSim API), unit tests with
  the test double and real-OpenSim golden tests (`tests/integration/test_audit_real.py`), and four specs
  in `experiments/audit_*`. Flexed reference postures fixed for phase 1: Rajagopal models hip 45°,
  knee 60°, ankle 10°; arm26 shoulder 30°, elbow 90°.
* **Design revisions found by the golden cases** (recorded in the design document):
  * A1/A2 `inconclusive` now means "the finite-difference uncertainty u = |r_fd(h) − r_fd(h/10)| could
    explain the excess" (d − u ≤ tol). The first rule (u ≥ tol/10 ⇒ inconclusive) marked 1-cm
    gastrocnemius disagreements inconclusive where u was 0.5 mm.
  * A4 compares each step's residual with its own truncation-error estimate (from the second
    difference of −dL/dq). A fixed threshold flagged smooth curves on coarse grids.
  * A2 is evaluated during each coordinate's own sweep (same pair coverage, no extra assemblies).
* **Results** (evidence: `docs/evidence/d-026/`, recomputed by its `compare.py`):
  * Golden cases 1–2: on both OpenSim 4.6 and `main` 8e2c950, the audit flags exactly the knee
    experiment's failing rows (86 and 26 of 2016), with solver moment arms equal to 4.5e-15 m.
  * Golden case 3: gasmed_r has a solver moment arm about hip_flexion_r up to 0.468 mm while −dL/dq
    is below tolerance (4.6, labelled `two_engaged_wraps_getlength`); absent on `main`.
  * Negative control: the 38 muscles without wrap objects have no findings in either Rajagopal model,
    on either build.
  * Independent cross-checks pass on all eight runs (tolerance 1e-7 m).
  * Cost: 0.025–0.029 s per posture evaluation for the Rajagopal models (12 or 80 muscles), 0.0001 s
    for arm26; the 2,050-evaluation lower-limb audits take 51–53 s of sweep time on the reference Mac.
* **Findings not seen before** (numerical self-consistency only; no cause established):
  * Single-wrap disagreements about the hip, unchanged by the #4485 fix and identical in both
    Rajagopal models: glmax1_r up to 4.028 mm (hip rotation), glmax2_r 1.591 mm, the six adductors
    0.313–0.773 mm, iliacus_r 0.452 mm, psoas_r 0.447 mm. bfsh_r reaches 0.456 mm at 96–120° in
    Rajagopal2016 (0.338 mm at 108.5–140° in RajagopalLaiUhlrich2023).
  * arm26 TRIlong (three wrap objects): up to 13.617 mm about shoulder elevation on 4.6 and still
    7.075 mm on `main`, so #4485 explains only part of it. On 4.6 the flexed-posture finding meets
    every condition of `two_engaged_wraps_getlength` and is labelled with it, although part of the
    disagreement persists after the fix: **a label can over-attribute when a muscle has more than one
    problem.** This goes to the phase 2 review.
  * RajagopalLaiUhlrich2023 on 4.6: the two-wrap gastrocnemius range is wider than in Rajagopal2016
    (gasmed_r 0–59.5° in the flexed posture, 16.819 mm).
* **Gate:** phase 2 (researcher review of tolerances, the A4 rule, the spanned-coordinate rule and these
  audits; gait2392 as fourth model) before any MCP exposure. Open review items: the over-attribution
  case above; A3 records findings for muscles that do not span the swept coordinate (e.g. left
  gastrocnemii during right-side sweeps), which repeats the same wrap state per sweep.

**D-027 · 2026-12-01 · Muscle-path audit, phase-2 review; gait2392 added; next milestone is a video from
a real, reproducible muscle-driven simulation.**
* **Review:** `docs/design/model-audit-review.md` (mathematics, evidence, alternatives, limitations for
  each methodological choice). Evidence: `docs/evidence/d-027/` (36 runs on OpenSim 4.6 and `main`
  8e2c950, all `succeeded`, all independent cross-checks `pass`; `compare.py` recomputes every number).
* **Changes made, pending the researcher's sign-off:**
  * A1/A2 v2: default second FD step 2h instead of h/10 (with h/10 the uncertainty estimate on clean
    muscles reached 1.13e-4 m from assembly noise; with 2h 6.3e-6 m; flagged rows identical); new class
    `discontinuity_in_stencil` from the step ratio (r_fd(h) − r_s)/(r_fd(2h) − r_s) ≈ 2.
  * A3 v2: findings only for muscles that span the swept coordinate.
  * A4 v2: the solver view must flag a step, corroborated by the FD view or by the step ratio; the
    first variant (both views) missed conditional-point jumps and was corrected before these runs.
  * Inventory rule v2: coordinates of moving and conditional path points are spanned.
  * Known patterns v2: label only in the validated configuration (two engaged WrapCylinders); field
    `attribution: conditions_met`. arm26 TRIlong is no longer labelled.
  * Grid values within 1e-6 of a stored range limit are clipped to it, with a warning.
* **Kept:** h = 1e-3 rad; tolerances 1e-4 m (A1/A2, as a stated reporting convention), 1e-6 m (A3),
  1e-5 m (A4), with the margins and limits documented in the review.
* **gait2392** pinned (opensim-models d9b05d4, `gait2392_thelen2003muscle.osim`, git blob ffea70cc; CC BY 3.0
  per the file, not yet reviewed) and audited: no A1/A2 finding; conditional points give length jumps
  of up to 0.57 mm at their switching angles.
* **Research opportunities** (section 7 of the review) are documented and deliberately not investigated.
* **Direction (researcher, 2026-11-30):** after the audit is reviewed and exposed through MCP, prioritise
  Moco integration and the OpenSim-to-Blender pipeline; the next major milestone is a high-quality video
  generated entirely from a real, reproducible muscle-driven simulation (ROADMAP). Proposed input:
  opensim-core `example3DWalking` (measured walking data, scaled 80-muscle model), to be confirmed.
