"""Integration tests against the REAL OpenSim bindings. Skipped when unavailable.

Needs network once (to fetch pinned models) unless OPENSIM_BIO_MCP_TEST_WORKSPACE
points to a workspace where `opensim-bio-mcp fetch-models` has already been run.

    OPENSIM_BIO_MCP_TEST_WORKSPACE=./workspace pytest -m opensim -v
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys

import anyio
import pytest

from tests.conftest import REPO

pytestmark = pytest.mark.opensim


@pytest.fixture(scope="module")
def real_ws(tmp_path_factory):
    from opensim_bio_mcp.cli import main as cli
    from opensim_bio_mcp.core.workspace import Workspace
    from opensim_bio_mcp.models.registry import fetch_model

    root = os.environ.get("OPENSIM_BIO_MCP_TEST_WORKSPACE") or tmp_path_factory.mktemp("real_ws")
    ws = Workspace.open(root, create=True)
    os.environ["OPENSIM_BIO_MCP_WORKSPACE"] = str(ws.root)
    for mid in ("arm26", "rajagopal2016"):
        try:
            fetch_model(ws, mid)
        except OSError as exc:
            pytest.skip(f"cannot fetch pinned model {mid}: {exc}")
    cli(["init-workspace", "--workspace", str(ws.root)])
    return ws


def test_environment_reports_real_opensim(real_ws):
    from opensim_bio_mcp.jobs import job_environment

    env = job_environment(real_ws)
    assert env["opensim_available"] is True
    assert "TEST-DOUBLE" not in env["opensim_version"]
    print("OpenSim:", env["opensim_version"], "| Moco:", env.get("moco_available"))


def test_arm26_inspection(real_ws):
    from opensim_bio_mcp.jobs import job_inspect_model

    out = job_inspect_model(real_ws, model="arm26")
    coords = {c["name"]: c for c in out["coordinates"]}
    muscles = {m["name"] for m in out["muscles"]}
    assert {"r_shoulder_elev", "r_elbow_flex"} <= set(coords)
    assert {"BIClong", "BICshort", "BRA", "TRIlong", "TRIlat", "TRImed"} <= muscles
    assert coords["r_elbow_flex"]["unit"] == "rad"
    assert out["model_reference"]["pinned_to_upstream"] is True


# Finding F-001 (docs/DECISIONS.md D-016): with a wrap object engaged, OpenSim
# 4.6's MomentArmSolver can differ from -dL/dq by more than 1e-4 m although the
# finite difference is stable over h = 1e-2..1e-5 rad (arm26 BRA wrapping the
# TRI cylinder below ~45 deg; Rajagopal gastrocnemii and bfsh_r). Kept as strict
# xfails so a change in OpenSim's behaviour is noticed. Pending scientific review.
WRAP_FD_XFAIL = pytest.mark.xfail(
    strict=True, reason="F-001: solver vs -dL/dq disagreement while a wrap object is engaged")


@pytest.fixture(scope="module")
def arm26_sweep(real_ws):
    from opensim_bio_mcp.analysis.geometry import coordinate_sweep
    from opensim_bio_mcp.models.inspection import load_model
    from opensim_bio_mcp.models.registry import resolve_model

    lm = load_model(resolve_model(real_ws, "arm26").path)
    return coordinate_sweep(lm, sweep_coordinate="r_elbow_flex",
                            values=[math.radians(d) for d in range(5, 126, 10)], fixed_posture={},
                            muscles=["BIClong", "BRA", "TRIlong"], moment_arm_coordinates=["r_elbow_flex"])


@WRAP_FD_XFAIL
def test_arm26_solver_matches_finite_difference(arm26_sweep):
    worst = max(r["abs_diff_m"] for r in arm26_sweep["moment_arms"])
    assert worst < 1e-4, f"solver vs -dL/dq disagreement {worst} m"


def test_arm26_moment_arm_signs_and_posture(arm26_sweep):
    res = arm26_sweep
    assert not res["warnings"], res["warnings"]
    at90 = {r["muscle"]: r["moment_arm_m"] for r in res["moment_arms"] if r["sample"] == 8}  # 85 deg
    assert at90["BIClong"] * at90["TRIlong"] < 0, "flexor and extensor must have opposite signs"
    assert 0.005 < abs(at90["BIClong"]) < 0.08  # broad plausibility band, not validation


@pytest.fixture(scope="module")
def knee_run(real_ws):
    from opensim_bio_mcp.experiments.runner import run_experiment

    return run_experiment(real_ws, "experiments/knee_flexion_muscle_geometry/spec.json")


@pytest.mark.slow
def test_knee_experiment_checks(real_ws, knee_run):
    assert knee_run["status"] in ("succeeded", "completed_with_failed_checks"), json.dumps(knee_run, indent=2)
    statuses = {c["id"]: c["status"] for c in knee_run["checks"]}
    fd = statuses.pop("moment_arm_fd_agreement")  # asserted separately (F-001)
    assert fd in ("pass", "fail")
    assert statuses == {
        "model_integrity": "pass",
        "posture_held": "pass",
        "muscle_spans_coordinate": "pass",
        "monoarticular-length-invariance": "pass",
        "monoarticular-moment-arm-invariance": "pass",
    }


@pytest.mark.slow
@WRAP_FD_XFAIL
def test_knee_experiment_fd_agreement(real_ws, knee_run):
    assert knee_run["status"] == "succeeded", knee_run["failed_checks"]


@pytest.mark.slow
def test_knee_run_matches_direct_opensim_api(real_ws, knee_run):
    run_dir = real_ws.root / knee_run["run_dir"]
    p = subprocess.run([sys.executable, str(REPO / "scripts" / "verify_direct_opensim.py"), str(run_dir),
                        "--every", "5"], capture_output=True, text=True, timeout=900)
    assert p.returncode == 0, p.stdout + p.stderr
    assert json.loads(p.stdout)["status"] == "pass"


@pytest.mark.slow
def test_knee_run_is_reproducible(real_ws, knee_run):
    from opensim_bio_mcp.experiments.runner import run_experiment

    again = run_experiment(real_ws, "experiments/knee_flexion_muscle_geometry/spec.json", make_figures=False)
    for t in ("lengths.csv", "moment_arms.csv", "posture.csv"):
        a = (real_ws.root / knee_run["run_dir"] / t).read_bytes()
        b = (real_ws.root / again["run_dir"] / t).read_bytes()
        assert a == b, f"{t} differs between identical runs"


def test_mcp_tool_matches_direct_api(real_ws):
    """The MCP tool (server -> worker) must report exactly what raw OpenSim computes."""
    import opensim as osim
    from mcp import Client

    from opensim_bio_mcp.models.registry import resolve_model
    from opensim_bio_mcp.server.app import create_server

    async def go():
        async with Client(create_server(real_ws)) as c:
            return await c.call_tool("compute_muscle_geometry", {
                "model": "rajagopal2016", "muscles": ["recfem_r", "vaslat_r", "gasmed_r"],
                "coordinates": ["knee_angle_r"],
                "posture": [{"coordinate": "knee_angle_r", "value": 60, "unit": "deg"},
                            {"coordinate": "hip_flexion_r", "value": 30, "unit": "deg"}]})
    r = anyio.run(go)
    assert not r.is_error, r.content
    got = r.structured_content

    model = osim.Model(str(resolve_model(real_ws, "rajagopal2016").path))
    s = model.initSystem()
    cs = model.getCoordinateSet()
    cs.get("hip_flexion_r").setValue(s, math.radians(30))
    cs.get("knee_angle_r").setValue(s, math.radians(60))
    model.realizePosition(s)
    for m in ("recfem_r", "vaslat_r", "gasmed_r"):
        mu = model.getMuscles().get(m)
        assert got["musculotendon_length_m"][m] == pytest.approx(mu.getLength(s), abs=1e-7)
        assert got["moment_arm_m"][m]["knee_angle_r"] == pytest.approx(
            mu.computeMomentArm(s, cs.get("knee_angle_r")), abs=1e-7)
