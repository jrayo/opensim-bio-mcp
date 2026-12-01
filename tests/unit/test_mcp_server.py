"""MCP protocol tests: in-process client and a real stdio subprocess."""

import json
import os
import sys

import anyio
import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters

from opensim_bio_mcp.server.app import create_server
from tests.conftest import REPO, TOY_SPEC

EXPECTED_TOOLS = {
    "get_environment_info", "list_models", "inspect_model", "list_coordinates", "list_muscles",
    "compute_muscle_geometry", "get_experiment_schema", "create_experiment", "validate_experiment",
    "run_experiment", "list_runs", "get_run_results",
}


def _call(server, name, args=None):
    async def go():
        async with Client(server) as c:
            return await c.call_tool(name, args or {})
    return anyio.run(go)


def _err(result):
    assert result.is_error
    return json.loads(result.content[0].text.split(": ", 1)[1].rstrip("'"))


def test_tool_surface_is_small_typed_and_annotated(workspace):
    async def go():
        async with Client(create_server(workspace)) as c:
            return (await c.list_tools()).tools
    tools = {t.name: t for t in anyio.run(go)}
    assert set(tools) == EXPECTED_TOOLS
    for name in ("list_models", "inspect_model", "compute_muscle_geometry", "get_run_results"):
        assert tools[name].annotations.read_only_hint is True
    assert tools["run_experiment"].annotations.destructive_hint is False
    assert "model" in tools["inspect_model"].input_schema["properties"]
    assert not any(k in n for n in tools for k in ("shell", "exec", "python", "eval"))


def test_list_models(workspace):
    r = _call(create_server(workspace), "list_models")
    assert not r.is_error
    ids = {m["id"]: m["status"] for m in r.structured_content["models"]}
    assert ids == {"rajagopal2016": "not_fetched", "rajagopal_lai_uhlrich2023": "not_fetched",
                   "gait2392": "not_fetched", "arm26": "not_fetched"}


def test_environment_info_is_honest(workspace, monkeypatch):
    r = _call(create_server(workspace), "get_environment_info")
    w = r.structured_content["worker"]
    assert "opensim_available" in w
    if not w["opensim_available"]:
        assert w["opensim_version"] is None


def test_errors_are_structured(workspace):
    srv = create_server(workspace)
    e = _err(_call(srv, "inspect_model", {"model": "arm26"}))
    assert e["code"] in {"model_not_found", "opensim_unavailable"}
    e = _err(_call(srv, "get_run_results", {"run_dir": "../../etc"}))
    assert e["code"] == "workspace_violation"


def test_create_experiment_validates_and_never_overwrites(workspace):
    srv = create_server(workspace)
    r = _call(srv, "create_experiment", {"spec": TOY_SPEC})
    assert r.structured_content["spec_path"] == "experiments/toy-knee-sweep.json"
    e = _err(_call(srv, "create_experiment", {"spec": TOY_SPEC}))
    assert e["code"] == "workspace_violation"
    bad = dict(TOY_SPEC, id="Bad Id!")
    e = _err(_call(srv, "create_experiment", {"spec": bad}))
    assert e["code"] == "experiment_invalid" and e["problems"]


def test_full_flow_over_mcp_with_test_double(fake_opensim, toy_workspace):
    """MCP -> worker subprocess -> runner, using the TEST DOUBLE in the worker too."""
    ws, _ = toy_workspace
    srv = create_server(ws)
    env = _call(srv, "get_environment_info").structured_content["worker"]
    assert env["opensim_version"].startswith("0.0-TEST-DOUBLE")
    v = _call(srv, "validate_experiment", {"spec_path": "experiments/toy.json"}).structured_content
    assert v["model_valid"] is True
    run = _call(srv, "run_experiment", {"spec_path": "experiments/toy.json"}).structured_content
    assert run["status"] == "succeeded"
    res = _call(srv, "get_run_results", {"run_dir": run["run_dir"], "table": "moment_arms",
                                         "muscle": "ham", "max_rows": 5}).structured_content
    assert res["table"]["total_rows"] == 13 * 2 and len(res["table"]["rows"]) == 5
    assert float(res["table"]["rows"][0]["moment_arm_m"]) == pytest.approx(0.03)
    runs = _call(srv, "list_runs").structured_content["runs"]
    assert runs[0]["run_dir"] == run["run_dir"]
    g = _call(srv, "compute_muscle_geometry", {
        "model": "models/toy/toy.osim", "muscles": ["ham"], "coordinates": ["knee"],
        "posture": [{"coordinate": "hip", "value": 90, "unit": "deg"}]}).structured_content
    assert g["musculotendon_length_m"]["ham"] == pytest.approx(0.45)


def test_stdio_transport_end_to_end(workspace):
    """Spawn the real CLI entry point as a stdio MCP server."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "opensim_bio_mcp", "serve", "--workspace", str(workspace.root)],
        env={**os.environ, "PYTHONPATH": str(REPO / "src")},
    )

    async def go():
        async with Client(params) as c:
            tools = (await c.list_tools()).tools
            r = await c.call_tool("list_models", {})
            return {t.name for t in tools}, r
    names, r = anyio.run(go)
    assert names == EXPECTED_TOOLS
    assert not r.is_error and len(r.structured_content["models"]) == 4
