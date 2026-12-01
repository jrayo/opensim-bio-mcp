# Phase-2 review of the muscle-path audit

Date: 2026-11-30. Decision record: `docs/DECISIONS.md` D-027. Evidence: `docs/evidence/d-027/` (every
number below is printed by its `compare.py`; section numbers in brackets, e.g. [3a], point to the part
of `comparison_output.txt` that contains it).

Scope, as requested: the tolerances, the continuity rule, the spanned-coordinate rule and known-pattern
over-attribution, plus gait2392 as a fourth model. Not in scope: repairing models, or explaining every
unexplained finding; those are kept as research opportunities in section 7.

Everything here is about **numerical self-consistency of OpenSim's own quantities**. None of it says
whether a model's moment arms match human anatomy.

## 0. Summary for the reviewer

| # | Topic | What the evidence showed | Change made (pending your sign-off) |
|---|---|---|---|
| 1 | FD second step | With h/10, the "FD uncertainty" in constrained models measured assembly noise (up to 1.13e-4 m) rather than truncation | Second step is now 2h (A1/A2 check v2). Flagged rows unchanged; uncertainty on clean muscles drops to 6.3e-6 m |
| 2 | Reporting tolerance 1e-4 m | 8x above the worst noise in constrained models, 600x in unconstrained ones; but among wrapped muscles the disagreements form a continuum, so 1e-4 m is a reporting convention, not a natural boundary | None; decision requested (section 2.5) |
| 3 | Continuity rule | One grid cannot tell a length jump from a kink or a coarse-grid effect; an FD stencil that straddles a jump inflates the residual (gait2392 iliacus: reported 9.25 mm, actual jump 0.57 mm) | A4 v2: a step must be flagged with the solver moment arm and corroborated by the FD view or by the step-ratio diagnosis |
| 4 | Step-ratio diagnosis | At a length jump the FD excess scales as 1/h, a genuine disagreement does not | New class `discontinuity_in_stencil` (rho = excess(h)/excess(2h) near 2) |
| 5 | Spanned coordinates | Rule agrees with measured length dependence on all 1,272 muscle-coordinate pairs of four models: no miss, no inert pair | Rule v2 adds coordinates of moving and conditional points (none were off the chain in these models) |
| 6 | Over-attribution | arm26 TRIlong was labelled with the two-wrap pattern although 7 mm persist after the fix | Label only in the validated configuration (exactly two engaged WrapCylinders); new field `attribution: conditions_met` |
| 7 | A3 scope | Wrap state of muscles that do not span the swept coordinate was re-reported in every sweep | A3 findings only for muscles spanning the swept coordinate (A3 v2) |
| 8 | gait2392 | Fourth model: via points, 8 moving and 26 conditional points, no wraps | Pinned in the registry; audited (section 6) |

## 1. What is measured, and the error model

For a muscle path of length L(q) and a coordinate q, OpenSim's `computeMomentArm` returns the
force-based moment arm r_s: the generalized force produced by unit tension along the path. For a
frictionless, workless path whose length is the length of the force path, virtual work gives
r = −dL/dq (Sherman, Seth and Delp 2013). The audit estimates −dL/dq with a central difference

    r_fd(h) = −[L(q+h) − L(q−h)] / 2h        (one-sided 3-point stencils at range limits)

and compares, with d = |r_s − r_fd(h)|.

