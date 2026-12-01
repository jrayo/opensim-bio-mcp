"""MCP server (official Python SDK v2, stdio transport).

Design rules:
* Typed, domain-specific tools only. No shell, no arbitrary code execution.
* Every path argument is resolved inside the configured workspace.
* The server process never imports OpenSim. OpenSim work runs in a worker
  subprocess with a timeout (see ``worker.py``), so a crash in native code
  becomes a reported error instead of a dead server.
* Tools return what OpenSim computed, with provenance, or an explicit error.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

import opensim_bio_mcp
from opensim_bio_mcp.core.provenance import software_versions
from opensim_bio_mcp.core.workspace import Workspace
from opensim_bio_mcp.errors import ExperimentValidationError, OpenSimMCPError, WorkspaceError
from opensim_bio_mcp.experiments.runner import summarize_run
from opensim_bio_mcp.experiments.schema import json_schema, parse_spec
from opensim_bio_mcp.models.inspection import SECTIONS
from opensim_bio_mcp.models.registry import list_models as registry_list_models
from opensim_bio_mcp.worker import run_job

INSTRUCTIONS = """\
opensim-bio-mcp gives typed, read-mostly access to OpenSim musculoskeletal models.
Rules for agents:
1. Every number you report must come from a tool result or a run artifact. Never
   estimate, interpolate or invent simulation outputs. Cite the run directory.
2. Models are referenced by registry id (see list_models) or a workspace path.
3. Units are SI internally (rad, m). Rotational inputs may be given in deg with unit="deg".
4. Moment arm sign: positive = muscle tension produces a positive generalized force
   on the coordinate. Check the coordinate's sign convention with list_coordinates.
5. Report failed checks and errors as they are. Numerical agreement is not
   biomechanical validity; do not make clinical or diagnostic claims.
Typical flow: get_environment_info -> list_models -> list_coordinates/list_muscles ->
get_experiment_schema -> create_experiment -> validate_experiment -> run_experiment ->
get_run_results.
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
WRITES_NEW = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)

ModelRef = Field(description="Registry id (e.g. 'rajagopal2016') or workspace-relative path to an .osim file")


class PostureItem(BaseModel):
    coordinate: str
    value: float
    unit: Literal["deg", "rad", "m"]


def _err(exc: Exception) -> ToolError:
    if isinstance(exc, OpenSimMCPError):
        return ToolError(json.dumps(exc.to_dict()))
    return ToolError(json.dumps({"code": "unexpected", "type": type(exc).__name__, "message": str(exc)}))


