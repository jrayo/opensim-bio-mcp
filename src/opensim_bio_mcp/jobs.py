"""Allowlisted jobs: the only operations the worker process will execute.

Each job takes JSON-serialisable arguments and returns a JSON-serialisable
dict. Jobs run in-process when called directly (library/CLI use) or inside
the isolated worker (MCP use, see ``worker.py``). There is no job that runs
arbitrary code or shell commands.
"""

from __future__ import annotations

import math
from typing import Any, Callable

from opensim_bio_mcp.core.opensim_import import import_opensim, opensim_available, opensim_version
from opensim_bio_mcp.core.provenance import platform_info, software_versions
from opensim_bio_mcp.core.workspace import Workspace
from opensim_bio_mcp.errors import InvalidInputError
from opensim_bio_mcp.models.inspection import inspect_model, load_model, motion_type
from opensim_bio_mcp.models.registry import resolve_model


def job_environment(ws: Workspace, **_: Any) -> dict:
    ok, err = opensim_available()
    info = {
        "opensim_available": ok,
        "opensim_import_error": err,
        "opensim_version": opensim_version() if ok else None,
        "software": software_versions(include_opensim=False),
        "platform": platform_info(),
        "workspace": str(ws.root),
    }
    if ok:
        osim = import_opensim()
        info["opensim_module_path"] = getattr(osim, "__file__", None)
        info["moco_available"] = hasattr(osim, "MocoStudy")
    return info


def job_inspect_model(ws: Workspace, *, model: str, sections: list[str] | None = None) -> dict:
    rm = resolve_model(ws, model)
    lm = load_model(rm.path)
    out = inspect_model(lm, sections)
    out["model_reference"] = rm.to_dict(ws)
    out["opensim_version"] = opensim_version()
    return out


def job_muscle_geometry(
    ws: Workspace,
    *,
    model: str,
    posture: list[dict],
    muscles: list[str],
    coordinates: list[str],
) -> dict:
    """Lengths and moment arms at one posture. Posture values carry units."""
    from opensim_bio_mcp.analysis.geometry import evaluate_at_posture, get_coordinate

    rm = resolve_model(ws, model)
    lm = load_model(rm.path)
    native: dict[str, float] = {}
    for item in posture:
        c = get_coordinate(lm.model, item["coordinate"])
        mt, unit, v = motion_type(c), item["unit"], float(item["value"])
        if mt == "rotational" and unit == "deg":
            v = math.radians(v)
        elif not ((mt == "rotational" and unit == "rad") or (mt == "translational" and unit == "m")):
            raise InvalidInputError(f"{item['coordinate']}: unit {unit} invalid for {mt} coordinate")
        native[item["coordinate"]] = v
    res = evaluate_at_posture(lm, native, muscles, coordinates)
    rep = res["posture"]
    return {
        "model_reference": rm.to_dict(ws),
        "opensim_version": opensim_version(),
        "classification": "simulated (computed by OpenSim from model geometry)",
        "musculotendon_length_m": res["lengths_m"],
        "moment_arm_m": res["moment_arms_m"],
        "posture": {
            "requested_native": rep.requested,
            "max_deviation": rep.max_deviation,
            "worst_coordinate": rep.worst_coordinate,
            "dependent_coordinates": rep.dependent,
        },
        "conventions": "SI units; r positive = tension produces positive generalized force on the coordinate",
    }


def job_validate_experiment(ws: Workspace, *, spec_path: str) -> dict:
    from opensim_bio_mcp.experiments.runner import validate_experiment

    return validate_experiment(ws, spec_path, with_model=True)


def job_run_experiment(ws: Workspace, *, spec_path: str) -> dict:
    from opensim_bio_mcp.experiments.runner import run_experiment

    return run_experiment(ws, spec_path)


JOBS: dict[str, Callable[..., dict]] = {
    "environment": job_environment,
    "inspect_model": job_inspect_model,
    "muscle_geometry": job_muscle_geometry,
    "validate_experiment": job_validate_experiment,
    "run_experiment": job_run_experiment,
}
