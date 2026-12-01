"""Validate and run a muscle-path audit; write a self-describing run directory.

    runs/<audit id>/<UTC timestamp>-<spec sha256[:8]>/
        spec.json          byte copy of the input spec
        manifest.json      status, versions, platform, model provenance, cost, artifact hashes
        inventory.json     A0: paths, wraps, spanned coordinates per muscle
        samples.csv        one row per posture x swept coordinate x sample x muscle
        wrap_state.csv     engaged wraps per sample: stored arc, chord, shortfall
        continuity.csv     A4 residual per step between adjacent samples
        findings.jsonl     one record per finding
        summary.json       per-muscle status and counts
        verification.json  checks on the audit itself (these decide the run status)
        figures/*.png      heat map of A1 differences
        opensim.log        OpenSim's own log
        REPRODUCE.md       how to rerun without an agent

Findings about the model never make the run fail (design section 6). A run directory is never
overwritten; a failed run still gets a manifest saying why.
"""

from __future__ import annotations

import json
import shutil
import time
import traceback
from pathlib import Path
from typing import Any

from opensim_bio_mcp.analysis.geometry import DEFAULT_POSTURE_TOL, PostureController
from opensim_bio_mcp.audit import checks as ck
from opensim_bio_mcp.audit.inventory import build_inventory
from opensim_bio_mcp.audit.spec import AuditSpec, load_audit_spec
from opensim_bio_mcp.audit.sweep import run_sweeps
from opensim_bio_mcp.core.opensim_import import configure_opensim_logging, import_opensim
from opensim_bio_mcp.core.provenance import platform_info, repo_git_commit, sha256_file, software_versions, utc_now
from opensim_bio_mcp.core.workspace import Workspace
from opensim_bio_mcp.errors import ExperimentValidationError, ModelIntegrityError, OpenSimMCPError
from opensim_bio_mcp.experiments.runner import _new_run_dir, _write_csv, _write_json
from opensim_bio_mcp.experiments.schema import to_native
from opensim_bio_mcp.models.inspection import LoadedModel, load_model, motion_type, set_contains
from opensim_bio_mcp.models.registry import ResolvedModel, resolve_model

CLASSIFICATION = {
    "samples.csv": "simulated: OpenSim lengths, MomentArmSolver and finite differences of getLength (not measured)",
    "wrap_state.csv": "simulated: OpenSim wrap results on the current path (not measured)",
    "continuity.csv": "automated numerical check derived from samples.csv",
    "findings.jsonl": "automated software/numerical checks; NOT biomechanical validation",
    "summary.json": "automated software/numerical checks; NOT biomechanical validation",
    "inventory.json": "model metadata read from the .osim file",
    "verification.json": "checks on the audit computation itself",
}

SAMPLE_COLUMNS = ["posture", "coordinate", "sample", "value", "value_deg", "muscle", "audited", "spans", "check",
                  "length_m", "moment_arm_solver_m", "moment_arm_fd_h_m", "moment_arm_fd_h2_m", "fd_scheme", "fd_scheme_h2", "step_ratio",
                  "fd_converged", "fd_uncertainty_m", "abs_diff_m", "nonzero", "engaged_wraps", "classification",
                  "max_posture_deviation"]
WRAP_COLUMNS = ["posture", "coordinate", "sample", "value", "muscle", "wrap_object", "arc_m", "chord_m", "shortfall_m"]
CONT_COLUMNS = ["posture", "coordinate", "muscle", "sample", "sample_next", "value", "value_next", "residual_m",
                "residual_fd_m", "residual_solver_m", "smooth_error_estimate_m",
                "smooth_error_estimate_solver_m", "engaged_wraps", "classification"]


def _resolve(ws: Workspace, spec: AuditSpec) -> ResolvedModel:
    rm = resolve_model(ws, spec.model.ref)
    if spec.model.expected_sha256 and spec.model.expected_sha256 != rm.sha256:
        raise ModelIntegrityError(f"model sha256 {rm.sha256} != expected_sha256 {spec.model.expected_sha256} in spec")
    return rm


