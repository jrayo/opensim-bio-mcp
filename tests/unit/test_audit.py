"""Audit plumbing (spec, inventory rules, classification, pattern matching, runner) with the TEST DOUBLE.

Nothing here produces or illustrates results: the toy model only exercises the code paths.
"""

import copy
import csv
import json

import pytest

from opensim_bio_mcp.audit import checks as ck
from opensim_bio_mcp.audit.inventory import joints_between, spanned_coordinates
from opensim_bio_mcp.audit.runner import run_audit, validate_audit
from opensim_bio_mcp.audit.spec import parse_audit_spec
from opensim_bio_mcp.errors import ExperimentValidationError

AUDIT = {
    "schema_version": "opensim-mcp/audit/v1",
    "id": "toy-audit",
    "title": "toy",
    "model": {"ref": "models/toy/toy.osim"},
    "muscles": "all",
    "coordinates": ["knee", "hip", "ankle"],
    "reference_postures": [
        {"id": "default", "values": []},
        {"id": "flexed", "values": [{"coordinate": "hip", "value": 45, "unit": "deg"}]},
    ],
    "samples_per_coordinate": 11,
}


@pytest.fixture
def audit_ws(toy_workspace):
    ws, _ = toy_workspace
    (ws.experiments_dir / "audit.json").write_text(json.dumps(AUDIT))
    return ws


# --- spec -------------------------------------------------------------------

def test_spec_defaults_and_budget():
    s = parse_audit_spec(AUDIT)
    assert s.checks[0] == "inventory" and len(s.checks) == 5
    assert s.tolerances.moment_arm_abs_m == 1e-4
    assert s.assembly_budget() == 3 * 11 * 2 * 5


@pytest.mark.parametrize("patch, message", [
    ({"samples_per_coordinate": 2001, "coordinates": [f"c{i}" for i in range(10)]}, "exceeds the limit"),
    ({"ranges": {"elbow": {"start": 0, "stop": 1, "unit": "rad"}}}, "not swept"),
    ({"checks": ["moment_arm_consistency"]}, "'inventory' is required"),
    ({"coordinates": ["knee", "knee"]}, "unique"),
])
def test_spec_rejections(patch, message):
    raw = dict(copy.deepcopy(AUDIT), **patch)
    with pytest.raises(ExperimentValidationError) as e:
        parse_audit_spec(raw)
    assert message in json.dumps(e.value.to_dict())


def test_range_grid_matches_experiment_arithmetic():
    raw = dict(copy.deepcopy(AUDIT), samples_per_coordinate=56,
               ranges={"knee": {"start": 0, "stop": 110, "unit": "deg"}})
    import math
    g = parse_audit_spec(raw).grid("knee", 0.0, 2.0, "rotational")
    assert g == [math.radians(0 + k * 2) for k in range(56)]


# --- inventory rule ---------------------------------------------------------

TREE = {
    "pelvis": {"parent": "ground", "joint": "free", "coordinates": ["tx"]},
    "femur": {"parent": "pelvis", "joint": "hip", "coordinates": ["hip"]},
    "tibia": {"parent": "femur", "joint": "knee", "coordinates": ["knee"]},
    "patella": {"parent": "femur", "joint": "pf", "coordinates": ["beta"]},
    "foot": {"parent": "tibia", "joint": "ankle", "coordinates": ["ankle"]},
}


def test_joints_between_and_spanned_rule():
    assert sorted(joints_between(TREE, "femur", "foot")) == ["ankle", "knee"]
    assert sorted(joints_between(TREE, "patella", "tibia")) == ["knee", "pf"]
    assert joints_between(TREE, "tibia", "tibia") == []
    # a coupled dependent coordinate brings in its independent coordinate
    assert spanned_coordinates(TREE, {"beta": ["knee"]}, ["femur", "patella"]) == ["beta", "knee"]
    # a wrap object on the pelvis extends the chain of a femur-to-tibia muscle
    assert spanned_coordinates(TREE, {}, ["femur", "tibia", "pelvis"]) == ["hip", "knee"]


