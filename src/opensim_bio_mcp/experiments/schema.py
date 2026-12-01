"""Experiment specification, schema version ``opensim-mcp/experiment/v1``.

A specification is an *input*: it is immutable once a run starts (the runner
copies and hashes it). Execution status, warnings and results live in the run
directory, never in the spec.

v1 supports one experiment kind, ``coordinate_sweep_muscle_geometry``: sweep
one coordinate, under one or more named conditions (fixed postures of other
coordinates), and compute musculotendon lengths and moment arms.

Static validation (this module) needs no OpenSim. Model-aware validation
(coordinates exist, values inside ranges, nothing locked/dependent is set)
lives in ``experiments.runner.validate_against_model``.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from opensim_bio_mcp.errors import ExperimentValidationError

# Format identifiers ("opensim-mcp/...") predate the package rename (D-023) and are frozen:
# existing specs and run manifests carry them. A new format gets a new version, not a new prefix.
SCHEMA_ID = "opensim-mcp/experiment/v1"
Unit = Literal["deg", "rad", "m"]
SLUG = r"^[a-z0-9][a-z0-9_\-]{1,63}$"

MAX_SAMPLES = 2001
MAX_MUSCLES = 100
MAX_ASSEMBLIES = 50_000  # budget guard: larger runs need an explicit, separate approval path


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CoordinateValue(_Strict):
    coordinate: str
    value: float
    unit: Unit

    @field_validator("value")
    @classmethod
    def _finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("must be finite")
        return v


class Sweep(_Strict):
    coordinate: str
    unit: Unit
    start: float
    stop: float
    step: float = Field(gt=0)

    def values(self) -> list[float]:
        """Inclusive grid start, start+step, ..., stop (in `unit`)."""
        span = self.stop - self.start
        n = round(span / self.step)
        if n < 0 or abs(self.start + n * self.step - self.stop) > 1e-9 * max(1.0, abs(self.step)):
            raise ValueError(
                f"stop={self.stop} is not reachable from start={self.start} in steps of {self.step}"
            )
        return [self.start + k * self.step for k in range(n + 1)]

    @model_validator(mode="after")
    def _grid(self) -> "Sweep":
        vals = self.values()
        if len(vals) > MAX_SAMPLES:
            raise ValueError(f"{len(vals)} samples exceeds the limit of {MAX_SAMPLES}")
        return self


class Condition(_Strict):
    id: str = Field(pattern=SLUG)
    description: str
    fixed_posture: list[CoordinateValue] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique(self) -> "Condition":
        names = [c.coordinate for c in self.fixed_posture]
        if len(names) != len(set(names)):
            raise ValueError(f"condition {self.id}: a coordinate is fixed twice")
        return self


class Outputs(_Strict):
    muscles: list[str] = Field(min_length=1, max_length=MAX_MUSCLES)
    moment_arm_coordinates: list[str] = Field(min_length=1)
    musculotendon_length: bool = True
    muscle_groups: dict[str, list[str]] = Field(
        default_factory=dict, description="Optional grouping used only for plot panels."
    )

    @model_validator(mode="after")
    def _consistent(self) -> "Outputs":
        if len(self.muscles) != len(set(self.muscles)):
            raise ValueError("muscles contains duplicates")
        listed = set(self.muscles)
        for g, members in self.muscle_groups.items():
            extra = set(members) - listed
            if extra:
                raise ValueError(f"muscle group '{g}' lists muscles not in outputs.muscles: {sorted(extra)}")
        return self


class InvarianceCheck(_Strict):
    """Automated criterion: a quantity must not change across conditions.

    Example: a monoarticular knee muscle's length must be identical whether the
    hip is flexed or not. Failing it means a modelling or software error.
    """

    id: str = Field(pattern=SLUG)
    description: str
    quantity: Literal["musculotendon_length", "moment_arm"]
    coordinate: str | None = None
    muscles: list[str] = Field(min_length=1)
    across_conditions: list[str] = Field(min_length=2)
    abs_tol_m: float = Field(gt=0)

    @model_validator(mode="after")
    def _coord(self) -> "InvarianceCheck":
        if self.quantity == "moment_arm" and not self.coordinate:
            raise ValueError(f"{self.id}: moment_arm invariance needs `coordinate`")
        return self


class Verification(_Strict):
    finite_difference: bool = True
    fd_step: float = Field(1e-3, gt=0)
    fd_step_unit: Unit = "rad"
    moment_arm_abs_tol_m: float = Field(1e-4, gt=0)
    posture_abs_tol: float = Field(1e-6, gt=0)
    invariance_checks: list[InvarianceCheck] = Field(default_factory=list)
    tolerance_rationale: str = ""


class ModelRef(_Strict):
    ref: str = Field(description="Registry id (e.g. 'rajagopal2016') or workspace-relative .osim path")
    expected_sha256: str | None = Field(
        None, description="Optional: fail if the resolved model's sha256 differs."
    )


class ExperimentSpec(_Strict):
    schema_version: Literal["opensim-mcp/experiment/v1"]
    id: str = Field(pattern=SLUG)
    kind: Literal["coordinate_sweep_muscle_geometry"]
    title: str
    research_question: str
    hypothesis: str | None = None
    hypothesis_status: Literal["none", "exploratory", "pre_registered"] = "exploratory"
    model: ModelRef
    dependent_variables: list[str]
    controlled_variables: list[str]
    unspecified_coordinates: Literal["model_default"] = "model_default"
    sweep: Sweep
    conditions: list[Condition] = Field(min_length=1)
    outputs: Outputs
    verification: Verification = Field(default_factory=Verification)
    conventions: list[str] = Field(default_factory=list)
    expected_outputs: list[str] = Field(default_factory=list)
    validation_criteria: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)
    random_seed: None = Field(None, description="v1 computations are deterministic; no seed is used.")

    @model_validator(mode="after")
    def _cross_checks(self) -> "ExperimentSpec":
        ids = [c.id for c in self.conditions]
        if len(ids) != len(set(ids)):
            raise ValueError("condition ids must be unique")
        for c in self.conditions:
            if any(fp.coordinate == self.sweep.coordinate for fp in c.fixed_posture):
                raise ValueError(f"condition {c.id} fixes the swept coordinate {self.sweep.coordinate}")
        for chk in self.verification.invariance_checks:
            missing = set(chk.across_conditions) - set(ids)
            if missing:
                raise ValueError(f"invariance check {chk.id}: unknown conditions {sorted(missing)}")
            extra = set(chk.muscles) - set(self.outputs.muscles)
            if extra:
                raise ValueError(f"invariance check {chk.id}: muscles not in outputs {sorted(extra)}")
            if chk.coordinate and chk.coordinate not in self.outputs.moment_arm_coordinates:
                raise ValueError(f"invariance check {chk.id}: {chk.coordinate} not in moment_arm_coordinates")
        budget = self.assembly_budget()
        if budget > MAX_ASSEMBLIES:
            raise ValueError(
                f"estimated {budget} assemblies exceeds the limit of {MAX_ASSEMBLIES}; split the experiment"
            )
        return self

    def assembly_budget(self) -> int:
        per_sample = 1 + (3 * len(self.outputs.moment_arm_coordinates) if self.verification.finite_difference else 0)
        return len(self.sweep.values()) * len(self.conditions) * per_sample

    def independent_variables(self) -> list[str]:
        iv = [f"{self.sweep.coordinate} ({self.sweep.start}..{self.sweep.stop} {self.sweep.unit}, step {self.sweep.step})"]
        if len(self.conditions) > 1:
            iv.append("condition: " + ", ".join(c.id for c in self.conditions))
        return iv


def load_spec(path: Path) -> tuple[ExperimentSpec, dict]:
    """Parse and statically validate a spec file. Returns (spec, raw_json)."""
    try:
        raw = json.loads(Path(path).read_text("utf-8"))
    except json.JSONDecodeError as exc:
        raise ExperimentValidationError(f"{path.name} is not valid JSON: {exc}") from exc
    return parse_spec(raw), raw


def parse_spec(raw: dict) -> ExperimentSpec:
    try:
        return ExperimentSpec.model_validate(raw)
    except ValidationError as exc:
        problems = [f"{'.'.join(str(p) for p in e['loc']) or '<root>'}: {e['msg']}" for e in exc.errors()]
        raise ExperimentValidationError("Experiment spec failed schema validation", problems) from None


def json_schema() -> dict:
    return ExperimentSpec.model_json_schema()


def to_native(value: float, unit: str, motion_type: str) -> float:
    """Convert a spec value to the coordinate's native OpenSim unit."""
    if motion_type == "rotational":
        if unit == "deg":
            return math.radians(value)
        if unit == "rad":
            return value
    elif motion_type == "translational" and unit == "m":
        return value
    raise ExperimentValidationError(f"unit '{unit}' is not valid for a {motion_type} coordinate")
