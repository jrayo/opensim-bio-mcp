from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FAKES = Path(__file__).resolve().parent / "fakes"
SRC_PATH = str(REPO / "src")  # worker children must import opensim_bio_mcp even without `pip install -e .`


def real_opensim_available() -> bool:
    """True only for the genuine OpenSim bindings (never the test double)."""
    if str(FAKES) in sys.path:
        return False
    try:
        import opensim  # noqa: F401
    except Exception:
        return False
    return "TEST-DOUBLE" not in getattr(opensim, "__version__", "")


def pytest_collection_modifyitems(config, items):
    if real_opensim_available():
        return
    skip = pytest.mark.skip(reason="real OpenSim not importable in this interpreter")
    for item in items:
        if "opensim" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    from opensim_bio_mcp.core.workspace import ENV_VAR, Workspace

    ws = Workspace.open(tmp_path / "ws", create=True)
    monkeypatch.setenv(ENV_VAR, str(ws.root))
    existing = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    if SRC_PATH not in existing:
        monkeypatch.setenv("PYTHONPATH", os.pathsep.join(existing + [SRC_PATH]))
    return ws


@pytest.fixture
def fake_opensim(monkeypatch):
    """Put the analytic TEST DOUBLE on sys.path (in-process and for worker children)."""
    monkeypatch.syspath_prepend(str(FAKES))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(FAKES), SRC_PATH]))
    sys.modules.pop("opensim", None)
    import opensim_bio_mcp.core.opensim_import as oi

    monkeypatch.setattr(oi, "_cached", None)
    mod = importlib.import_module("opensim")
    assert "TEST-DOUBLE" in mod.__version__
    yield mod
    sys.modules.pop("opensim", None)
    oi._cached = None


TOY_SPEC = {
    "schema_version": "opensim-mcp/experiment/v1",
    "id": "toy-knee-sweep",
    "kind": "coordinate_sweep_muscle_geometry",
    "title": "toy",
    "research_question": "plumbing test",
    "model": {"ref": "models/toy/toy.osim"},
    "dependent_variables": ["L", "r"],
    "controlled_variables": ["hip", "ankle"],
    "sweep": {"coordinate": "knee", "unit": "deg", "start": 0, "stop": 120, "step": 10},
    "conditions": [
        {"id": "neutral", "description": "hip 0", "fixed_posture": [
            {"coordinate": "hip", "value": 0, "unit": "deg"},
            {"coordinate": "ankle", "value": 0, "unit": "deg"}]},
        {"id": "hip-45", "description": "hip 45", "fixed_posture": [
            {"coordinate": "hip", "value": 45, "unit": "deg"},
            {"coordinate": "ankle", "value": 0, "unit": "deg"}]},
    ],
    "outputs": {"muscles": ["vas", "ham", "gas"], "moment_arm_coordinates": ["knee"],
                "muscle_groups": {"g": ["vas", "ham", "gas"]}},
    "verification": {
        "fd_step": 1e-3, "fd_step_unit": "rad", "moment_arm_abs_tol_m": 1e-6,
        "invariance_checks": [{
            "id": "vas-invariant", "description": "vas independent of hip",
            "quantity": "musculotendon_length", "muscles": ["vas"],
            "across_conditions": ["neutral", "hip-45"], "abs_tol_m": 1e-12}],
    },
}


@pytest.fixture
def toy_workspace(workspace):
    d = workspace.models_dir / "toy"
    d.mkdir(parents=True)
    (d / "toy.osim").write_text("<OpenSimDocument><!-- test double input --></OpenSimDocument>\n")
    spec_path = workspace.experiments_dir / "toy.json"
    spec_path.write_text(json.dumps(TOY_SPEC, indent=2))
    return workspace, spec_path
