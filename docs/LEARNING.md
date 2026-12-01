# Study guide alongside the implementation

Ordered by when each concept shows up in the code.

1. **Generalized coordinates and joints.** OpenSim describes posture by
   coordinates (`knee_angle_r`, rad). A `CustomJoint` can make translations
   functions of a rotation (spline-defined tibiofemoral sliding). Read: Seth et
   al. 2018 (*PLoS Comput Biol*, "OpenSim: simulating musculoskeletal dynamics
   and neuromuscular control…"), sections on Model and Coordinates.
2. **Constraints and dependent coordinates.** A `CoordinateCouplerConstraint`
   makes the patellar coordinate a function of knee flexion. "Assembly" solves
   the constraint equations. Why we never set a dependent coordinate: it would
   fight the constraint. → `PostureController` in `analysis/geometry.py`.
3. **Musculotendon path geometry.** Path points, via points, moving points, and
   wrap surfaces (cylinders, ellipsoids). Length L(q) is piecewise smooth: wrap
   contact switching creates kinks. That is where FD checks can legitimately
   fail.
4. **Moment arm, rigorously.** r = −∂L/∂q by virtual work. With coupled
   coordinates, a *total* derivative along the constraint manifold. Sign follows
   the coordinate's sign convention, not anatomy. Read: Sherman, Seth & Delp
   2013 (PMC4404026), the key paper for this experiment.
5. **Mono- vs. biarticular muscles.** Why rectus femoris and the hamstrings
   respond to hip posture and the vasti don't. This is the basis of our
   invariance check.
6. **Hill-type muscle models.** Optimal fiber length, tendon slack length,
   pennation. These appear in `list_muscles` but are *not* used by geometry
   experiments. Read: Millard et al. 2013; Zajac 1989 (*Crit Rev Biomed Eng*)
   for the classic framing.
7. **Numerical differentiation.** Truncation error (O(h²) for central
   differences) vs. round-off and assembly noise (O(ε/h)). How to pick h and
   justify a tolerance. See the spec's `tolerance_rationale`.
8. **Model validity.** Generic vs. scaled vs. subject-specific models, and what
   "validated" means for a moment-arm curve (comparison with cadaver/MRI data).
   Hicks, Uchida, Seth, Rajagopal & Delp 2015, "Is my model good enough?"
   (*J Biomech Eng* 137:020905). Read this before the literature comparison.
9. **Next:** inverse kinematics (weighted least squares on markers), inverse
   dynamics (residual forces), static optimization. These come up in
   Milestone 3.