The error of r_fd(h) has two parts:

    e(h) ≈ T·h² + N/h,    T = |L'''|/6,    N ≈ δL

where δL is the noise in each evaluation of L. In models with kinematic constraints (Rajagopal: the
patella coupler) every posture is re-assembled by an optimizer with accuracy 1e-13 (D-015); the
independent coordinates then drift by up to δq ≈ 9e-8 rad, so δL ≈ |r|·δq. In models without
constraints (gait2392, arm26) the posture is set exactly and δL is round-off.

Two consequences used below:

* The noise term grows as the step shrinks. With h = 1e-3 rad and |r| ~ 5 cm, N/h ≈ 5e-9/1e-3 = 5e-6 m.
* The ratio of the FD excess at two steps diagnoses its source. With steps h and k·h:
  genuine disagreement → ratio 1; truncation → 1/k²; a length jump inside the stencil (L not
  differentiable) → ratio k.

## 2. Tolerances

### 2.1 Noise floor (measured)

On muscles without wraps or moving/conditional points (where no defect is expected), d is the
numerical noise floor [3a]:

| Model (OpenSim 4.6) | Constraints | Max posture deviation | Muscles / rows | d median | d 99th pct | d max |
|---|---|---|---|---|---|---|
| Rajagopal2016 | patella couplers | 9.05e-8 rad | 38 / 3,444 | 2.3e-9 m | 4.5e-6 m | 1.24e-5 m |
| RajagopalLaiUhlrich2023 | patella couplers | 9.05e-8 rad | 38 / 3,444 | 2.4e-9 m | 4.1e-6 m | 1.22e-5 m |
| gait2392 | none | 0 | 70 / 6,314 | 2.3e-9 m | 1.9e-8 m | 1.59e-7 m |
| arm26 | none | 0 | 1 / 164 | 4.1e-9 m | 3.3e-8 m | 3.3e-8 m |

Noise model for the constrained models: max|r|·δq/h = 0.097 m × 9.05e-8 rad / 1e-3 rad = 8.8e-6 m
(Rajagopal2016), against an observed maximum of 1.24e-5 m.

The constrained-model maximum matches the noise model max|r|·δq/h within a factor of about two [3a].
The unconstrained models show only truncation and round-off.

### 2.2 First step h = 1e-3 rad

Balancing T·h² against N/h gives h* = (N/2T)^(1/3). Two measured bounds: in the unconstrained models
the largest d (1.6e-7 m at h = 1e-3 rad) bounds T·h², so T ≲ 0.16 m/rad³ in these sweeps; in the
constrained models N ≈ 9e-9 m (noise model above). Then h* ≳ (9e-9 / 0.32)^(1/3) ≈ 3e-3 rad, and
h = 1e-3 rad lies on the truncation-safe side of the optimum: truncation ≤ 1.6e-7 m, noise ≈ 1e-5 m
in constrained models. A larger h would lower the noise but raise truncation and the chance that the
stencil straddles a wrap or conditional-point event. No change.

### 2.3 Second step: h/10 → 2h (changed)

The phase-1 rule used u = |r_fd(h) − r_fd(h/10)| as the FD uncertainty. From the error model,
u(h/10) ≈ 0.99·T·h² + 9·N/h: in a constrained model it is dominated by **nine times the noise at h**,
and it barely sees truncation. With k = 2, u(2h) ≈ 3·T·h² + N/(2h): it measures truncation and halves
the noise term. Same h, same model [3b]:

| Run (Rajagopal2016, 4.6) | Second step | u on clean muscles: median / 99th pct / max | Flagged rows | inconsistent / inconclusive / discontinuity_in_stencil |
|---|---|---|---|---|
| knee golden | h/10 | 3.3e-9 / 1.4e-5 / 3.6e-5 m | 86 | 85 / 1 / 0 |
| knee golden | 2h | 1.0e-8 / 7.9e-7 / 2.0e-6 m | 86 (same rows) | 86 / 0 / 0 |
| lower limb | h/10 | 2.2e-9 / 4.0e-5 / 1.13e-4 m | 1,181 | 1,169 / 11 / 1 |
| lower limb | 2h | 6.8e-9 / 2.3e-6 / 6.3e-6 m | 1,181 (same rows) | 1,177 / 2 / 2 |

The set of flagged rows is identical; only the confidence label of borderline rows changes. Adopted:
default `second_step_factor = 2` (A1/A2 check version 2). Specs may still set another factor.

### 2.4 Inconclusive rule (phase-1 revision, kept)

A row is `inconsistent` when d − u > tol: the excess over the tolerance cannot be an FD artefact of
size u. Otherwise `inconclusive`. With u from 2h this is a meaningful bound (u ≈ 3× the truncation
error of r_fd(h)).

### 2.5 Reporting tolerance 1e-4 m (decision requested)

* Margin above noise: 8× (constrained) and 600× (unconstrained) [3a].
* Scale: 1e-4 m is 0.2–1% of moment arms of 1–5 cm, and larger fractions of small arms such as hip
  rotation arms of a few millimetres.
* Sensitivity [3c]: flagged muscle-coordinate pairs (muscles) at 2e-5, 5e-5, 1e-4, 2e-4, 5e-4, 1e-3 m: 42 (18), 34 (14), 30 (14), 25 (13), 11 (7), 5 (4) for Rajagopal2016 on 4.6. Between 5e-5 and 2e-4 m the set changes by 9 pairs and one muscle
* Distribution [3c]: pairs by largest d: <1e-6: 2, 1e-6–1e-5: 49, 1e-5–2e-5: 6, 2e-5–5e-5: 8, 5e-5–1e-4: 3, 1e-4–2e-4: 5, 2e-4–5e-4: 15, 5e-4–1e-3: 6, 1e-3–1e-2: 3, ≥1e-2: 2. Among wrapped muscles there is no gap: values continue smoothly
  from the noise floor to centimetres. **1e-4 m is therefore a reporting convention, not a natural
  boundary.** Ten single-wrap pairs lie between 2e-5 and 1e-4 m [3c]; they are above the noise floor
  and are listed as research opportunities, not findings.

Alternatives considered:

* *Relative tolerance* (d/|r|): fails near zero crossings of r and for small arms; the virtual-work
  identity is absolute.
* *Noise-scaled tolerance* (k × measured noise floor of each run): adapts to constrained/unconstrained
  models, but makes results depend on which muscles happen to be clean. Possible v2 addition: report
  the measured noise floor in every run summary.
* *Several thresholds* (e.g. report 1e-4 and flag ≥ 1e-3 as "large"): cheap; possible v2 summary field.

Recommendation: keep 1e-4 m for v1, and state it as a reporting threshold in the tool's output.

### 2.6 Wrap arc-chord tolerance 1e-6 m

Single wraps: the stored arc is never shorter than its chord beyond round-off (max shortfall
−1.6e-14 m, i.e. never short) [3d]. Defects: shortfalls from 6.4e-5 m (arm26 TRIlong, 4.6) to 7.3e-3 m (gastrocnemius, RajagopalLaiUhlrich2023, 4.6). On OpenSim `main`
no multi-wrap arc falls short. 1e-6 m has margins of more than seven orders of magnitude above
round-off and more than one order below the smallest defect seen. No change.

### 2.7 Continuity tolerance 1e-5 m

Used together with the per-step truncation estimate (section 3). Grid refinement [4] shows that
residuals of a few 1e-5 m near wrap engagement on the 41-sample grids fall to about 1e-5 m or below
when the grid is refined (glmax1_r, vasmed_r), so the threshold occasionally flags nearly smooth steps
at engagement; those are labelled `expected_event`. No change; see section 3.4 for the detection limit.

### 2.8 Limitations

One platform (macOS arm64) and two OpenSim builds. The noise floor depends on the assembly accuracy
(D-015); a different accuracy changes N. Tolerances are in metres and apply to rotational coordinates
only (audit v1 sweeps rotational coordinates only).

## 3. Continuity rule (A4)

### 3.1 Mathematics

Between adjacent samples q_a, q_b (Δq = q_b − q_a) the trapezoid rule predicts
ΔL ≈ −½(r_a + r_b)·Δq. The residual ε = |ΔL + ½(r_a + r_b)Δq| behaves differently by cause:

| Cause | Residual | Scaling under refinement |
|---|---|---|
| Smooth L | (Δq³/12)·|L'''| | ∝ Δq³ |
| Slope kink (moment-arm jump J at fraction θ of the step) | |θ − ½|·J·Δq | ∝ Δq |
| Length jump δ (C0 discontinuity) | δ | constant |
| FD stencil straddling a jump, with r taken from FD | ≈ ½·(δ/2h)·Δq | ∝ Δq (looks like a kink) |

