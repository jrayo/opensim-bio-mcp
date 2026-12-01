"""Load and inspect an OpenSim model. Read-only: nothing here modifies the file.

Units: OpenSim's internal units are SI. Rotational coordinates are radians,
translational coordinates metres (documented in Coordinate.h). Degrees are
reported alongside radians for convenience only; computations use radians.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from opensim_bio_mcp.core.opensim_import import import_opensim
from opensim_bio_mcp.errors import ExecutionError, InvalidInputError

MOTION_TYPES = {0: "undefined", 1: "rotational", 2: "translational", 3: "coupled"}
NATIVE_UNIT = {"rotational": "rad", "translational": "m", "coupled": "unknown", "undefined": "unknown"}

SECTIONS = ("summary", "bodies", "joints", "coordinates", "muscles", "markers", "constraints")


# Model.assemble() is an optimizer: it tracks every free coordinate's requested
# value as a weighted goal and stops when the goal cost is below
# `assembly_accuracy`. At OpenSim's default (1e-9) independent coordinates
# drift by up to 9.5e-6 rad whenever a coupler constraint must be re-solved
# (measured on Rajagopal2016, OpenSim 4.6, osx-arm64). Drift scales as
# ~0.3*sqrt(accuracy); 1e-13 gives <= 9e-8 rad at ~2x the assembly cost.
# In-memory solver setting only (the model file is untouched); recorded in
# every run manifest. See docs/DECISIONS.md D-015.
ASSEMBLY_ACCURACY = 1e-13


@dataclass
class LoadedModel:
    model: Any
    state: Any
    path: Path
    assembly_accuracy: float | None = None


def load_model(path: Path) -> LoadedModel:
    osim = import_opensim()
    try:
        model = osim.Model(str(path))
        model.set_assembly_accuracy(ASSEMBLY_ACCURACY)
        state = model.initSystem()
        accuracy = float(model.get_assembly_accuracy())
    except Exception as exc:
        raise ExecutionError(f"OpenSim failed to load/initialise {path.name}: {exc}") from exc
    return LoadedModel(model=model, state=state, path=Path(path), assembly_accuracy=accuracy)


# --- small SWIG helpers ------------------------------------------------------

def _vec3(v) -> list[float]:
    try:
        return [float(v.get(i)) for i in range(3)]
    except Exception:
        return [float(v[i]) for i in range(3)]


def set_contains(s, name: str) -> bool:
    """`Set.contains` with a fallback in case a binding version lacks it."""
    try:
        return bool(s.contains(name))
    except AttributeError:
        return any(s.get(i).getName() == name for i in range(s.getSize()))


def _set_items(s) -> list:
    return [s.get(i) for i in range(s.getSize())]


def _try(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def motion_type(coord) -> str:
    return MOTION_TYPES.get(int(coord.getMotionType()), "undefined")


# --- inspectors --------------------------------------------------------------

def coordinate_info(coord, state) -> dict:
    mt = motion_type(coord)
    info = {
        "name": coord.getName(),
        "joint": _try(lambda: coord.getJoint().getName()),
        "motion_type": mt,
        "unit": NATIVE_UNIT[mt],
        "default_value": float(coord.getDefaultValue()),
        "range_min": float(coord.getRangeMin()),
        "range_max": float(coord.getRangeMax()),
        "value": float(coord.getValue(state)),
        "locked": bool(coord.getLocked(state)),
        "clamped": bool(coord.getClamped(state)),
        "dependent": bool(_try(lambda: coord.isDependent(state), False)),
        "constrained": bool(_try(lambda: coord.isConstrained(state), False)),
    }
    if mt == "rotational":
        for k in ("default_value", "range_min", "range_max", "value"):
            info[f"{k}_deg"] = math.degrees(info[k])
    return info


def muscle_info(muscle, state=None) -> dict:
    info = {
        "name": muscle.getName(),
        "type": muscle.getConcreteClassName(),
        "max_isometric_force_N": float(muscle.getMaxIsometricForce()),
        "optimal_fiber_length_m": float(muscle.getOptimalFiberLength()),
        "tendon_slack_length_m": float(muscle.getTendonSlackLength()),
        "pennation_angle_at_optimal_rad": float(muscle.getPennationAngleAtOptimalFiberLength()),
        "path_type": _try(lambda: muscle.getPath().getConcreteClassName()),
        "path_point_count": _try(lambda: muscle.getGeometryPath().getPathPointSet().getSize()),
        "wrap_object_count": _try(lambda: muscle.getGeometryPath().getWrapSet().getSize()),
    }
    if state is not None:
        info["musculotendon_length_m"] = _try(lambda: float(muscle.getLength(state)))
    return info


def inspect_model(lm: LoadedModel, sections: list[str] | None = None) -> dict:
    sections = list(sections or SECTIONS)
    unknown = sorted(set(sections) - set(SECTIONS))
    if unknown:
        raise InvalidInputError(f"Unknown sections {unknown}; choose from {list(SECTIONS)}")
    m, s = lm.model, lm.state
    m.realizePosition(s)
    out: dict[str, Any] = {}

    if "summary" in sections:
        out["summary"] = {
            "name": m.getName(),
            "file": lm.path.name,
            "num_bodies": m.getBodySet().getSize(),
            "num_joints": m.getJointSet().getSize(),
            "num_coordinates": m.getCoordinateSet().getSize(),
            "num_muscles": m.getMuscles().getSize(),
            "num_markers": m.getMarkerSet().getSize(),
            "num_constraints": m.getConstraintSet().getSize(),
            "num_forces": m.getForceSet().getSize(),
            "gravity_m_s2": _try(lambda: _vec3(m.getGravity())),
            "length_units": _try(lambda: m.getLengthUnits().getAbbreviation()),
            "force_units": _try(lambda: m.getForceUnits().getAbbreviation()),
            "num_state_variables": _try(lambda: m.getNumStateVariables()),
            "units_note": "Internal units are SI: rotational coordinates in rad, translational in m.",
        }
    if "bodies" in sections:
        out["bodies"] = [
            {
                "name": b.getName(),
                "mass_kg": float(b.getMass()),
                "mass_center_m": _try(lambda b=b: _vec3(b.getMassCenter())),
            }
            for b in _set_items(m.getBodySet())
        ]
    if "joints" in sections:
        out["joints"] = [
            {
                "name": j.getName(),
                "type": j.getConcreteClassName(),
                "parent_frame": _try(lambda j=j: j.getParentFrame().findBaseFrame().getName()),
                "child_frame": _try(lambda j=j: j.getChildFrame().findBaseFrame().getName()),
                "coordinates": [j.get_coordinates(i).getName() for i in range(j.numCoordinates())],
            }
            for j in _set_items(m.getJointSet())
        ]
    if "coordinates" in sections:
        out["coordinates"] = [coordinate_info(c, s) for c in _set_items(m.getCoordinateSet())]
    if "muscles" in sections:
        out["muscles"] = [muscle_info(mu, s) for mu in _set_items(m.getMuscles())]
    if "markers" in sections:
        out["markers"] = [
            {
                "name": mk.getName(),
                "parent_frame": _try(lambda mk=mk: mk.getParentFrameName()),
                "location_m": _try(lambda mk=mk: _vec3(mk.get_location())),
            }
            for mk in _set_items(m.getMarkerSet())
        ]
    if "constraints" in sections:
        out["constraints"] = [
            {
                "name": c.getName(),
                "type": c.getConcreteClassName(),
                "enforced": _try(lambda c=c: bool(c.isEnforced(s))),
            }
            for c in _set_items(m.getConstraintSet())
        ]
    return out


def coordinate_names(lm: LoadedModel) -> list[str]:
    return [c.getName() for c in _set_items(lm.model.getCoordinateSet())]


def muscle_names(lm: LoadedModel) -> list[str]:
    return [mu.getName() for mu in _set_items(lm.model.getMuscles())]