def validate_against_model(spec: AuditSpec, lm: LoadedModel) -> dict[str, Any]:
    """Model-aware validation. Returns {problems, warnings, resolved}; never raises for spec problems."""
    problems, warnings = [], []
    model = lm.model
    ctl = PostureController(lm)
    ms = model.getMuscles()
    if spec.muscles == "all":
        muscles = [ms.get(i).getName() for i in range(ms.getSize())]
    else:
        muscles = list(spec.muscles)
        problems += [f"muscle '{m}' not found" for m in muscles if not set_contains(ms, m)]
    grids: dict[str, list[float]] = {}
    for c in spec.coordinates:
        if c not in ctl.coords:
            problems.append(f"coordinate '{c}' not found")
            continue
        if c in ctl.locked:
            problems.append(f"coordinate '{c}' is locked and cannot be swept")
            continue
        if c in ctl.dependent:
            problems.append(f"coordinate '{c}' is dependent (constrained) and cannot be swept")
            continue
        co = ctl.coords[c]
        mt = motion_type(co)
        if mt != "rotational":
            problems.append(f"coordinate '{c}' is {mt}; audit v1 sweeps rotational coordinates only")
            continue
        lo, hi = float(co.getRangeMin()), float(co.getRangeMax())
        try:
            g = spec.grid(c, lo, hi, mt)
        except OpenSimMCPError as exc:
            problems.append(f"range for '{c}': {exc}")
            continue
        if min(g) < lo - DEFAULT_POSTURE_TOL or max(g) > hi + DEFAULT_POSTURE_TOL:
            problems.append(f"sweep of '{c}' leaves its range [{lo:.6g}, {hi:.6g}] (native units)")
            continue
        # range limits are stored with finite precision (e.g. 2.0944 for 120 deg): clip within the posture tolerance
        clipped = [min(max(v, lo), hi) for v in g]
        if clipped != g:
            warnings.append(f"sweep of '{c}': {sum(a != b for a, b in zip(g, clipped))} grid value(s) clipped to the "
                            f"stored range limits [{lo!r}, {hi!r}] (difference <= {DEFAULT_POSTURE_TOL:g})")
            g = clipped
        grids[c] = g
    postures: dict[str, dict[str, float]] = {}
    for p in spec.reference_postures:
        vals = {}
        for cv in p.values:
            if cv.coordinate not in ctl.coords:
                problems.append(f"posture {p.id}: coordinate '{cv.coordinate}' not found")
                continue
            try:
                vals[cv.coordinate] = to_native(cv.value, cv.unit, motion_type(ctl.coords[cv.coordinate]))
            except OpenSimMCPError as exc:
                problems.append(f"posture {p.id}: {exc}")
        problems += [f"posture {p.id}: {msg}" for msg in ctl.check_request(vals)]
        overridden = sorted(set(vals) & set(spec.coordinates))
        if overridden:
            warnings.append(f"posture {p.id} sets swept coordinate(s) {overridden}; each sweep overrides its own coordinate")
        postures[p.id] = vals
    return {"problems": problems, "warnings": warnings,
            "resolved": {"muscles": muscles, "grids": grids, "postures": postures}}


def validate_audit(ws: Workspace, spec_path: str | Path, *, with_model: bool = True) -> dict:
    src = ws.resolve(spec_path)
    spec, _ = load_audit_spec(src)
    out: dict[str, Any] = {"spec": ws.relative(src), "id": spec.id, "static_valid": True,
                           "assembly_budget": spec.assembly_budget()}
    if with_model:
        import_opensim()
        rm = _resolve(ws, spec)
        mv = validate_against_model(spec, load_model(rm.path))
        out.update({"model_valid": not mv["problems"], "problems": mv["problems"], "warnings": mv["warnings"],
                    "n_muscles": len(mv["resolved"]["muscles"])})
    return out