The phase-1 rule flags a step when ε > max(tol, 2·est), with est = (Δq/12)·max|second difference of r|.

### 3.2 Evidence: grid refinement

Eight flagged steps were re-sampled 4× and 16× finer [4]; the observed order p separates the causes:

| Case | Build | Residual, r from FD (×4 → ×16) | p | Residual, r from solver (×4 → ×16) | p | Location (×16) |
|---|---|---|---|---|---|---|
| glmax1_r, wrap engagement | 4.6 | 1.9e-5 → 6.8e-6 m | 0.75 | 1.5e-5 → 1.1e-5 m | 0.24 | −30.1 to −30.0° |
| vasmed_r, wrap engagement | 4.6 | 4.9e-7 → 1.3e-8 m | 2.63 | 4.9e-7 → 4.1e-9 m | 3.45 | 92.8–93.0° |
| gaslat_r, two-wrap region | 4.6 | 6.4e-6 → 2.5e-6 m | 0.68 | 1.5e-4 → 3.9e-5 m (A1 defect) | 0.98 | 0.0–0.2° |
| gaslat_r, two-wrap region | main | 8.0e-9 → 9.0e-9 m | −0.09 | 5.2e-8 → 1.9e-8 m | 0.71 | 5.1–5.3° |
| TRIlong, step A | 4.6 | 2.68e-3 → 2.68e-3 m | 0.00 | 2.74e-3 → 2.70e-3 m | 0.01 | 70.7–71.2° |
| TRIlong, step A | main | 9.9e-6 → 2.5e-6 m | 1.01 | 1.5e-5 → 3.8e-6 m | 0.97 | 78.3–78.8° |
| TRIlong, step B | 4.6 | 7.5e-4 → 7.6e-4 m | −0.01 | 1.2e-3 → 8.3e-4 m | 0.28 | 112.9–113.3° |
| TRIlong, step B | main | 8.3e-4 → 7.1e-4 m | 0.12 | 8.0e-4 → 7.4e-4 m | 0.06 | 112.9–113.3° |
| BIClong | 4.6 | 5.9e-4 → 8.5e-4 m | −0.26 | 2.7e-4 → 4.6e-4 m | −0.39 | −78.6 to −78.2° |
| gait2392 iliacus_r, conditional point | 4.6 | 2.3e-3 → 5.8e-4 m | 1.00 | 5.8e-4 → 5.7e-4 m | 0.01 | 45.0–45.2° |
| gait2392 med_gas_r, conditional point | 4.6 | 3.6e-4 → 3.2e-4 m | 0.09 | 3.6e-4 → 3.6e-4 m | 0.00 | −45.0 to −44.8° |

