"""Plumbing tests against the analytic TEST DOUBLE (tests/fakes/opensim).

These check our code (stencils, posture policy, bookkeeping), not OpenSim.
"""

import math

import pytest

from opensim_bio_mcp.analysis.geometry import PostureController, _fd_points, coordinate_sweep, evaluate_at_posture
from opensim_bio_mcp.errors import InvalidInputError
from opensim_bio_mcp.models.inspection import inspect_model, load_model


@pytest.mark.parametrize("q,expected", [(1.0, "central"), (0.0, "forward"), (2.0, "backward")])
def test_fd_stencil_selection_and_exactness_on_quadratic(q, expected):
    h, lo, hi = 1e-3, 0.0, 2.0
    scheme, stencil = _fd_points(q, h, lo, hi)
    assert scheme == expected
    f = lambda x: 3 * x * x - 2 * x + 1  # noqa: E731  derivative 6x - 2, exact for 2nd-order stencils
    d = sum(w * f(q + off) for off, w in stencil)
    assert d == pytest.approx(6 * q - 2, abs=1e-8)
    assert all(lo <= q + off <= hi for off, _ in stencil)


def test_fd_range_too_narrow():
    with pytest.raises(InvalidInputError):
        _fd_points(0.0, 1.0, 0.0, 0.5)


def test_posture_policy(fake_opensim, tmp_path):
    lm = load_model(tmp_path / "toy.osim")
    ctl = PostureController(lm)
    assert ctl.dependent == {"knee_beta"} and ctl.locked == {"locked_coord"}
    assert ctl.check_request({"knee_beta": 0.1}) and ctl.check_request({"locked_coord": 0.9})
    assert ctl.check_request({"nope": 0.0})
    assert ctl.check_request({"locked_coord": 0.25}) == []  # equal to locked value is fine
    rep = ctl.apply({"knee": 1.0, "hip": 0.3})
    assert rep.max_deviation == 0.0
    assert rep.dependent == {"knee_beta": 0.5}
    # Order independence: a later posture fully resets earlier overrides.
    rep2 = ctl.apply({"knee": 0.2})
    assert rep2.achieved["hip"] == 0.0 and rep2.achieved["knee_beta"] == pytest.approx(0.1)
    with pytest.raises(InvalidInputError):
        ctl.apply({"knee_beta": 1.0})


def test_sweep_fd_matches_analytic_and_catches_sign_error(fake_opensim, tmp_path):
    lm = load_model(tmp_path / "toy.osim")
    vals = [math.radians(d) for d in range(0, 121, 10)]
    res = coordinate_sweep(lm, sweep_coordinate="knee", values=vals, fixed_posture={"hip": 0.0},
                           muscles=["vas", "ham", "gas", "bad_sign"], moment_arm_coordinates=["knee"])
    good = [r for r in res["moment_arms"] if r["muscle"] != "bad_sign"]
    assert max(r["abs_diff_m"] for r in good) < 1e-7
    # 0 deg sits on the lower range limit, 120 deg within h of the upper one
    assert {r["fd_scheme"] for r in good} == {"forward", "central", "backward"}
    bad = [r for r in res["moment_arms"] if r["muscle"] == "bad_sign"]
    assert min(r["abs_diff_m"] for r in bad) > 0.05  # 2 * 0.03 m: sign error is detected
    assert res["dependent_coordinates"] == ["knee_beta"]
    assert len(res["lengths"]) == len(vals) * 4
    roles = {r["role"] for r in res["posture"]}
    assert roles == {"swept", "fixed", "default", "dependent", "locked"}


def test_evaluate_at_posture(fake_opensim, tmp_path):
    lm = load_model(tmp_path / "toy.osim")
    out = evaluate_at_posture(lm, {"knee": 0.0, "hip": math.pi / 2}, ["ham"], ["knee", "hip"])
    assert out["lengths_m"]["ham"] == pytest.approx(0.45)
    assert out["moment_arms_m"]["ham"]["knee"] == pytest.approx(0.03)
    assert out["moment_arms_m"]["ham"]["hip"] == pytest.approx(0.0, abs=1e-12)


def test_inspection_sections(fake_opensim, tmp_path):
    lm = load_model(tmp_path / "toy.osim")
    out = inspect_model(lm, ["summary", "coordinates", "muscles"])
    assert out["summary"]["num_coordinates"] == 5
    knee = next(c for c in out["coordinates"] if c["name"] == "knee")
    assert knee["unit"] == "rad" and knee["range_max_deg"] == pytest.approx(120.0, abs=1e-3)
    with pytest.raises(InvalidInputError):
        inspect_model(lm, ["bogus"])