def run_audit(ws: Workspace, spec_path: str | Path, *, make_figures: bool = True) -> dict:
    src = ws.resolve(spec_path)
    spec, _ = load_audit_spec(src)
    spec_sha = sha256_file(src)
    stamp = utc_now().replace("-", "").replace(":", "")
    run_dir = _new_run_dir(ws.runs_dir / spec.id, f"{stamp}-{spec_sha[:8]}")
    shutil.copyfile(src, run_dir / "spec.json")
    manifest: dict[str, Any] = {
        "manifest_version": "opensim-mcp/run-manifest/v1",
        "kind": "audit",
        "audit_id": spec.id,
        "experiment_id": spec.id,
        "run_id": run_dir.name,
        "status": "running",
        "started_at": utc_now(),
        "spec": {"source": ws.relative(src), "sha256": spec_sha, "schema_version": spec.schema_version},
        "software": software_versions(include_opensim=False),
        "source_checkout": repo_git_commit(),
        "platform": platform_info(),
        "warnings": [],
        "classification": CLASSIFICATION,
    }
    _write_json(run_dir / "manifest.json", manifest)
    try:
        osim = import_opensim()
        manifest["software"] = software_versions(include_opensim=True)
        manifest["warnings"] += configure_opensim_logging(run_dir / "opensim.log")
        rm = _resolve(ws, spec)
        manifest["model"] = rm.to_dict(ws)
        lm = load_model(rm.path)
        manifest["numerics"] = {"assembly_accuracy": lm.assembly_accuracy}
        mv = validate_against_model(spec, lm)
        manifest["warnings"] += mv["warnings"]
        if mv["problems"]:
            raise ExperimentValidationError("Audit spec is invalid for this model", mv["problems"])
        res = mv["resolved"]

        inv = build_inventory(lm.model, res["muscles"], osim)
        _write_json(run_dir / "inventory.json", inv)
        audited = {m for m, r in inv["muscles"].items() if r["audited"]}
        spanned = {m: r.get("spanned_coordinates", []) for m, r in inv["muscles"].items()}

        fd_step = to_native(spec.tolerances.fd_step.value, spec.tolerances.fd_step.unit, "rotational")
        t0 = time.perf_counter()
        sw = run_sweeps(lm, coordinates=res["grids"], postures=res["postures"], muscles=res["muscles"],
                        spanned=spanned, audited=audited, fd_step=fd_step, osim=osim,
                        second_step_factor=spec.tolerances.fd_step.second_step_factor)
        wall = time.perf_counter() - t0
        tol = spec.tolerances
        ck.classify_rows(sw["rows"], tol.moment_arm_abs_m, tol.fd_step.second_step_factor)
        point_state = {m for m, r in inv["muscles"].items() if "conditional_or_moving_points" in r.get("flags", [])}
        cont = ck.continuity_rows(sw["rows"], tol.continuity_length_abs_m, point_state)
        findings = ck.findings_from(sw["rows"], cont, sw["wrap_rows"], tol.wrap_chord_abs_m, list(spec.checks),
                                    spanned=spanned)
        wrap_types = {w["wrap_object"]: w["type"] for rec in inv["muscles"].values() for w in rec.get("wraps", [])}
        ck.match_patterns(findings, sw["wrap_rows"], tol.wrap_chord_abs_m,
                          manifest["software"].get("opensim"), ck.load_known_patterns(), wrap_types=wrap_types)

        _write_csv(run_dir / "samples.csv", sw["rows"], SAMPLE_COLUMNS)
        _write_csv(run_dir / "wrap_state.csv", sw["wrap_rows"], WRAP_COLUMNS)
        _write_csv(run_dir / "continuity.csv", cont, CONT_COLUMNS)
        with open(run_dir / "findings.jsonl", "w") as f:
            for rec in findings:
                f.write(json.dumps(rec) + "\n")
        summary = ck.summarize(inv, findings)
        summary["note"] = ("Findings are numerical self-consistency results for this model and OpenSim build. "
                           "They say nothing about biomechanical validity.")
        _write_json(run_dir / "summary.json", summary)

        verification = _verification(rm, sw, spec)
        _write_json(run_dir / "verification.json", verification)
        manifest["cost"] = {
            "assemblies_budgeted": spec.assembly_budget(),
            "posture_evaluations": sw["evaluations"],
            "moment_arm_calls": len(sw["rows"]),
            "sweep_wall_time_s": wall,
            "wall_time_per_evaluation_s": wall / max(sw["evaluations"], 1),
            "note": "wall time includes moment-arm and wrap-state calls; machine-specific",
        }
        if make_figures:
            manifest["figures"] = _heatmap(run_dir, sw["rows"])
        failed = [c["id"] for c in verification["checks"] if c["status"] == "fail"]
        manifest["status"] = "succeeded" if not failed else "completed_with_failed_checks"
        manifest["failed_checks"] = failed
        manifest["n_findings"] = len(findings)
    except Exception as exc:  # report, never hide
        manifest["status"] = "failed"
        manifest["error"] = (exc.to_dict() if isinstance(exc, OpenSimMCPError)
                             else {"code": "unexpected", "type": type(exc).__name__, "message": str(exc)})
        manifest["traceback"] = traceback.format_exc()
    finally:
        manifest["finished_at"] = utc_now()
        (run_dir / "REPRODUCE.md").write_text(
            "# Reproduce this audit\n\nNo AI agent is needed. With opensim-bio-mcp installed:\n\n"
            "```bash\n"
            "opensim-bio-mcp fetch-models --workspace <WORKSPACE>   # if the model is not present\n"
            f"opensim-bio-mcp audit {ws.relative(src)} --workspace <WORKSPACE>\n"
            "```\n\n`spec.json` here is the exact input (sha256 in manifest.json). Same model sha256 and\n"
            "OpenSim build should give the same findings.\n")
        manifest["artifacts"] = {p.relative_to(run_dir).as_posix(): sha256_file(p)
                                 for p in sorted(run_dir.rglob("*")) if p.is_file() and p.name != "manifest.json"}
        _write_json(run_dir / "manifest.json", manifest)
    return summarize_audit(ws, run_dir)