p = log(residual ×4 / residual ×16) / log 4: about 0 for a length jump, 1 for a kink, ≥ 2 for smooth.

Readings:

* Wrap engagement (glmax1_r, vasmed_r) and the step inside the 4.6 two-wrap region (gaslat_r): the
  residual shrinks under refinement: no discontinuity; coarse-grid flags.
* arm26 TRIlong at ~71° on 4.6: a length jump of ~2.7 mm that vanishes on `main` (part of the defect
  fixed by opensim-core #4485).
* arm26 TRIlong at ~113° and BIClong at ~−78°: length jumps of ~0.5–0.8 mm on **both** builds:
  unexplained (section 7).
* gait2392 conditional points: length jumps at the switching angles (iliacus_r at 45°, med_gas_r at
  −45°). With r from FD the residual looked like a kink and was overstated (9.25 mm reported for a
  0.57 mm jump), because the FD stencil at the grid point 45° straddles the switch.

### 3.3 Change: A4 v2

The test is applied twice, with r from the solver and r from FD, each with its own curvature
estimate. A step is flagged when the solver view flags it **and** it is corroborated, either by the FD
view or, when an endpoint sample is `discontinuity_in_stencil`, by the step-ratio diagnosis. The
reported residual is the solver one at a straddled jump and otherwise the smaller of the two.

Why this form: a real discontinuity of L shows in the solver view, because the solver moment arm is
not affected by jumps in L. A moment-arm defect (A1) also inflates the solver view, but it is not
corroborated (the FD view stays quiet), and A1 already reports it. A stencil that straddles a jump
corrupts the whole FD view, residual **and** curvature estimate. A first version that required both
views to flag the step missed the gait2392 conditional-point jumps for exactly that reason; the
step-ratio corroboration fixes it (unit tests cover both cases).

### 3.4 Limitations and alternatives

* A kink of size J at fraction θ of a step leaves a residual |θ − ½|·J·Δq: **zero if the kink lies at
  the middle of the step**, J·Δq/4 on average. On the 41-sample grids (Δq ≈ 2–4°) a typical kink is
  detected only if J ≳ 0.6–1.2 mm; smaller moment-arm jumps, and kinks near mid-step, can pass.
* One grid cannot classify the cause. **Recommended v2 addition:** refine each flagged step
  automatically (×4, ×16, a few extra evaluations) and report the observed order p and, for jumps,
  the jump size.
* Conditional-point switching angles are known from the inventory; a v2 grid could place samples on
  both sides of each switch.

## 4. Spanned coordinates

### 4.1 Rule (v2)

A muscle spans the coordinates of every joint in the smallest subtree of the joint tree that connects
the bodies of its path points and wrap objects, plus the coordinates that its moving and conditional
path points depend on, plus the independent coordinates of coupler constraints whose dependent
coordinate is in that set. It is computed from the model topology only, never from moment arms.

### 4.2 Evidence

Against the measured dependence (max |−dL/dq| > 1e-4 m anywhere in the sweep) [5]: Rajagopal2016 400 pairs, RajagopalLaiUhlrich2023 400, gait2392 460, arm26 12; in every model 0 pairs where the length depends on a coordinate the rule does not include, and 0 included coordinates that leave the length unchanged.
The only non-zero moment arms outside the spanned sets are the gastrocnemius **solver** values about
the hip on OpenSim 4.6 (with −dL/dq zero), i.e. the known defect, not a rule error.

### 4.3 Self-check and limitations

The audit checks its own rule: if a muscle's length depended on a coordinate outside its spanned set,
A2 would report `nonzero: fd` or `both`. None occurred. The rule does not model kinematic constraints
other than coordinate couplers (for example point or weld constraints that close loops), coordinates
used by a CustomJoint for another joint's transform, or paths of non-GeometryPath types; such models
would show up through A2 `fd` findings.

## 5. Known-pattern over-attribution

### 5.1 What a label means

A pattern is a list of conditions observed in a validated reproduction. Matching all conditions shows
that the finding is **consistent with** the known cause; it does not show that the cause explains all
of the disagreement. Phase 1 already found a counterexample.

### 5.2 Evidence: arm26 TRIlong

TRIlong has three wrap objects (two cylinders and an ellipsoid). On 4.6 its flexed-posture finding met
every condition of `two_engaged_wraps_getlength` and was labelled; on `main` (with the fix) a 7.1 mm
disagreement remains. The refinement in section 3.2 explains why: one length jump (~71°) disappears
with the fix, another (~113°) does not. The muscle has two problems, one of them the known one.

### 5.3 Change

* The label is given only when the engaged-wrap configuration at every sample of the finding is the
  one in which the pattern was validated: exactly two `WrapCylinder`s (Rajagopal gastrocnemii, OpenSim
  4.6 vs `main`).
* New field `attribution: "conditions_met"`; the note says the explained share is not quantified.
* Effect [6]: on 4.6 the label now applies only to gasmed_r and gaslat_r in the two Rajagopal models; arm26 TRIlong is reported as "resembles … outside its validated configuration: unexplained". On `main` nothing is labelled

### 5.4 Alternatives

* *Build-differential attribution* (the definitive test): run the audit on a build with and without
  the fix and attribute only what disappears. This review did that by hand for TRIlong. Recommended v2
  tool: an audit diff between two runs.
* *Quantitative attribution* by recomputing a self-consistent length from the wrap geometry (as in the
  F-001 investigation): exact for cylinders, not available for ellipsoids, so not general.

## 6. gait2392 (fourth model)

Pinned: opensim-models commit d9b05d4, `gait2392_thelen2003muscle.osim` (git blob ffea70cc), licence
stated in the file as CC BY 3.0 (not yet reviewed). 92 muscles, no wrap objects, 8 MovingPathPoints
(quadriceps insertions moving with knee angle) and 26 ConditionalPathPoints. Results [1, 6, 7]:

* All runs `succeeded`; cross-checks agree exactly (differences 0); identical results on 4.6 and `main`.
* No A1 or A2 finding: 90 muscles consistent; iliacus_r and psoas_r `inconclusive` only because their rows
  at exactly 45° hip flexion are `discontinuity_in_stencil` (step ratio ≈ 2).
* A4 `possible_point_state_change` at the conditional points' switching angles: iliacus_r 45° (0.626 mm
  on the 41-sample grid; 0.57 mm length jump after refinement), med_gas_r −45° (0.37 mm), lat_gas_r
  −45° (0.03 mm), grac_r −25° (0.02–0.07 mm), vas_med_r −102° (0.016 mm).

