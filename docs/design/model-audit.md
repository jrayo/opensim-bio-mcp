# Design: muscle-path audit (`audit_model_paths`)

Status: **approved 2026-11-30 (D-025); phase 1 done (D-026); phase 2 review done (D-027,
`docs/design/model-audit-review.md`), researcher sign-off pending.** Check versions after the review: A1/A2 v2
(second FD step 2h, step-ratio class `discontinuity_in_stencil`), A3 v2 (only muscles spanning the swept
coordinate), A4 v2 (solver view corroborated by FD view or step ratio), inventory rule v2 (moving and
conditional point coordinates), known patterns v2 (validated configuration). The review document supersedes
the method details below where they differ.
The defaults chosen for the open questions are in section 11.

## 1. Purpose

Before anyone uses a model's muscle lengths or moment arms, tell them **where OpenSim's own numbers
for that model are self-consistent, where they are not, and where the audit could not decide**.

The audit answers questions like:

* Which muscles of this model have moment arms that disagree with the derivative of their length,
  and over which ranges of which coordinates?
* Does any muscle produce a moment arm about a coordinate it does not cross?
* Does any wrap object report a wrapped length that cannot be a path on its surface?
* Where do length or moment arm jump, and does a wrap engaging or releasing explain the jump?

It is the generalization of finding F-001 (D-016, D-024): one tool call should find what took a
dedicated investigation the first time.

### Non-goals

* **Biomechanical validity.** A path can pass every check and still disagree with cadaver moment-arm
  data. The audit covers software and numerical consistency only, and every output says so.
* **Fixing models.** The audit never writes a model file. Mitigations (path fitting, different wrap
  parameters) stay a human decision.
* **Diagnosing causes inside OpenSim.** The audit reports symptoms and matches them against a short,
  cited list of known patterns. Anything else is "unexplained".
* **Dynamics.** Power or energy consistency along a simulated trajectory needs states and forces and
  waits for the Moco jobs (section 10).

## 2. Users and how they use it

| User | Typical use |
|---|---|
| AI agent | One call before designing a study: which muscle/coordinate ranges to flag, exclude, or report with the solver moment arm. Quotes findings verbatim instead of interpreting suspect numbers. |
| Researcher | Model QA before expensive simulations; a citable methods statement ("path audit, run X: flagged muscles in table S1"). |
| Model developer | Rerun after editing wrap objects or path points; diff two audits. |
| Research reviewer | A ranked queue of unexplained anomalies to investigate. |
| Anyone upgrading OpenSim | Audit the same model on two OpenSim versions and compare. |

## 3. Scope of v1

* **Paths:** muscles whose path is a `GeometryPath`. Other path types (`FunctionBasedPath`,
  `Scholz2015GeometryPath`) are listed in the inventory as `not_audited` with the reason.
* **Wrap objects:** all types. Arc-versus-chord applies to all; the cylinder-specific helix check is v2.
* **Path points:** fixed, conditional and moving points are inventoried. Conditional and moving
  points create intended discontinuities, so continuity findings near them are labelled, not raised.
* **Coordinates:** unlocked, independent coordinates. Dependent coordinates (couplers, e.g. the
  patella in Rajagopal 2016) are never set directly; their effect enters through assembly, as in the
  existing posture policy.
* **Sampling:** 1-D sweeps of each coordinate in scope from one or more reference postures. 2-D grids
  for biarticular pairs are v2 (section 10).

For orientation, measured on the pinned models with OpenSim 4.6:

| Model | Muscles | Coordinates (unlocked, independent) | Muscles with 0 / 1 / 2 / 3 wrap objects | Wrap types |
|---|---|---|---|---|
| Rajagopal2016 | 80 | 39 (29) | 38 / 38 / 4 / 0 | 40 cylinders |
| RajagopalLaiUhlrich2023 | 80 | 39 (29) | 38 / 38 / 4 / 0 | 44 cylinders |
| arm26 | 6 | 2 (2) | 1 / 4 / 0 / 1 | 2 cylinders, 2 ellipsoids |

None of the three has conditional or moving path points.

## 4. Checks

Each check has an id and a version. A change in method bumps the version, so old audit records stay
interpretable. Every finding carries the check's stated assumption and its limitations.