def _verification(rm: ResolvedModel, sw: dict, spec: AuditSpec) -> dict:
    worst = sw["worst_posture_deviation"]
    audited = [r for r in sw["rows"] if r["audited"]]
    inconclusive = [r for r in audited if r["classification"] == "inconclusive"]
    converged = sum(1 for r in audited if r["fd_converged"])
    checks = [
        {"id": "model_integrity", "type": "software", "status": "pass" if rm.pinned else "recorded",
         "summary": ("model bytes match upstream-pinned git blob sha1" if rm.pinned
                     else "user-supplied model: sha256 recorded, not pinned upstream"),
         "details": {"sha256": rm.sha256, "git_blob_sha1": rm.git_blob_sha1}},
        {"id": "posture_held", "type": "numerical",
         "status": "pass" if worst["deviation"] <= DEFAULT_POSTURE_TOL else "fail",
         "summary": (f"max |achieved - requested| over {sw['evaluations']} evaluations = "
                     f"{worst['deviation']:.3g} (tol {DEFAULT_POSTURE_TOL:g})"),
         "details": worst},
        {"id": "fd_convergence", "type": "numerical", "status": "pass" if not inconclusive else "warn",
         "summary": (f"{converged}/{len(audited)} rows with |r_fd(h) - r_fd({spec.tolerances.fd_step.second_step_factor:g} h)| < "
                     f"{spec.tolerances.moment_arm_abs_m / 10:g} m; {len(inconclusive)} inconclusive rows"),
         "details": {"fd_step": spec.tolerances.fd_step.model_dump()}},
    ]
    return {"note": "Checks on the audit computation. Findings about the model are in findings.jsonl and "
                    "summary.json and do not affect the run status.",
            "checks": checks}


def _heatmap(run_dir: Path, rows: list[dict]) -> list[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    a1 = [r for r in rows if r.get("check") == "moment_arm_consistency"]
    if not a1:
        return []
    muscles = sorted({r["muscle"] for r in a1})
    coords = sorted({r["coordinate"] for r in a1})
    grid = np.full((len(muscles), len(coords)), np.nan)
    for r in a1:
        i, j = muscles.index(r["muscle"]), coords.index(r["coordinate"])
        grid[i, j] = np.nanmax([grid[i, j], 1000 * r["abs_diff_m"]])
    fig, ax = plt.subplots(figsize=(1.2 + 0.9 * len(coords), 1.0 + 0.18 * len(muscles)))
    im = ax.imshow(np.log10(np.maximum(grid, 1e-9)), aspect="auto", cmap="viridis")
    ax.set_xticks(range(len(coords)), coords, rotation=45, ha="right", fontsize=7)
    ax.set_yticks(range(len(muscles)), muscles, fontsize=6)
    fig.colorbar(im, ax=ax, label="log10 max |r_solver - (-dL/dq)| [mm]")
    ax.set_title("A1 moment-arm consistency (spanning pairs; blank = not spanned)", fontsize=8)
    fig.tight_layout()
    (run_dir / "figures").mkdir(exist_ok=True)
    out = run_dir / "figures" / "moment_arm_consistency_heatmap.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return [out.relative_to(run_dir).as_posix()]


def summarize_audit(ws: Workspace, run_dir: Path) -> dict:
    run_dir = ws.resolve(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    out = {"run_dir": ws.relative(run_dir), "audit_id": manifest.get("audit_id"),
           "status": manifest.get("status"), "failed_checks": manifest.get("failed_checks", []),
           "warnings": manifest.get("warnings", []), "error": manifest.get("error"),
           "cost": manifest.get("cost"), "software": manifest.get("software")}
    summ = run_dir / "summary.json"
    if summ.is_file():
        s = json.loads(summ.read_text())
        out.update({"muscles_by_status": s["muscles_by_status"],
                    "findings_by_check_and_class": s["findings_by_check_and_class"],
                    "n_findings": s["n_findings"]})
        fl = run_dir / "findings.jsonl"
        recs = [json.loads(x) for x in fl.read_text().splitlines()] if fl.is_file() else []
        key = lambda f: -(f.get("max_abs_diff_m") or f.get("max_shortfall_m") or f.get("max_residual_m") or 0)
        out["largest_findings"] = [
            {k: f.get(k) for k in ("check", "muscle", "coordinate", "reference_posture", "range_deg", "range_native",
                                   "max_abs_diff_m", "max_shortfall_m", "max_residual_m", "classification",
                                   "pattern", "pattern_note")}
            for f in sorted((f for f in recs if f["classification"] not in ("expected_event",)), key=key)[:15]]
    ver = run_dir / "verification.json"
    if ver.is_file():
        out["checks"] = [{k: c.get(k) for k in ("id", "status", "summary")}
                         for c in json.loads(ver.read_text())["checks"]]
    return out