The model exercises exactly the path machinery the other three models do not have: moving points are
handled consistently by `computeMomentArm` (no A1 finding on the quadriceps), and conditional points
produce length jumps at their switching angles that A4 labels `possible_point_state_change`.

## 7. Research opportunities (documented, not investigated)

Each is a numerical self-consistency observation with no established cause. None is a claim about
anatomy, muscle function or force.

1. **Single-wrap moment-arm disagreements about the hip**, unchanged by the #4485 fix and identical in
   both Rajagopal models: glmax1_r up to 4.028 mm (hip rotation), glmax2_r 1.591 mm, the six adductors
   0.313–0.773 mm, iliacus_r 0.452 mm, psoas_r 0.447 mm; bfsh_r 0.456 mm (Rajagopal2016, knee 96–120°).
   Continuing below the reporting tolerance: ten more single-wrap pairs between 0.023 and 0.075 mm [3c].
   Candidate mechanisms (untested): quadrant-restricted wrapping, non-stationary tangent points.
2. **arm26 TRIlong** (two cylinders and an ellipsoid): 7.075 mm disagreement and a ~0.7–0.8 mm length
   jump at ~113° shoulder elevation that persist on OpenSim `main`.
3. **arm26 BIClong** (ellipsoid with a restricted wrap range): length jump of ~0.5–0.9 mm near −78°
   shoulder elevation on both builds; 0.400 mm moment-arm disagreement.
