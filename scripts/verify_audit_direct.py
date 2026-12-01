#!/usr/bin/env python
"""Independent re-computation of an audit run's sampled values with the raw OpenSim Python API.

Like scripts/verify_direct_opensim.py, this does NOT import opensim_bio_mcp. For every flagged row of
samples.csv (classification inconsistent or inconclusive) plus every Nth sample, it rebuilds the
posture the naive way (fresh default state, Coordinate.setValue with enforceConstraints=True, one
coordinate at a time), then recomputes the musculotendon length, the solver moment arm about the
swept coordinate, and -dL/dq by its own finite-difference stencil at the audit's step h. Agreement
shows the audit reports what OpenSim computes; it says nothing about biomechanical validity.

Usage:
    python scripts/verify_audit_direct.py <workspace>/runs/<audit id>/<run_id> [--tol 1e-7] [--every 10]
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from pathlib import Path

import opensim as osim


def stencil(q: float, h: float, lo: float, hi: float):
    """(offset, weight) pairs for dL/dq: central inside the range, one-sided 3-point at its ends."""
    if q - h >= lo and q + h <= hi:
        return [(h, 0.5 / h), (-h, -0.5 / h)]
    if q + 2 * h <= hi:
        return [(0.0, -1.5 / h), (h, 2.0 / h), (2 * h, -0.5 / h)]
    return [(0.0, 1.5 / h), (-h, -2.0 / h), (-2 * h, 0.5 / h)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--tol", type=float, default=1e-7, help="abs tolerance in m (default 1e-7)")
    ap.add_argument("--every", type=int, default=10, help="also check every Nth sample (default 10)")
    a = ap.parse_args()

    run = a.run_dir.resolve()
    spec = json.loads((run / "spec.json").read_text())
    manifest = json.loads((run / "manifest.json").read_text())
    model_path = run.parents[2] / manifest["model"]["path"]

    real_stdout = os.dup(1)
    os.dup2(2, 1)  # OpenSim logs to stdout; keep it for the JSON result

    model = osim.Model(str(model_path))
    accuracy = manifest.get("numerics", {}).get("assembly_accuracy")
    if accuracy is not None:
        model.set_assembly_accuracy(float(accuracy))
    s0 = model.initSystem()
    coords, muscles = model.getCoordinateSet(), model.getMuscles()
    step = spec.get("tolerances", {}).get("fd_step", {"value": 1e-3, "unit": "rad"})
    h = math.radians(step["value"]) if step["unit"] == "deg" else step["value"]
    postures = {p["id"]: p["values"] for p in spec["reference_postures"]}

    def state_at(pid: str, coord: str, value: float):
        s = osim.State(s0)
        for cv in postures[pid]:
            if cv["coordinate"] == coord:
                continue
            v = math.radians(cv["value"]) if cv["unit"] == "deg" else cv["value"]
            coords.get(cv["coordinate"]).setValue(s, v)
        coords.get(coord).setValue(s, value)
        model.realizePosition(s)
        return s

    with open(run / "samples.csv") as f:
        rows = [r for r in csv.DictReader(f)
                if r["audited"] == "True" and (r["classification"] in ("inconsistent", "inconclusive")
                                               or int(r["sample"]) % a.every == 0)]
    worst = {"length": 0.0, "solver": 0.0, "fd": 0.0}
    cache: dict = {}
    for r in rows:
        key = (r["posture"], r["coordinate"], r["sample"])
        c, q, m = r["coordinate"], float(r["value"]), r["muscle"]
        co = coords.get(c)
        if key not in cache:
            cache[key] = state_at(r["posture"], c, q)
        s = cache[key]
        mu = muscles.get(m)
        worst["length"] = max(worst["length"], abs(mu.getLength(s) - float(r["length_m"])))
        worst["solver"] = max(worst["solver"], abs(mu.computeMomentArm(s, co) - float(r["moment_arm_solver_m"])))
        dl = 0.0
        for off, w in stencil(q, h, co.getRangeMin(), co.getRangeMax()):
            sk = (r["posture"], c, round(q + off, 15))
            if sk not in cache:
                cache[sk] = state_at(r["posture"], c, q + off)
            dl += w * mu.getLength(cache[sk])
        worst["fd"] = max(worst["fd"], abs(-dl - float(r["moment_arm_fd_h_m"])))

    sys.stdout.flush()
    os.dup2(real_stdout, 1)
    ok = all(v <= a.tol for v in worst.values())
    print(json.dumps({
        "run_dir": str(run),
        "opensim_version": osim.GetVersionAndDate(),
        "assembly_accuracy": float(model.get_assembly_accuracy()),
        "rows_checked": len(rows),
        "rows_flagged_in_run": sum(1 for r in rows if r["classification"] in ("inconsistent", "inconclusive")),
        "max_abs_length_diff_m": worst["length"],
        "max_abs_solver_moment_arm_diff_m": worst["solver"],
        "max_abs_fd_moment_arm_diff_m": worst["fd"],
        "tolerance_m": a.tol,
        "status": "pass" if ok else "fail",
    }, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