### A0 `inventory` (static, no sweeps)

Per muscle: path type, number of path points by class, wrap objects (type, body, quadrant, method,
range), and the **spanned coordinates**: those of the joints on the kinematic chain between the bodies
of the first and last path points, plus coordinates coupled to them by constraints. The chain is
computed from the joint tree by this package, not taken from moment arms, so it is independent of the
quantities being checked.

Flags without sweeping: muscles with two or more wrap objects; unsupported path types; wrap objects
with a restricted range or quadrant (frequent sources of discontinuity).

### A1 `moment_arm_consistency`

* **Assumption:** for a frictionless, workless path whose length is the length of the force path,
  r = −dL/dq (Sherman et al. 2013).
* **Method:** at every sample of a sweep of coordinate c, compare `computeMomentArm(c)` with −dL/dq by
  the existing O(h²) stencil (`analysis/geometry._fd_points`: central, or one-sided at range limits).
  Two steps, h and h/10; their difference u is the FD uncertainty. With d = |r_solver − (−dL/dq)|:
  d ≤ tol is `consistent`; d − u > tol is `inconsistent` (the excess cannot be an FD artefact);
  otherwise `inconclusive`. *(Phase 1 revision, 2026-11-30: the first rule, "not converged ⇒
  inconclusive", marked 1-cm disagreements inconclusive where the FD varied by 0.5 mm because the
  length itself is non-smooth there.)*
* **Finding:** contiguous runs of samples with |r_solver − (−dL/dq)| > tol, reported as
  (muscle, coordinate, start, end, max difference, number of samples).

### A2 `uncrossed_coordinate_moment_arm`

