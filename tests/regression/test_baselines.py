"""Regression against baselines recorded from real, reviewed OpenSim runs.

No baseline is shipped yet: baselines must come from an actual execution on a
documented environment, reviewed by a human, then recorded with
`python scripts/record_baseline.py <run_dir>`. Until then these tests skip.
Values are never typed in by hand.
"""

import csv
import json
from pathlib import Path

import pytest

BASELINES = Path(__file__).parent / "baselines"
pytestmark = pytest.mark.opensim


def _baselines():
    return sorted(BASELINES.glob("*.json")) if BASELINES.is_dir() else []


@pytest.mark.skipif(not _baselines(), reason="no reviewed baseline recorded yet (see module docstring)")
@pytest.mark.parametrize("path", _baselines(), ids=lambda p: p.stem)
def test_matches_baseline(path, tmp_path):
    from opensim_bio_mcp.core.workspace import Workspace
    from opensim_bio_mcp.experiments.runner import run_experiment
    from opensim_bio_mcp.models.registry import fetch_model

    base = json.loads(path.read_text())
    ws = Workspace.open(tmp_path / "ws", create=True)
    fetch_model(ws, base["model_id"])
    spec = ws.experiments_dir / "spec.json"
    spec.write_text(json.dumps(base["spec"]))
    run = run_experiment(ws, "experiments/spec.json", make_figures=False)
    assert run["status"] == "succeeded"
    rows = {}
    with open(ws.root / run["run_dir"] / "moment_arms.csv") as f:
        for r in csv.DictReader(f):
            rows[(r["condition"], r["sample"], r["muscle"], r["coordinate"])] = float(r["moment_arm_m"])
    for key, value in base["moment_arm_m"].items():
        assert rows[tuple(key.split("|"))] == pytest.approx(value, abs=base["abs_tol_m"]), key
