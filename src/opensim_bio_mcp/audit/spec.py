"""Audit specification, schema version ``opensim-mcp/audit/v1`` (design: docs/design/model-audit.md).

An audit sweeps each listed coordinate over a grid from each reference posture and checks OpenSim's
own muscle-path quantities for self-consistency. The spec is an immutable input, like an experiment
spec: a changed audit gets a new spec with a new id.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, field_validator, model_validator

from opensim_bio_mcp.errors import ExperimentValidationError
from opensim_bio_mcp.experiments.schema import (
    MAX_ASSEMBLIES,
    MAX_SAMPLES,
    SLUG,
    CoordinateValue,
    ModelRef,
    Unit,
    _Strict,
)

# Same frozen prefix as the other formats (D-023); a new format gets a new name, not a new prefix.
AUDIT_SCHEMA_ID = "opensim-mcp/audit/v1"

CheckId = Literal[
    "inventory",
    "moment_arm_consistency",
    "uncrossed_coordinate_moment_arm",
    "wrap_arc_chord",
    "path_continuity",
]
ALL_CHECKS: tuple[str, ...] = CheckId.__args__  # type: ignore[attr-defined]

# One base evaluation plus a two-step finite difference (h and k*h), two evaluations each.
ASSEMBLIES_PER_SAMPLE = 5


class ReferencePosture(_Strict):
    id: str = Field(pattern=SLUG)
    description: str = ""
    values: list[CoordinateValue] = Field(default_factory=list)


class CoordinateRange(_Strict):
    start: float
    stop: float
    unit: Unit

    @field_validator("start", "stop")
    @classmethod
    def _finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("must be finite")
        return v

    @model_validator(mode="after")
    def _ordered(self) -> "CoordinateRange":
        if not self.stop > self.start:
            raise ValueError("stop must be greater than start")
        return self


class FdStep(_Strict):
    value: float = Field(1e-3, gt=0)
    unit: Literal["rad", "deg"] = "rad"
    second_step_factor: float = Field(
        2.0, gt=0,
        description=("second FD step = factor * value; |r_fd(h) - r_fd(k h)| estimates the FD uncertainty. "
                     "Default 2 (D-027): with k = 0.1 the estimate measured assembly noise amplified at the small "
                     "step, not truncation."))

    @field_validator("second_step_factor")
    @classmethod
    def _not_one(cls, v: float) -> float:
        if abs(v - 1.0) < 1e-9:
            raise ValueError("must differ from 1")
        return v


class Tolerances(_Strict):
    moment_arm_abs_m: float = Field(1e-4, gt=0, description="A1/A2: |r_solver - (-dL/dq)| or |r| limit (D-008)")
    wrap_chord_abs_m: float = Field(1e-6, gt=0, description="A3: allowed shortfall of a stored arc below its chord")
    continuity_length_abs_m: float = Field(
        1e-5, gt=0,
        description="A4: |dL - trapezoid prediction from -dL/dq| per step; provisional until the phase-2 review",
    )
    fd_step: FdStep = Field(default_factory=FdStep)


class AuditSpec(_Strict):
    schema_version: Literal["opensim-mcp/audit/v1"]
    id: str = Field(pattern=SLUG)
    title: str
    model: ModelRef
    muscles: Literal["all"] | list[str] = "all"
    coordinates: list[str] = Field(min_length=1, description="Coordinates to sweep (unlocked, independent)")
    reference_postures: list[ReferencePosture] = Field(min_length=1)
    samples_per_coordinate: int = Field(41, ge=3, le=MAX_SAMPLES)
    ranges: dict[str, CoordinateRange] = Field(
        default_factory=dict, description="Per-coordinate sweep range; default is the coordinate's range limits"
    )
    checks: list[CheckId] = Field(default_factory=lambda: list(ALL_CHECKS), min_length=1)
    tolerances: Tolerances = Field(default_factory=Tolerances)
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _cross_checks(self) -> "AuditSpec":
        if len(set(self.coordinates)) != len(self.coordinates):
            raise ValueError("coordinates must be unique")
        ids = [p.id for p in self.reference_postures]
        if len(ids) != len(set(ids)):
            raise ValueError("reference posture ids must be unique")
        extra = set(self.ranges) - set(self.coordinates)
        if extra:
            raise ValueError(f"ranges given for coordinates that are not swept: {sorted(extra)}")
        if isinstance(self.muscles, list) and (not self.muscles or len(set(self.muscles)) != len(self.muscles)):
            raise ValueError("muscles must be 'all' or a non-empty list of unique names")
        if "inventory" not in self.checks:
            raise ValueError("'inventory' is required: the other checks use the spanned coordinates it computes")
        if self.assembly_budget() > MAX_ASSEMBLIES:
            raise ValueError(
                f"estimated {self.assembly_budget()} assemblies exceeds the limit of {MAX_ASSEMBLIES}; "
                "reduce coordinates, samples or reference postures"
            )
        return self

    def assembly_budget(self) -> int:
        """Assemblies for the sweeps (design section 7). Muscle count does not matter."""
        return len(self.coordinates) * self.samples_per_coordinate * len(self.reference_postures) * ASSEMBLIES_PER_SAMPLE

    def grid(self, coordinate: str, lo_native: float, hi_native: float, motion_type: str) -> list[float]:
        """Inclusive, evenly spaced grid in native units."""
        from opensim_bio_mcp.experiments.schema import to_native

        n = self.samples_per_coordinate - 1
        r = self.ranges.get(coordinate)
        if r is not None:
            # grid in the spec's unit, then converted (same arithmetic as experiment sweeps)
            return [to_native(r.start + k * (r.stop - r.start) / n, r.unit, motion_type) for k in range(n + 1)]
        return [lo_native + k * (hi_native - lo_native) / n for k in range(n + 1)]


def load_audit_spec(path: Path) -> tuple[AuditSpec, dict]:
    try:
        raw = json.loads(Path(path).read_text("utf-8"))
    except json.JSONDecodeError as exc:
        raise ExperimentValidationError(f"{Path(path).name} is not valid JSON: {exc}") from exc
    return parse_audit_spec(raw), raw


def parse_audit_spec(raw: dict) -> AuditSpec:
    try:
        return AuditSpec.model_validate(raw)
    except ValidationError as exc:
        problems = [f"{'.'.join(str(p) for p in e['loc']) or '<root>'}: {e['msg']}" for e in exc.errors()]
        raise ExperimentValidationError("Audit spec failed schema validation", problems) from None


def audit_json_schema() -> dict:
    return AuditSpec.model_json_schema()