# --- classification and patterns -------------------------------------------

def _row(**kw):
    base = {"audited": True, "spans": True, "moment_arm_solver_m": 0.02, "moment_arm_fd_h_m": 0.02,
            "moment_arm_fd_h2_m": 0.02, "posture": "p", "coordinate": "c", "muscle": "m", "sample": 0,
            "value": 0.0, "length_m": 0.3, "engaged_wraps": 0}
    base.update(kw)
    return base


def test_step_ratio_separates_jumps_from_genuine_disagreement():
    # excess 10 mm at both steps -> genuine; excess 10 mm at h and 5 mm at 2h -> length jump inside the stencil
    rows = [_row(moment_arm_solver_m=0.02, moment_arm_fd_h_m=0.03, moment_arm_fd_h2_m=0.03, fd_scheme="central"),
            _row(moment_arm_solver_m=0.02, moment_arm_fd_h_m=0.03, moment_arm_fd_h2_m=0.025, fd_scheme="central"),
            _row(moment_arm_solver_m=0.02, moment_arm_fd_h_m=0.03, moment_arm_fd_h2_m=0.025, fd_scheme="forward")]
    ck.classify_rows(rows, 1e-4, 2.0)
    assert [r["classification"] for r in rows] == ["inconsistent", "discontinuity_in_stencil", "inconsistent"]
    assert rows[0]["step_ratio"] == 1.0 and abs(rows[1]["step_ratio"] - 2.0) < 1e-12


def test_classification_rule():
    rows = [
        _row(),  # consistent
        _row(moment_arm_solver_m=0.03),  # 10 mm off, FD steady -> inconsistent
        _row(moment_arm_solver_m=0.03, moment_arm_fd_h2_m=0.0201),  # FD moves 0.1 mm: still inconsistent
        _row(moment_arm_solver_m=0.02015, moment_arm_fd_h2_m=0.0201),  # 0.15 mm off, FD moves 0.1 mm
        _row(spans=False, moment_arm_solver_m=0.0005, moment_arm_fd_h_m=0.0, moment_arm_fd_h2_m=0.0),
        _row(audited=False),
    ]
    ck.classify_rows(rows, 1e-4)
    assert [r["classification"] for r in rows] == [
        "consistent", "inconsistent", "inconsistent", "inconclusive", "inconsistent", "not_audited"]
    assert rows[4]["check"] == "uncrossed_coordinate_moment_arm" and rows[4]["nonzero"] == "solver"


CYL = {"w1": "WrapCylinder", "w2": "WrapCylinder", "e1": "WrapEllipsoid"}


def _finding_and_wraps(shortfall, objects=("w1", "w2")):
    rows = [_row(sample=i, moment_arm_solver_m=0.03, engaged_wraps=len(objects)) for i in range(3)]
    ck.classify_rows(rows, 1e-4)
    wraps = [{"posture": "p", "coordinate": "c", "muscle": "m", "sample": i, "value": 0.0, "wrap_object": o,
              "arc_m": 0.01, "chord_m": 0.01 + (shortfall if (i, o) == (1, objects[0]) else -1e-3),
              "shortfall_m": shortfall if (i, o) == (1, objects[0]) else -1e-3}
             for i in range(3) for o in objects]
    spanned = {"m": ["c"]}
    return ck.findings_from(rows, [], wraps, 1e-6, ["moment_arm_consistency", "wrap_arc_chord"], spanned), wraps