4. **RajagopalLaiUhlrich2023 gastrocnemii on 4.6**: the two-wrap region is wider than in Rajagopal2016
   (gasmed_r to 59.5° in the flexed posture); length jumps inside FD stencils during ankle sweeps
   (step ratio ≈ 2), absent on `main`. Relevant to anyone simulating with this model on OpenSim ≤ 4.6.
5. **gait2392 conditional points** produce length jumps of up to 0.57 mm at their switching angles.
   This is a property of the model's path definition, not an OpenSim defect, but it matters for
   simulations that integrate muscle length through those angles.

## 8. Changes made in this review

* Spanned rule v2 (moving/conditional point coordinates); inventory records them.
* A1/A2 v2: second FD step 2h by default; step-ratio class `discontinuity_in_stencil`.
* A3 v2: findings only for muscles spanning the swept coordinate.
* A4 v2: two-view rule.
* Known patterns v2: validated configuration and `attribution`.
* Range-limit tolerance: grid values within 1e-6 of a stored range limit are clipped to it (gait2392
  stores 120° as 2.0944 rad), with a warning.
* gait2392 in the registry; audit spec `experiments/audit_gait2392_lower_limb_r`.

## 9. Decisions requested

1. Sign off the changes in section 8 (or reject any of them).
2. Keep 1e-4 m as the v1 reporting tolerance, stated as a convention (section 2.5)?
3. Accept the v2 recommendations as later work: automatic refinement of flagged A4 steps, audit diff
   between runs, noise floor in run summaries.
4. Approve phase 3: expose `audit_model_paths` through MCP.
5. Confirm the input for the video milestone (ROADMAP: opensim-core `example3DWalking`).
