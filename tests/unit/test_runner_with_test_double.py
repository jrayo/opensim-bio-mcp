"""End-to-end runner plumbing against the analytic TEST DOUBLE."""

import copy
import csv
import json

from opensim_bio_mcp.experiments.runner import run_experiment, validate_experiment
from tests.conftest import TOY_SPEC


def _read(p):
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


def test_run_writes_complete_artifacts(fake_opensim, toy_workspace):
    ws, spec_path = toy_workspace
    res = run_experiment(ws, "experiments/toy.json")
    assert res["status"] == "succeeded", res
    run = ws.root / res["run_dir"]
    for name in ("spec.json", "manifest.json", "model_snapshot.json", "lengths.csv", "moment_arms.csv",
                 "posture.csv", "verification.json", "REPRODUCE.md",
                 "figures/musculotendon_length.png", "figures/moment_arm_knee.png",
                 "figures/moment_arm_fd_residual.png"):
        assert (run / name).is_file(), name
    assert (run / "spec.json").read_bytes() == spec_path.read_bytes()
    man = json.loads((run / "manifest.json").read_text())
    assert man["software"]["opensim"].startswith("0.0-TEST-DOUBLE")  # fake is visible in provenance
    assert man["model"]["pinned_to_upstream"] is False
    assert set(man["artifacts"]) >= {"lengths.csv", "moment_arms.csv", "figures/moment_arm_knee.png"}
    checks = {c["id"]: c["status"] for c in json.loads((run / "verification.json").read_text())["checks"]}
    assert checks == {"model_integrity": "recorded", "posture_held": "pass",
                      "moment_arm_fd_agreement": "pass", "muscle_spans_coordinate": "pass",
                      "vas-invariant": "pass"}
    lengths = _read(run / "lengths.csv")
    assert len(lengths) == 13 * 2 * 3
    assert lengths[0]["sweep_value_deg"] == "0.0"


def test_reruns_never_overwrite_and_are_identical(fake_opensim, toy_workspace):
    ws, _ = toy_workspace
    a = run_experiment(ws, "experiments/toy.json", make_figures=False)
    b = run_experiment(ws, "experiments/toy.json", make_figures=False)
    assert a["run_dir"] != b["run_dir"]
    for t in ("lengths.csv", "moment_arms.csv", "posture.csv"):
        assert (ws.root / a["run_dir"] / t).read_bytes() == (ws.root / b["run_dir"] / t).read_bytes()


def test_failed_check_is_reported_not_hidden(fake_opensim, toy_workspace):
    ws, _ = toy_workspace
    spec = copy.deepcopy(TOY_SPEC)
    spec["id"] = "toy-bad-sign"
    spec["outputs"] = {"muscles": ["vas", "bad_sign"], "moment_arm_coordinates": ["knee"]}
    (ws.experiments_dir / "bad.json").write_text(json.dumps(spec))
    res = run_experiment(ws, "experiments/bad.json", make_figures=False)
    assert res["status"] == "completed_with_failed_checks"
    assert "moment_arm_fd_agreement" in res["failed_checks"]


def test_model_aware_validation_failure_gives_failed_manifest(fake_opensim, toy_workspace):
    ws, _ = toy_workspace
    spec = copy.deepcopy(TOY_SPEC)
    spec["id"] = "toy-invalid"
    spec["sweep"] = {"coordinate": "knee", "unit": "deg", "start": 0, "stop": 150, "step": 10}  # beyond range
    spec["conditions"][0]["fixed_posture"].append({"coordinate": "knee_beta", "value": 1, "unit": "deg"})
    spec["outputs"] = {"muscles": ["vas", "missing_muscle"], "moment_arm_coordinates": ["knee"]}
    spec["verification"]["invariance_checks"] = []
    (ws.experiments_dir / "inv.json").write_text(json.dumps(spec))
    v = validate_experiment(ws, "experiments/inv.json")
    assert v["model_valid"] is False
    joined = " | ".join(v["problems"])
    assert "outside" in joined and "dependent" in joined and "missing_muscle" in joined
    res = run_experiment(ws, "experiments/inv.json")
    assert res["status"] == "failed" and res["error"]["code"] == "experiment_invalid"
    assert not (ws.root / res["run_dir"] / "lengths.csv").exists()