@pytest.mark.parametrize("version, shortfall, objects, expected", [
    ("version 4.6-2026-04-01-ba89560bc, build date x", 1e-3, ("w1", "w2"), "two_engaged_wraps_getlength"),
    ("version 4.6-2026-11-30-8e2c950, build date x", 1e-3, ("w1", "w2"), None),   # build after the fix
    ("version 4.6-2026-04-01-ba89560bc, build date x", 0.0, ("w1", "w2"), None),  # no arc shorter than its chord
    # outside the validated configuration (phase-2 over-attribution case): three wraps incl. an ellipsoid
    ("version 4.6-2026-04-01-ba89560bc, build date x", 1e-3, ("w1", "w2", "e1"), None),
])
def test_pattern_requires_every_condition(version, shortfall, objects, expected):
    findings, wraps = _finding_and_wraps(shortfall, objects)
    a1 = [f for f in findings if f["check"] == "moment_arm_consistency"]
    assert len(a1) == 1 and a1[0]["samples"] == [0, 2]
    ck.match_patterns(findings, wraps, 1e-6, version, ck.load_known_patterns(), wrap_types=CYL)
    assert a1[0]["pattern"] == expected
    assert a1[0]["attribution"] == ("conditions_met" if expected else None)
    assert a1[0]["classification"] == "inconsistent"  # a label never removes a finding
    if len(objects) == 3:
        assert "outside its validated configuration" in a1[0]["pattern_note"]


def test_wrap_findings_only_for_muscles_spanning_the_swept_coordinate():
    wraps = [{"posture": "p", "coordinate": "c", "muscle": m, "sample": 0, "value": 0.0, "wrap_object": "w1",
              "arc_m": 0.01, "chord_m": 0.011, "shortfall_m": 0.001} for m in ("spans_c", "other")]
    out = ck.findings_from([], [], wraps, 1e-6, ["wrap_arc_chord"], {"spans_c": ["c"], "other": ["d"]})
    assert [f["muscle"] for f in out] == ["spans_c"]


def test_continuity_labels_wrap_events():
    rows = [_row(sample=0, value=0.0, length_m=0.30, moment_arm_fd_h_m=0.0, engaged_wraps=0),
            _row(sample=1, value=0.1, length_m=0.31, moment_arm_fd_h_m=0.0, engaged_wraps=1),
            _row(sample=2, value=0.2, length_m=0.32, moment_arm_fd_h_m=0.0, engaged_wraps=1)]
    out = ck.continuity_rows(rows, 1e-5, set())
    assert [s["classification"] for s in out] == ["expected_event", "unexplained_discontinuity"]


def test_continuity_tolerates_smooth_curves_on_coarse_grids_but_not_kinks():
    import math

    def sweep(L, r, n=11, span=2.5):
        q = [k * span / (n - 1) for k in range(n)]
        return [_row(sample=k, value=x, length_m=L(x), moment_arm_fd_h_m=r(x)) for k, x in enumerate(q)]

    smooth = sweep(lambda x: 0.4 + 0.05 * math.sin(x), lambda x: -0.05 * math.cos(x))
    assert {s["classification"] for s in ck.continuity_rows(smooth, 1e-5, set())} == {"consistent"}
    # length with a 10 mm/rad slope jump at q = 1.3, inside the step 1.25 -> 1.5
    kinked = sweep(lambda x: 0.4 + 0.01 * max(0.0, x - 1.3), lambda x: -0.01 * (x > 1.3))
    flagged = [s for s in ck.continuity_rows(kinked, 1e-5, set()) if s["classification"] != "consistent"]
    assert [(s["value"], s["value_next"]) for s in flagged] == [(1.25, 1.5)]