def create_server(ws: Workspace, *, timeout_s: float = 120.0, run_timeout_s: float = 900.0) -> MCPServer:
    ws.ensure_layout()
    mcp = MCPServer("opensim-bio-mcp", instructions=INSTRUCTIONS, version=opensim_bio_mcp.__version__)

    def job(name: str, args: dict, timeout: float = timeout_s) -> dict:
        try:
            return run_job(ws, name, args, timeout_s=timeout)
        except Exception as exc:
            raise _err(exc) from exc

    # ------------------------------------------------------------- environment
    @mcp.tool(annotations=READ_ONLY, structured_output=True)
    def get_environment_info() -> dict[str, Any]:
        """Versions, platform, workspace, and whether OpenSim can be imported by the worker."""
        server_side = {"server_software": software_versions(include_opensim=False), "workspace": str(ws.root)}
        try:
            worker = run_job(ws, "environment", {}, timeout_s=60)
        except Exception as exc:
            worker = {"error": _err(exc).args[0]}
        return {**server_side, "worker": worker}

    @mcp.tool(annotations=READ_ONLY, structured_output=True)
    def list_models() -> dict[str, Any]:
        """Pinned models (source commit, license status, citation, limitations) and whether each is present and hash-verified in the workspace."""
        return {"models": registry_list_models(ws)}

    # ------------------------------------------------------------------ models
    @mcp.tool(annotations=READ_ONLY, structured_output=True)
    def inspect_model(
        model: str = ModelRef,
        sections: list[Literal["summary", "bodies", "joints", "coordinates", "muscles", "markers", "constraints"]] | None = None,
    ) -> dict[str, Any]:
        """Load a model in OpenSim and report its components. Default: all sections."""
        return job("inspect_model", {"model": model, "sections": sections or list(SECTIONS)})

    @mcp.tool(annotations=READ_ONLY, structured_output=True)
    def list_coordinates(model: str = ModelRef) -> dict[str, Any]:
        """Coordinates with motion type, native unit, default value, range (rad and deg), locked/dependent status."""
        r = job("inspect_model", {"model": model, "sections": ["coordinates", "constraints"]})
        return {"coordinates": r["coordinates"], "constraints": r["constraints"], "model_reference": r["model_reference"]}

    @mcp.tool(annotations=READ_ONLY, structured_output=True)
    def list_muscles(model: str = ModelRef) -> dict[str, Any]:
        """Muscles with type, architecture parameters and musculotendon length at the default pose."""
        r = job("inspect_model", {"model": model, "sections": ["muscles"]})
        return {"muscles": r["muscles"], "model_reference": r["model_reference"]}

    # ---------------------------------------------------------------- analysis
    @mcp.tool(annotations=READ_ONLY, structured_output=True)
    def compute_muscle_geometry(
        model: str = ModelRef,
        posture: list[PostureItem] = Field(default_factory=list, description="Coordinates to set; all others stay at model defaults"),
        muscles: list[str] = Field(min_length=1, max_length=100),
        coordinates: list[str] = Field(min_length=1, max_length=20, description="Coordinates for moment arms"),
    ) -> dict[str, Any]:
        """Musculotendon lengths and moment arms at one posture, computed by OpenSim. Writes nothing."""
        return job("muscle_geometry", {
            "model": model,
            "posture": [p.model_dump() for p in posture],
            "muscles": muscles,
            "coordinates": coordinates,
        })

    # ------------------------------------------------------------- experiments
    @mcp.tool(annotations=READ_ONLY, structured_output=True)
    def get_experiment_schema() -> dict[str, Any]:
        """JSON Schema of experiment specs (opensim-mcp/experiment/v1)."""
        return {"schema_version": "opensim-mcp/experiment/v1", "json_schema": json_schema()}

    @mcp.tool(annotations=WRITES_NEW, structured_output=True)
    def create_experiment(spec: dict[str, Any]) -> dict[str, Any]:
        """Validate a spec against the schema and save it as experiments/<id>.json. Never overwrites an existing spec (specs are immutable inputs)."""
        try:
            parsed = parse_spec(spec)
        except ExperimentValidationError as exc:
            raise _err(exc) from exc
        dest = ws.experiments_dir / f"{parsed.id}.json"
        if dest.exists():
            raise _err(WorkspaceError(f"{ws.relative(dest)} already exists; use a new experiment id"))
        dest.write_text(json.dumps(spec, indent=2) + "\n")
        return {"spec_path": ws.relative(dest), "experiment_id": parsed.id, "assembly_budget": parsed.assembly_budget()}

    @mcp.tool(annotations=READ_ONLY, structured_output=True)
    def validate_experiment(spec_path: str) -> dict[str, Any]:
        """Schema validation plus model-aware checks (coordinates/muscles exist, values inside ranges, nothing locked or dependent is driven)."""
        return job("validate_experiment", {"spec_path": spec_path})

    @mcp.tool(annotations=WRITES_NEW, structured_output=True)
    def run_experiment(spec_path: str) -> dict[str, Any]:
        """Execute a validated spec. Writes a new, never-overwritten run directory under runs/ with CSVs, figures, verification checks and a provenance manifest."""
        return job("run_experiment", {"spec_path": spec_path}, timeout=run_timeout_s)

    @mcp.tool(annotations=READ_ONLY, structured_output=True)
    def list_runs(experiment_id: str | None = None) -> dict[str, Any]:
        """Run directories (newest first), optionally for one experiment."""
        base = ws.runs_dir / experiment_id if experiment_id else ws.runs_dir
        try:
            base = ws.resolve(base)
        except WorkspaceError:
            return {"runs": []}
        runs = sorted((p.parent for p in base.rglob("manifest.json")), key=lambda p: p.name, reverse=True)
        out = []
        for r in runs:
            m = json.loads((r / "manifest.json").read_text())
            out.append({"run_dir": ws.relative(r), "experiment_id": m.get("experiment_id"),
                        "status": m.get("status"), "started_at": m.get("started_at")})
        return {"runs": out}

    @mcp.tool(annotations=READ_ONLY, structured_output=True)
    def get_run_results(
        run_dir: str,
        table: Literal["none", "lengths", "moment_arms", "posture"] = "none",
        condition: str | None = None,
        muscle: str | None = None,
        max_rows: int = Field(200, ge=1, le=5000),
    ) -> dict[str, Any]:
        """Run summary, verification checks, and optionally rows from one result table (filtered, capped)."""
        try:
            summary = summarize_run(ws, run_dir)
            path = ws.resolve(run_dir)
        except Exception as exc:
            raise _err(exc) from exc
        summary["verification"] = json.loads((path / "verification.json").read_text()) if (path / "verification.json").is_file() else None
        if table != "none":
            import csv

            with open(path / f"{table}.csv", newline="") as f:
                rows = [r for r in csv.DictReader(f)
                        if (condition is None or r.get("condition") == condition)
                        and (muscle is None or r.get("muscle") == muscle)]
            summary["table"] = {"name": table, "total_rows": len(rows), "rows": rows[:max_rows],
                                "truncated": len(rows) > max_rows}
        return summary

    return mcp


def main(workspace: str | None = None) -> None:
    ws = Workspace.open(workspace, create=True)
    create_server(ws).run("stdio")
