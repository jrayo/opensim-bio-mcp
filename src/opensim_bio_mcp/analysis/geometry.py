"""Muscle geometry: musculotendon length and moment arm as functions of posture.

Definitions used (and checked, not assumed):

* Musculotendon length L(q): length of the muscle's geometry path, from
  ``PathActuator::getLength`` after realizing the Position stage. Unit: m.
* Moment arm r_j(q): ``PathActuator::computeMomentArm(state, coordinate_j)``.
  OpenSim's MomentArmSolver applies a unit tension along the path, maps it to
  generalized forces (J^T), and projects with the constraint coupling vector,
  so coupled coordinates (e.g. a patella coupled to knee flexion) are
  accounted for. By virtual work this should equal -dL/dq_j along the
  constraint manifold: positive r means tension produces a positive
  generalized force on q_j. Unit: m for rotational coordinates.
* Independent check: a finite difference of L along q_j with every other
  independent coordinate held and dependent coordinates re-assembled. Its
  agreement with the solver is reported per sample, never assumed.

Posture policy: every evaluation re-applies the *complete* posture (model
defaults, overridden by the requested values), so results do not depend on
evaluation order. Locked coordinates are never changed. Dependent coordinates
are never set directly; assembly determines them. The achieved value of every
coordinate is read back and compared with what was requested.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from opensim_bio_mcp.errors import ExecutionError, InvalidInputError
from opensim_bio_mcp.models.inspection import LoadedModel, motion_type, set_contains

DEFAULT_POSTURE_TOL = 1e-6  # rad or m: maximum accepted |achieved - requested|


@dataclass
class PostureReport:
    requested: dict[str, float]
    achieved: dict[str, float]
    max_deviation: float
    worst_coordinate: str | None
    dependent: dict[str, float] = field(default_factory=dict)


def get_coordinate(model, name: str):
    cs = model.getCoordinateSet()
    if not set_contains(cs, name):
        raise InvalidInputError(f"Coordinate '{name}' not found in model '{model.getName()}'.")
    return cs.get(name)


def get_muscle(model, name: str):
    ms = model.getMuscles()
    if not set_contains(ms, name):
        raise InvalidInputError(f"Muscle '{name}' not found in model '{model.getName()}'.")
    return ms.get(name)


class PostureController:
    """Applies complete postures to one working state of a loaded model."""

    def __init__(self, lm: LoadedModel):
        self.model = lm.model
        self.state = lm.state
        cs = self.model.getCoordinateSet()
        self.coords = {cs.get(i).getName(): cs.get(i) for i in range(cs.getSize())}
        self.defaults = {n: float(c.getDefaultValue()) for n, c in self.coords.items()}
        self.locked = {n for n, c in self.coords.items() if c.getLocked(self.state)}
        self.dependent = {n for n, c in self.coords.items() if _is_dependent(c, self.state)}
        self.locked_values = {n: float(self.coords[n].getValue(self.state)) for n in self.locked}

    def check_request(self, values: dict[str, float]) -> list[str]:
        problems = []
        for name, v in values.items():
            if name not in self.coords:
                problems.append(f"unknown coordinate '{name}'")
                continue
            if not math.isfinite(v):
                problems.append(f"{name}: non-finite value {v}")
            if name in self.dependent:
                problems.append(f"{name} is dependent (constrained by another coordinate) and cannot be set")
            if name in self.locked and abs(v - self.locked_values[name]) > DEFAULT_POSTURE_TOL:
                problems.append(f"{name} is locked at {self.locked_values[name]:.6g}; cannot set {v:.6g}")
        return problems

    def apply(self, values: dict[str, float]) -> PostureReport:
        problems = self.check_request(values)
        if problems:
            raise InvalidInputError("Invalid posture: " + "; ".join(problems))
        target = dict(self.defaults)
        target.update(values)
        for name, c in self.coords.items():
            if name in self.locked or name in self.dependent:
                continue
            c.setValue(self.state, target[name], False)
        try:
            self.model.assemble(self.state)
            self.model.realizePosition(self.state)
        except Exception as exc:
            raise ExecutionError(f"Assembly failed for posture {values}: {exc}") from exc
        achieved = {n: float(c.getValue(self.state)) for n, c in self.coords.items()}
        worst, max_dev = None, 0.0
        for name in self.coords:
            if name in self.dependent:
                continue
            expected = self.locked_values[name] if name in self.locked else target[name]
            dev = abs(achieved[name] - expected)
            if dev > max_dev:
                worst, max_dev = name, dev
        return PostureReport(
            requested=dict(values),
            achieved=achieved,
            max_deviation=max_dev,
            worst_coordinate=worst,
            dependent={n: achieved[n] for n in sorted(self.dependent)},
        )


def _is_dependent(coord, state) -> bool:
    try:
        return bool(coord.isDependent(state))
    except Exception:
        return False


def evaluate_at_posture(
    lm: LoadedModel,
    posture: dict[str, float],
    muscles: list[str],
    moment_arm_coordinates: list[str],
    controller: PostureController | None = None,
) -> dict[str, Any]:
    """Lengths and moment arms of `muscles` at one posture (no finite differences)."""
    ctl = controller or PostureController(lm)
    report = ctl.apply(posture)
    mus = {m: get_muscle(lm.model, m) for m in muscles}
    crd = {c: get_coordinate(lm.model, c) for c in moment_arm_coordinates}
    lengths = {m: float(mu.getLength(ctl.state)) for m, mu in mus.items()}
    arms = {
        m: {c: float(mu.computeMomentArm(ctl.state, co)) for c, co in crd.items()}
        for m, mu in mus.items()
    }
    return {"posture": report, "lengths_m": lengths, "moment_arms_m": arms}


def _fd_points(q: float, h: float, lo: float, hi: float) -> tuple[str, list[tuple[float, float]]]:
    """Stencil (offset, weight) pairs for dL/dq, staying inside [lo, hi].

    Central: (L(q+h) - L(q-h)) / 2h, truncation O(h^2).
    One-sided 3-point at range ends: (-3L0 + 4L1 - L2) / 2h, also O(h^2).
    """
    if q - h >= lo and q + h <= hi:
        return "central", [(+h, 0.5 / h), (-h, -0.5 / h)]
    if q + 2 * h <= hi:
        return "forward", [(0.0, -1.5 / h), (+h, 2.0 / h), (+2 * h, -0.5 / h)]
    if q - 2 * h >= lo:
        return "backward", [(0.0, 1.5 / h), (-h, -2.0 / h), (-2 * h, 0.5 / h)]
    raise InvalidInputError(f"Coordinate range [{lo}, {hi}] too narrow for FD step {h}.")


def coordinate_sweep(
    lm: LoadedModel,
    *,
    sweep_coordinate: str,
    values: list[float],
    fixed_posture: dict[str, float],
    muscles: list[str],
    moment_arm_coordinates: list[str],
    fd_step: float | None = 1e-3,
    posture_tol: float = DEFAULT_POSTURE_TOL,
) -> dict[str, Any]:
    """Sweep one coordinate; compute L and r (and FD check) at every sample.

    `values` and `fixed_posture` are in the coordinates' native units (rad/m).
    Returns tidy row lists ready to be written as CSV.
    """
    if sweep_coordinate in fixed_posture:
        raise InvalidInputError(f"{sweep_coordinate} is both swept and fixed.")
    ctl = PostureController(lm)
    sweep_c = get_coordinate(lm.model, sweep_coordinate)
    sweep_mt = motion_type(sweep_c)
    mus = {m: get_muscle(lm.model, m) for m in muscles}
    crd = {c: get_coordinate(lm.model, c) for c in moment_arm_coordinates}

    samples, length_rows, arm_rows, posture_rows, warnings = [], [], [], [], []

    def lengths_at(posture: dict[str, float]) -> tuple[dict[str, float], PostureReport]:
        rep = ctl.apply(posture)
        return {m: float(mu.getLength(ctl.state)) for m, mu in mus.items()}, rep

    for i, v in enumerate(values):
        posture = dict(fixed_posture)
        posture[sweep_coordinate] = float(v)
        base_L, rep = lengths_at(posture)
        arms = {
            (m, c): float(mu.computeMomentArm(ctl.state, co))
            for m, mu in mus.items()
            for c, co in crd.items()
        }
        sample = {
            "index": i,
            "value": float(v),
            "max_posture_deviation": rep.max_deviation,
            "worst_coordinate": rep.worst_coordinate,
        }
        if sweep_mt == "rotational":
            sample["value_deg"] = math.degrees(v)
        samples.append(sample)
        if rep.max_deviation > posture_tol:
            warnings.append(
                f"sample {i}: posture deviation {rep.max_deviation:.3g} on {rep.worst_coordinate} exceeds {posture_tol:g}"
            )
        for name, val in rep.achieved.items():
            posture_rows.append({
                "sample": i,
                "coordinate": name,
                "requested": posture.get(name, ctl.defaults[name]) if name not in ctl.dependent else None,
                "achieved": val,
                "role": "swept" if name == sweep_coordinate else (
                    "dependent" if name in ctl.dependent else (
                        "locked" if name in ctl.locked else (
                            "fixed" if name in fixed_posture else "default"))),
            })
        for m, L in base_L.items():
            length_rows.append({"sample": i, "muscle": m, "musculotendon_length_m": L})

        # Finite-difference check, one perturbation set per coordinate (all muscles at once).
        fd: dict[tuple[str, str], tuple[float, str]] = {}
        if fd_step:
            for c, co in crd.items():
                q = posture.get(c, ctl.defaults[c])
                if c in ctl.locked or c in ctl.dependent:
                    continue
                scheme, stencil = _fd_points(q, fd_step, float(co.getRangeMin()), float(co.getRangeMax()))
                acc = {m: 0.0 for m in mus}
                for off, w in stencil:
                    if off == 0.0:
                        Ls = base_L
                    else:
                        p2 = dict(posture)
                        p2[c] = q + off
                        Ls, _ = lengths_at(p2)
                    for m in mus:
                        acc[m] += w * Ls[m]
                for m in mus:
                    fd[(m, c)] = (-acc[m], scheme)  # r = -dL/dq
        for (m, c), r in arms.items():
            row = {"sample": i, "muscle": m, "coordinate": c, "moment_arm_m": r}
            if (m, c) in fd:
                r_fd, scheme = fd[(m, c)]
                row.update({"moment_arm_fd_m": r_fd, "fd_scheme": scheme, "abs_diff_m": abs(r - r_fd)})
            arm_rows.append(row)

    return {
        "sweep_coordinate": sweep_coordinate,
        "sweep_motion_type": sweep_mt,
        "samples": samples,
        "lengths": length_rows,
        "moment_arms": arm_rows,
        "posture": posture_rows,
        "warnings": warnings,
        "locked_coordinates": sorted(ctl.locked),
        "dependent_coordinates": sorted(ctl.dependent),
    }