def test_continuity_reports_the_jump_when_the_fd_stencil_straddles_it():
    # L jumps by 0.5 mm just after the sample at q = 1.25; the FD stencil at that sample straddles the jump
    # (r_fd = jump / 2h with h = 1e-3), while the solver moment arm is unaffected (zero here)
    q = [k * 0.25 for k in range(11)]
    rows = [_row(sample=k, value=x, length_m=0.4 + (5e-4 if x > 1.25 else 0.0), moment_arm_solver_m=0.0,
                 moment_arm_fd_h_m=(-5e-4 / 2e-3 if k == 5 else 0.0),
                 classification=("discontinuity_in_stencil" if k == 5 else "consistent")) for k, x in enumerate(q)]
    out = ck.continuity_rows(rows, 1e-5, set())
    flagged = [s for s in out if s["classification"] != "consistent"]
    assert [(s["value"], s["value_next"]) for s in flagged] == [(1.25, 1.5)]
    assert flagged[0]["residual_fd_m"] > 0.01 and abs(flagged[0]["residual_m"] - 5e-4) < 1e-12


def test_continuity_ignores_moment_arm_defects_without_corroboration():
    # solver arm 10 mm off a smooth length (an A1 defect, not a discontinuity): FD view quiet, no straddle
    q = [k * 0.25 for k in range(11)]
    rows = [_row(sample=k, value=x, length_m=0.4 - 0.02 * x, moment_arm_fd_h_m=0.02, moment_arm_solver_m=0.03,
                 classification="inconsistent") for k, x in enumerate(q)]
    assert {s["classification"] for s in ck.continuity_rows(rows, 1e-5, set())} == {"consistent"}


# --- runner end to end (test double) ----------------------------------------

def test_audit_run_writes_artifacts_and_flags_only_the_planted_error(fake_opensim, audit_ws):
    ws = audit_ws
    model_bytes = (ws.models_dir / "toy" / "toy.osim").read_bytes()
    v = validate_audit(ws, "experiments/audit.json")
    assert v["model_valid"] and v["n_muscles"] == 4
    res = run_audit(ws, "experiments/audit.json")
    assert res["status"] == "succeeded", res  # findings never fail the run
    run = ws.root / res["run_dir"]
    for name in ("spec.json", "manifest.json", "inventory.json", "samples.csv", "wrap_state.csv",
                 "continuity.csv", "findings.jsonl", "summary.json", "verification.json", "REPRODUCE.md",
                 "figures/moment_arm_consistency_heatmap.png"):
        assert (run / name).is_file(), name
    man = json.loads((run / "manifest.json").read_text())
    assert man["kind"] == "audit" and man["software"]["opensim"].startswith("0.0-TEST-DOUBLE")
    assert man["cost"]["posture_evaluations"] == 3 * 11 * 2 * 5
    inv = json.loads((run / "inventory.json").read_text())["muscles"]
    assert inv["vas"]["spanned_coordinates"] == ["knee", "knee_beta"]
    assert inv["gas"]["spanned_coordinates"] == ["ankle", "knee"]
    summary = json.loads((run / "summary.json").read_text())["muscles"]
    assert {m: e["status"] for m, e in summary.items()} == {
        "vas": "consistent", "ham": "consistent", "gas": "consistent", "bad_sign": "flagged"}
    findings = [json.loads(x) for x in (run / "findings.jsonl").read_text().splitlines()]
    assert findings and all(f["muscle"] == "bad_sign" and f["pattern"] is None for f in findings)
    with open(run / "wrap_state.csv", newline="") as f:
        assert {r["muscle"] for r in csv.DictReader(f)} == {"gas"}
    assert (ws.models_dir / "toy" / "toy.osim").read_bytes() == model_bytes


def test_audit_model_validation_problems_fail_the_run(fake_opensim, audit_ws):
    ws = audit_ws
    bad = dict(copy.deepcopy(AUDIT), id="toy-audit-bad", coordinates=["knee_beta", "locked_coord", "nope"])
    (ws.experiments_dir / "bad.json").write_text(json.dumps(bad))
    v = validate_audit(ws, "experiments/bad.json")
    assert not v["model_valid"]
    assert any("dependent" in p for p in v["problems"]) and any("locked" in p for p in v["problems"])
    res = run_audit(ws, "experiments/bad.json")
    assert res["status"] == "failed" and res["error"]["code"] == "experiment_invalid"