* **Assumption:** a muscle has zero moment arm about a coordinate outside its spanned set (A0).
* **Method:** during the sweep of each coordinate c, for every muscle that does not span c, the
  solver moment arm about c and −dL/dq about c (the same two-step FD as A1). Since every in-scope
  coordinate is swept from every reference posture, every uncrossed pair is examined. *(Phase 1
  revision, 2026-11-30: replaces "solver arm about every in-scope coordinate at every sample, with
  targeted FD"; same coverage of pairs, no extra assemblies.)*
* **Finding:** as A1, plus which of the two quantities is non-zero. Motivating case: exploratory
  work on OpenSim 4.6 saw a solver moment arm for gasmed_r about hip_flexion_r near knee extension,
  while −dL/dq was near zero. Golden case 3 (section 8) must re-establish it in a run directory.

### A3 `wrap_arc_chord`

* **Assumption:** the stored wrapped length of each engaged wrap is at least the straight-line
  distance between its two tangent points; anything shorter cannot be a path on the surface.
* **Method:** from `GeometryPath.getCurrentPath`, each pair of consecutive points on the same wrap
  object: `PathWrapPoint.getWrapLength` versus the chord in ground. Tolerance 1e-6 m (geometric, not FD).
* **Finding:** wrap, muscle, sample ranges, maximum shortfall. Also records the number of engaged
  wraps per sample, which A4 and the pattern matcher use.

### A4 `path_continuity`

* **Assumption:** L(q) is continuous and r(q) is continuous, except where a wrap engages or releases
  or a conditional/moving point changes state.
* **Method:** along each sweep, compare each step's change in L with the trapezoid prediction from
  −dL/dq at both ends. A smooth L leaves a residual equal to the trapezoid's truncation error,
  estimated per step from the second difference of −dL/dq; a step is flagged when its residual
  exceeds both the tolerance and twice that estimate. Each flag is labelled with any change in the
  number of engaged wraps or point states at that step. *(Phase 1 revision, 2026-11-30: a fixed
  absolute threshold flagged smooth curves on coarse grids.)*
* **Finding:** `expected_event` (explained by an engagement or point-state change) or `unexplained`.
  Detection thresholds are relative and must be tuned on the validation models (section 8) before
  approval.

### Run-level checks (verification of the audit itself)

Reused from the experiment runner: `model_integrity` (hash), `posture_held` (achieved vs requested,
every sample), plus `fd_converged_fraction`. These decide the **run** status. Findings about the model
never do (section 6).

## 5. Known-pattern matching

A small, versioned table `known_patterns.json` maps evidence to a citation. A finding gets a label only
if **all** of the pattern's conditions hold; otherwise it is `unexplained`. First entry:

| Pattern | Conditions | Citation |
|---|---|---|
| `two_engaged_wraps_getlength` | A1 finding; ≥ 2 wraps engaged at every flagged sample; A3 shortfall on at least one of them; OpenSim build older than the fix | D-016, D-024; opensim-core #4485 (fixed upstream, unreleased as of 2026-11-30) |

Rules: entries are added only with a reproduction and a decision record; a label never removes the
finding, it only explains it; the build-date condition is checked against the recorded OpenSim
version, and if it cannot be decided the label says so.

## 6. Interface

### Spec (new format, reproducible without an agent)

A separate spec type with schema id `opensim-mcp/audit/v1` (new format, same frozen prefix, D-023):

```json
{
  "schema_version": "opensim-mcp/audit/v1",
  "id": "rajagopal2016-lower-limb-r",
  "model": {"ref": "rajagopal2016"},
  "muscles": "all",
  "coordinates": ["hip_flexion_r", "hip_adduction_r", "hip_rotation_r", "knee_angle_r", "ankle_angle_r"],
  "reference_postures": [
    {"id": "default", "values": []},
    {"id": "knee-flexed-60", "values": [{"coordinate": "knee_angle_r", "value": 60, "unit": "deg"}]}
  ],
  "samples_per_coordinate": 41,
  "range": "coordinate_limits",
  "checks": ["inventory", "moment_arm_consistency", "uncrossed_coordinate_moment_arm",
             "wrap_arc_chord", "path_continuity"],
  "tolerances": {"moment_arm_abs_m": 1e-4, "wrap_chord_abs_m": 1e-6, "fd_step_rad": 1e-4}
}
```

Degrees only with an explicit unit, SI internally. Validation is model-aware, as for experiments
(names exist, coordinates unlocked and independent, budget within the cap).

### Job, CLI and MCP tool

* Allowlisted worker job `audit_model_paths` in `jobs.py`; OpenSim imported only in the worker.
* CLI: `opensim-bio-mcp audit SPEC -w W`, exit codes as `run-experiment`.
* MCP tool `audit_model_paths(spec)` (writes new files only): validates, runs, returns the summary
  below. A convenience form with only `model` and `coordinates` creates the spec file first, so every
  audit still has a spec on disk. Full records via the existing `get_run_results`.
* Paths through `Workspace.resolve`; the model is loaded read-only. If an analysis needs coordinate
  clamping disabled, that happens on the in-memory copy only and is recorded in the manifest.

### Run directory

`runs/<audit id>/<timestamp>-<spec sha8>/`, same manifest and provenance as experiments, plus:

* `inventory.json` (A0);
* `samples.csv`: one row per (reference posture, swept coordinate, sample, muscle, coordinate), with
  solver arm, FD arms at h and h/10, engaged wraps, flags;
* `wrap_state.csv`: per sample and engaged wrap, arc, chord, shortfall;
* `findings.jsonl`: one record per finding (format below);
* `summary.json`: per muscle `consistent | flagged | inconclusive | not_audited`, counts by check;
* `verification.json`: run-level checks;
* `figures/`: muscle × coordinate heat map of the maximum A1 difference.

Finding record (illustrative format; `<...>` fields come from `samples.csv` of a real run):

```json
{"check": "moment_arm_consistency", "check_version": 1,
 "muscle": "gasmed_r", "coordinate": "knee_angle_r", "reference_posture": "default",
 "range_native": ["<rad>", "<rad>"], "range_deg": ["<deg>", "<deg>"], "n_samples": "<n>",
 "max_abs_diff_m": "<m>", "fd_converged": true,
 "engaged_wraps": [2], "classification": "inconsistent",
 "pattern": "two_engaged_wraps_getlength",
 "assumption": "r = -dL/dq for a workless path (Sherman et al. 2013)",
 "limitations": ["numerical consistency only; says nothing about biomechanical validity"]}
```

### Status semantics

The audit's product is findings, so findings never make the run fail. Run status follows the
run-level checks only: `succeeded`, `completed_with_failed_checks` (e.g. posture not held), or
`failed`. The MCP summary leads with the counts by classification and lists the largest findings,
so an agent cannot miss them.

## 7. Cost and budget

One posture evaluation gives the lengths of **all** muscles, so cost scales with coordinates, samples
and reference postures, not with muscles. Assemblies per audit, before A2's targeted confirmations:

```
coordinates × samples × reference postures × (1 + 4)     # 1 base + 2 FD steps × 2 sides
```

* Example spec above: 5 × 41 × 2 × 5 = 2,050.
* All 29 unlocked independent Rajagopal coordinates, one posture: 29 × 41 × 1 × 5 = 5,945.

Both are well inside the existing 50,000-assembly cap, which the audit reuses (validation refuses
specs above it). `computeMomentArm` calls are additional and not assemblies: muscles in scope × A1/A2
coordinates per sample. **Wall time per assembly and per moment-arm call has not been measured** for
these models; phase 1 measures it and records it before any default is fixed.

## 8. Validation plan (gates before MCP exposure)

### Phase 1: library and CLI only

Golden cases, each compared with an existing run directory, never with typed values:

1. **Rajagopal2016, OpenSim 4.6, knee sweep.** Must reproduce the canonical knee run's
   `moment_arm_fd_agreement` failures: gasmed_r 0–24°, gaslat_r 0–12° (labelled
   `two_engaged_wraps_getlength`), bfsh_r 96–110° and grac_r at 0° (`unexplained`), and nothing for
   the other eight muscles.
2. **Same spec on OpenSim `main` 8e2c950.** The gastrocnemius findings must disappear and the bfsh_r
   and grac_r findings must remain, matching the main-build run. This is the version-differential test.
3. **A2 on Rajagopal2016, 4.6:** must find gasmed_r about hip_flexion_r near knee extension.
4. **arm26:** BRA (known single-wrap difference, ≤ 0.12 mm) and the three-wrap muscle, which has never
   been examined.
5. **RajagopalLaiUhlrich2023:** first audit; no expectations beyond "runs, budget holds".
6. **Negative control:** muscles without wrap objects must be `consistent` everywhere.
7. **Independent cross-check:** a script in the style of `scripts/verify_direct_opensim.py`
   recomputes a sample of findings with the raw OpenSim API, without this package's code.
8. **Plumbing tests** with the fenced test double: spec validation, budget refusal, status semantics,
   record format. Never used for results.

### Phase 2: review

The researcher (or a research reviewer) reviews tolerances, the A4 detection thresholds, the
spanned-coordinate rule, and the phase-1 audits. Decision record. gait2392 is added to the registry
(pinned) and audited as the fourth model.

### Phase 3: expose

MCP tool, docs, README, and a pinned audit of each registry model recorded as a reviewed baseline with
`scripts/record_baseline.py`.

## 9. Project rules this design follows

* Every reported number comes from OpenSim through this package and traces to a run directory.
* Findings and failed checks are reported verbatim; a known-pattern label never hides a finding.
* Software, numerical and biomechanical claims stay separate; the audit makes only the first two.
* No model files are modified; specs are immutable once run.
* OpenSim only in the worker; a typed, allowlisted job; no generic execution; paths through
  `Workspace.resolve`; SI units internally.

## 10. Later (v2 and beyond)

* 2-D grids for biarticular pairs (hip × knee, knee × ankle), where wrap engagement depends on both.
* Cylinder helix check: stored arc equals the helix between the stored tangent points.
* `Scholz2015GeometryPath` and `FunctionBasedPath` support.
* Audit diff tool: two audit runs (models or OpenSim versions) → added, removed and changed findings.
* Trajectory audit: power identity P_skeleton + F·L̇ ≈ 0 along a simulated motion, once Moco jobs exist.

## 11. Decisions on the open questions (researcher, 2026-11-30)

1. **Reference postures:** the model default plus one flexed posture. Which flexed posture is fixed
   per model in phase 1 and recorded in the spec.
2. **Muscle scope:** all muscles by default; a spec may narrow it.
3. **Moment-arm tolerance:** 1e-4 m, the experiment default (D-008), revisited in the phase 2 review.
4. **2-D biarticular grids:** not in v1 (section 10).
5. **Known patterns:** an entry is added only with a reproduction and a decision record.
