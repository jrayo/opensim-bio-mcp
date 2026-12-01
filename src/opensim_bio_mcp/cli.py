"""Command-line interface. Everything the MCP server can do, a human can do here.

    opensim-bio-mcp env                                   environment report
    opensim-bio-mcp init-workspace -w W                   create layout, copy example specs
    opensim-bio-mcp fetch-models   -w W [--model ID]      download pinned models, verify hashes
    opensim-bio-mcp inspect MODEL  -w W [--section S]     print model inspection as JSON
    opensim-bio-mcp validate-experiment SPEC -w W         schema + model-aware validation
    opensim-bio-mcp run-experiment SPEC -w W              execute; prints run summary
    opensim-bio-mcp audit SPEC -w W [--validate-only]     muscle-path audit (phase 1, D-025)
    opensim-bio-mcp serve -w W                            MCP server on stdio

The workspace may also be given via OPENSIM_BIO_MCP_WORKSPACE.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from opensim_bio_mcp.core.workspace import Workspace
from opensim_bio_mcp.errors import OpenSimMCPError

REPO_EXPERIMENTS = Path(__file__).resolve().parents[2] / "experiments"


# Where command results go. OpenSim's logger writes to file descriptor 1, so
# for OpenSim-using commands main() points fd 1 at stderr and keeps the real
# stdout here: stdout then carries only the JSON result (machine-readable).
_result_stream = None


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, default=str), file=_result_stream or sys.stdout, flush=True)


def cmd_env(a) -> int:
    from opensim_bio_mcp.jobs import job_environment

    ws = Workspace.open(a.workspace, create=True) if (a.workspace or _env_ws()) else None
    if ws is None:
        from opensim_bio_mcp.core.opensim_import import opensim_available, opensim_version
        from opensim_bio_mcp.core.provenance import platform_info, software_versions

        ok, err = opensim_available()
        _print({"opensim_available": ok, "opensim_import_error": err,
                "opensim_version": opensim_version() if ok else None,
                "software": software_versions(include_opensim=False), "platform": platform_info()})
    else:
        _print(job_environment(ws))
    return 0


def _env_ws():
    import os

    return os.environ.get("OPENSIM_BIO_MCP_WORKSPACE")


def cmd_init(a) -> int:
    ws = Workspace.open(a.workspace, create=True)
    copied = []
    if REPO_EXPERIMENTS.is_dir():
        for spec in sorted(REPO_EXPERIMENTS.glob("*/spec.json")):
            dest = ws.experiments_dir / spec.parent.name / "spec.json"
            if dest.exists():
                continue  # never overwrite a spec
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(spec, dest)
            copied.append(ws.relative(dest))
    _print({"workspace": str(ws.root), "copied_specs": copied})
    return 0


def cmd_fetch(a) -> int:
    from opensim_bio_mcp.models.registry import fetch_model, load_registry

    ws = Workspace.open(a.workspace, create=True)
    ids = a.model or [m["id"] for m in load_registry()["models"]]
    _print([fetch_model(ws, i) for i in ids])
    return 0


def cmd_inspect(a) -> int:
    from opensim_bio_mcp.jobs import job_inspect_model

    ws = Workspace.open(a.workspace)
    _print(job_inspect_model(ws, model=a.model, sections=a.section))
    return 0


def cmd_validate(a) -> int:
    from opensim_bio_mcp.experiments.runner import validate_experiment

    ws = Workspace.open(a.workspace)
    res = validate_experiment(ws, a.spec, with_model=not a.static_only)
    _print(res)
    return 0 if res.get("model_valid", True) else 2


def cmd_run(a) -> int:
    from opensim_bio_mcp.experiments.runner import run_experiment

    ws = Workspace.open(a.workspace)
    res = run_experiment(ws, a.spec, make_figures=not a.no_figures)
    _print(res)
    return {"succeeded": 0, "completed_with_failed_checks": 3}.get(res["status"], 1)


def cmd_audit(a) -> int:
    from opensim_bio_mcp.audit.runner import run_audit, validate_audit

    ws = Workspace.open(a.workspace)
    if a.validate_only:
        res = validate_audit(ws, a.spec, with_model=not a.static_only)
        _print(res)
        return 0 if res.get("model_valid", True) else 2
    res = run_audit(ws, a.spec, make_figures=not a.no_figures)
    _print(res)
    return {"succeeded": 0, "completed_with_failed_checks": 3}.get(res["status"], 1)


def cmd_serve(a) -> int:
    from opensim_bio_mcp.server.app import main as serve

    serve(a.workspace)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="opensim-bio-mcp", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("-w", "--workspace", help="workspace directory (or OPENSIM_BIO_MCP_WORKSPACE)")
        sp.set_defaults(fn=fn)
        return sp

    add("env", cmd_env, "environment report")
    add("init-workspace", cmd_init, "create workspace layout and copy example specs")
    add("fetch-models", cmd_fetch, "download pinned models").add_argument("--model", action="append")
    sp = add("inspect", cmd_inspect, "inspect a model")
    sp.add_argument("model")
    sp.add_argument("--section", action="append")
    sp = add("validate-experiment", cmd_validate, "validate an experiment spec")
    sp.add_argument("spec")
    sp.add_argument("--static-only", action="store_true", help="schema checks only (no OpenSim)")
    sp = add("run-experiment", cmd_run, "run an experiment spec")
    sp.add_argument("spec")
    sp.add_argument("--no-figures", action="store_true")
    sp = add("audit", cmd_audit, "run a muscle-path audit spec (docs/design/model-audit.md)")
    sp.add_argument("spec")
    sp.add_argument("--validate-only", action="store_true", help="validate the spec without running it")
    sp.add_argument("--static-only", action="store_true", help="with --validate-only: schema checks only (no OpenSim)")
    sp.add_argument("--no-figures", action="store_true")
    add("serve", cmd_serve, "run the MCP server on stdio")
    return p


def main(argv: list[str] | None = None) -> int:
    global _result_stream
    a = build_parser().parse_args(argv)
    if a.cmd == "serve":  # the MCP server owns stdio and never imports OpenSim
        return a.fn(a)
    sys.stdout.flush()
    saved = os.dup(1)
    os.dup2(2, 1)
    _result_stream = os.fdopen(os.dup(saved), "w")
    try:
        return a.fn(a)
    except OpenSimMCPError as exc:
        print(json.dumps({"error": exc.to_dict()}, indent=2), file=sys.stderr)
        return 1
    finally:
        sys.stdout.flush()
        _result_stream.close()
        _result_stream = None
        os.dup2(saved, 1)
        os.close(saved)


if __name__ == "__main__":
    sys.exit(main())
