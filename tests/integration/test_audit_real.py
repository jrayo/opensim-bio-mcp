"""Audit golden cases against the REAL OpenSim bindings (design section 8). Skipped when unavailable.

Reference data are the run files committed in docs/evidence/d-024/ (never typed values): the knee
experiment on OpenSim 4.6 and on OpenSim main 8e2c950. The golden audit uses the same grid, postures,
muscles, step and tolerance, so its flagged A1 rows must be exactly that experiment's failing rows on
the same OpenSim build. On other builds only the build-independent assertions run.
"""

from __future__ import annotations

import csv
import json
import shutil

import pytest

from tests.conftest import REPO

pytestmark = pytest.mark.opensim

EVIDENCE = REPO / "docs" / "evidence" / "d-024"
BUILDS = {"4.6-2026-04-01-ba89560bc": EVIDENCE / "release-4.6", "4.6-2026-11-30-8e2c950": EVIDENCE / "main-8e2c950"}


@pytest.fixture(scope="module")
def golden_run(tmp_path_factory):
    from opensim_bio_mcp.audit.runner import run_audit
    from opensim_bio_mcp.core.workspace import Workspace
    from opensim_bio_mcp.models.registry import fetch_model

    import os

    root = os.environ.get("OPENSIM_BIO_MCP_TEST_WORKSPACE") or tmp_path_factory.mktemp("audit_ws")
    ws = Workspace.open(root, create=True)
    try:
        fetch_model(ws, "rajagopal2016")
    except OSError as exc:
        pytest.skip(f"cannot fetch pinned model: {exc}")
    dest = ws.experiments_dir / "audit_rajagopal2016_knee_golden" / "spec.json"
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / "experiments" / "audit_rajagopal2016_knee_golden" / "spec.json", dest)
    res = run_audit(ws, ws.relative(dest), make_figures=False)
    return ws, res, ws.root / res["run_dir"]


def _evidence_dir(opensim_version: str):
    return next((d for k, d in BUILDS.items() if k in opensim_version), None)


def test_golden_run_succeeds_and_holds_posture(golden_run):
    _, res, _ = golden_run
    assert res["status"] == "succeeded", res
    checks = {c["id"]: c["status"] for c in res["checks"]}
    assert checks["posture_held"] == "pass" and checks["model_integrity"] == "pass"


def test_golden_flags_exactly_the_experiment_failures_on_the_same_build(golden_run):
    _, res, run = golden_run
    ev = _evidence_dir(res["software"]["opensim"])
    if ev is None:
        pytest.skip(f"no committed evidence for OpenSim build {res['software']['opensim']}")
    with open(ev / "moment_arms.csv", newline="") as f:
        exp = {(r["condition"], r["sample"], r["muscle"]): r for r in csv.DictReader(f)}
    with open(run / "samples.csv", newline="") as f:
        aud = {(r["posture"], r["sample"], r["muscle"]): r for r in csv.DictReader(f)}
    assert aud.keys() == exp.keys()
    tol = 1e-4  # the experiment spec's moment_arm_abs_tol_m
    expected = {k for k, r in exp.items() if float(r["abs_diff_m"]) > tol}
    flagged = {k for k, r in aud.items()
               if r["classification"] in ("inconsistent", "inconclusive", "discontinuity_in_stencil")}
    assert flagged == expected
    # same OpenSim build, same postures: values agree far below the tolerance
    assert max(abs(float(aud[k]["moment_arm_solver_m"]) - float(exp[k]["moment_arm_m"])) for k in aud) < 1e-9
    assert max(abs(float(aud[k]["moment_arm_fd_h_m"]) - float(exp[k]["moment_arm_fd_m"])) for k in aud) < 1e-9


def test_known_pattern_label_follows_the_build(golden_run):
    from opensim_bio_mcp.audit.checks import load_known_patterns, opensim_build_date

    _, res, run = golden_run
    fix = {p["id"]: p for p in load_known_patterns()["patterns"]}["two_engaged_wraps_getlength"]["fix_date"]
    build = opensim_build_date(res["software"]["opensim"])
    findings = [json.loads(x) for x in (run / "findings.jsonl").read_text().splitlines()]
    labelled = {f["muscle"] for f in findings if f.get("pattern") == "two_engaged_wraps_getlength"}
    if build and build < fix:
        assert labelled == {"gasmed_r", "gaslat_r"}
    else:
        assert labelled == set()
    # single-wrap findings are never attributed to the two-wrap pattern
    assert not any(f.get("pattern") for f in findings if f["muscle"] in ("bfsh_r", "grac_r"))
