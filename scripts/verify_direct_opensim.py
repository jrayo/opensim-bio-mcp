#!/usr/bin/env python
"""Independent re-computation of a run using only the raw OpenSim Python API.

This script deliberately does NOT import opensim_bio_mcp's analysis code. It
re-creates every posture the naive way (Coordinate.setValue with OpenSim's
default enforceConstraints=True, one coordinate at a time, from a freshly
initialised state) and compares musculotendon lengths and moment arms with a
run's CSV files. Agreement shows the MCP/worker/runner pipeline reports what
OpenSim computes; it says nothing about biomechanical validity.

Usage:
    python scripts/verify_direct_opensim.py <workspace>/runs/<exp>/<run_id> [--tol 1e-7] [--every 5]
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from collections import defaultdict
from pathlib import Path

import opensim as osim


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--tol", type=float, default=1e-7, help="abs tolerance in m (default 1e-7)")
    ap.add_argument("--every", type=int, default=1, help="check every Nth sample (default all)")
    a = ap.parse_args()

    run = a.run_dir.resolve()
    spec = json.loads((run / "spec.json").read_text())
    manifest = json.loads((run / "manifest.json").read_text())
    ws_root = run.parents[2]
    model_path = ws_root / manifest["model"]["path"]

    # OpenSim's logger writes to the process stdout; keep stdout for the JSON result.
    real_stdout = os.dup(1)
    os.dup2(2, 1)

    model = osim.Model(str(model_path))
    # Use the assembly accuracy the run recorded (a solver setting, not a model
    # property; see docs/DECISIONS.md D-015). Runs without it used OpenSim's default.
    accuracy = manifest.get("numerics", {}).get("assembly_accuracy")
    if accuracy is not None:
        model.set_assembly_accuracy(float(accuracy))
    s0 = model.initSystem()

    def fresh_state():
        try:
            return osim.State(s0)  # copy of the default state
        except Exception:
            return model.initSystem()
    coords = model.getCoordinateSet()
    muscles = model.getMuscles()
    sweep = spec["sweep"]

    def native(value, unit):
        return math.radians(value) if unit == "deg" else value

    lengths = defaultdict(dict)
    with open(run / "lengths.csv") as f:
        for r in csv.DictReader(f):
            lengths[(r["condition"], int(r["sample"]))][r["muscle"]] = float(r["musculotendon_length_m"])
    arms = defaultdict(dict)
    with open(run / "moment_arms.csv") as f:
        for r in csv.DictReader(f):
            arms[(r["condition"], int(r["sample"]))][(r["muscle"], r["coordinate"])] = float(r["moment_arm_m"])

    n = round((sweep["stop"] - sweep["start"]) / sweep["step"])
    values = [sweep["start"] + k * sweep["step"] for k in range(n + 1)]
    worst_L = worst_r = 0.0
    checked = 0
    for cond in spec["conditions"]:
        for i, v in enumerate(values):
            if i % a.every:
                continue
            state = fresh_state()  # default state each time; no memory of previous postures
            for fp in cond["fixed_posture"]:
                coords.get(fp["coordinate"]).setValue(state, native(fp["value"], fp["unit"]))
            coords.get(sweep["coordinate"]).setValue(state, native(v, sweep["unit"]))
            model.realizePosition(state)
            for m in spec["outputs"]["muscles"]:
                mu = muscles.get(m)
                worst_L = max(worst_L, abs(mu.getLength(state) - lengths[(cond["id"], i)][m]))
                for c in spec["outputs"]["moment_arm_coordinates"]:
                    r = mu.computeMomentArm(state, coords.get(c))
                    worst_r = max(worst_r, abs(r - arms[(cond["id"], i)][(m, c)]))
            checked += 1

    sys.stdout.flush()
    os.dup2(real_stdout, 1)
    ok = worst_L <= a.tol and worst_r <= a.tol
    print(json.dumps({
        "run_dir": str(run),
        "opensim_version": osim.GetVersionAndDate() if hasattr(osim, "GetVersionAndDate") else None,
        "assembly_accuracy": float(model.get_assembly_accuracy()),
        "postures_checked": checked,
        "max_abs_length_diff_m": worst_L,
        "max_abs_moment_arm_diff_m": worst_r,
        "tolerance_m": a.tol,
        "status": "pass" if ok else "fail",
    }, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
