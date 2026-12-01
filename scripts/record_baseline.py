#!/usr/bin/env python
"""Record a regression baseline from a REAL, human-reviewed run.

    python scripts/record_baseline.py <workspace>/runs/<exp>/<run_id> [--every 5] [--tol 1e-9]

Refuses runs that did not succeed or that were produced by the test double.
Writes tests/regression/baselines/<experiment_id>.json with provenance.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--every", type=int, default=5)
    ap.add_argument("--tol", type=float, default=1e-9, help="abs tolerance for same-version reruns (m)")
    a = ap.parse_args()
    run = a.run_dir.resolve()
    man = json.loads((run / "manifest.json").read_text())
    if man["status"] != "succeeded":
        sys.exit(f"refusing: run status is {man['status']}")
    if "TEST-DOUBLE" in str(man["software"].get("opensim")):
        sys.exit("refusing: run was produced by the test double")
    if not man["model"].get("registry_id"):
        sys.exit("refusing: baselines must use a pinned registry model")
    picked = {}
    with open(run / "moment_arms.csv") as f:
        for r in csv.DictReader(f):
            if int(r["sample"]) % a.every == 0:
                picked["|".join((r["condition"], r["sample"], r["muscle"], r["coordinate"]))] = float(r["moment_arm_m"])
    out = {
        "experiment_id": man["experiment_id"],
        "model_id": man["model"]["registry_id"],
        "model_sha256": man["model"]["sha256"],
        "recorded_from_run": man["run_id"],
        "software": man["software"],
        "platform": man["platform"],
        "abs_tol_m": a.tol,
        "note": "Same OpenSim version/platform expected to reproduce bit-for-bit; widen tol only with a documented reason.",
        "spec": json.loads((run / "spec.json").read_text()),
        "moment_arm_m": picked,
    }
    dest = REPO / "tests" / "regression" / "baselines" / f"{man['experiment_id']}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2) + "\n")
    print(f"wrote {dest} ({len(picked)} values)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
