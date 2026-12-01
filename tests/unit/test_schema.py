import copy
import json
import math

import pytest

from opensim_bio_mcp.errors import ExperimentValidationError
from opensim_bio_mcp.experiments.schema import json_schema, load_spec, parse_spec, to_native
from tests.conftest import REPO, TOY_SPEC

KNEE_SPEC = REPO / "experiments" / "knee_flexion_muscle_geometry" / "spec.json"


def test_bundled_knee_spec_is_valid():
    spec, _ = load_spec(KNEE_SPEC)
    vals = spec.sweep.values()
    assert vals[0] == 0 and vals[-1] == 110 and len(vals) == 56
    assert [c.id for c in spec.conditions] == ["neutral", "hip-flexed-45", "ankle-plus-15"]
    assert spec.assembly_budget() == 56 * 3 * (1 + 3)
    assert len(spec.outputs.muscles) == 12


def test_unknown_field_rejected():
    raw = copy.deepcopy(TOY_SPEC)
    raw["surprise"] = 1
    with pytest.raises(ExperimentValidationError) as e:
        parse_spec(raw)
    assert any("surprise" in p for p in e.value.problems)


def test_unreachable_stop_rejected():
    raw = copy.deepcopy(TOY_SPEC)
    raw["sweep"]["step"] = 7
    with pytest.raises(ExperimentValidationError):
        parse_spec(raw)


def test_swept_coordinate_cannot_be_fixed():
    raw = copy.deepcopy(TOY_SPEC)
    raw["conditions"][0]["fixed_posture"].append({"coordinate": "knee", "value": 0, "unit": "deg"})
    with pytest.raises(ExperimentValidationError):
        parse_spec(raw)


def test_invariance_check_must_reference_known_conditions():
    raw = copy.deepcopy(TOY_SPEC)
    raw["verification"]["invariance_checks"][0]["across_conditions"] = ["neutral", "nope"]
    with pytest.raises(ExperimentValidationError):
        parse_spec(raw)


def test_budget_guard():
    raw = copy.deepcopy(TOY_SPEC)
    raw["sweep"] = {"coordinate": "knee", "unit": "deg", "start": 0, "stop": 120, "step": 0.06}
    raw["conditions"] = [dict(raw["conditions"][0], id=f"c{i}") for i in range(9)]
    raw["verification"]["invariance_checks"] = []
    with pytest.raises(ExperimentValidationError, match="schema"):
        parse_spec(raw)


def test_nonfinite_rejected():
    raw = json.loads(json.dumps(TOY_SPEC))
    raw["conditions"][0]["fixed_posture"][0]["value"] = float("nan")
    with pytest.raises(ExperimentValidationError):
        parse_spec(raw)


def test_unit_conversion():
    assert to_native(90, "deg", "rotational") == pytest.approx(math.pi / 2)
    assert to_native(0.5, "rad", "rotational") == 0.5
    assert to_native(0.01, "m", "translational") == 0.01
    with pytest.raises(ExperimentValidationError):
        to_native(1, "m", "rotational")
    with pytest.raises(ExperimentValidationError):
        to_native(1, "deg", "translational")


def test_json_schema_exports():
    s = json_schema()
    assert s["title"] == "ExperimentSpec" and "sweep" in s["properties"]
