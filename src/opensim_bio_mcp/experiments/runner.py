"""Execute an experiment spec and write a self-describing run directory.

    runs/<experiment_id>/<UTC timestamp>-<spec sha256[:8]>/
        spec.json            byte-for-byte copy of the input spec
        manifest.json        status, versions, platform, model provenance, artifact hashes
        model_snapshot.json  coordinates (ranges, units, locked/dependent) and selected muscles
        lengths.csv          musculotendon length per condition x sample x muscle
        moment_arms.csv      moment arm (+ finite-difference check) per condition x sample x muscle x coordinate
        posture.csv          requested vs achieved value of every coordinate at every sample
        verification.json    automated checks and their outcomes
        figures/*.png        plots generated from the CSVs above
        opensim.log          OpenSim's own log
        REPRODUCE.md         how to re-run without any AI agent

A run directory is never overwritten. A failed run still gets a manifest that
says it failed and why.
"""

from __future__ import annotations

import csv
import json
import math
import shutil
import traceback
from collections import defaultdict
from pathlib import Path
from typing import Any

from opensim_bio_mcp.analysis.geometry import PostureController, coordinate_sweep
from opensim_bio_mcp.core.opensim_import import configure_opensim_logging, import_opensim
from opensim_bio_mcp.core.provenance import (
    platform_info,
    repo_git_commit,
    sha256_file,
    software_versions,
    utc_now,
)
from opensim_bio_mcp.core.workspace import Workspace
from opensim_bio_mcp.errors import ExperimentValidationError, ModelIntegrityError, OpenSimMCPError
from opensim_bio_mcp.experiments.schema import ExperimentSpec, load_spec, to_native
from opensim_bio_mcp.models.inspection import (
    LoadedModel,
    coordinate_info,
    load_model,
    motion_type,
    muscle_info,
    set_contains,
)
from opensim_bio_mcp.models.registry import ResolvedModel, resolve_model

SPAN_THRESHOLD_M = 1e-5  # |r| below this everywhere => muscle treated as not spanning the coordinate

CLASSIFICATION = {
    "lengths.csv": "simulated: computed by OpenSim from model geometry (not measured)",
    "moment_arms.csv": "simulated: OpenSim MomentArmSolver + finite-difference check (not measured)",
    "posture.csv": "simulation input/state record",
    "model_snapshot.json": "model metadata read from the .osim file",
    "verification.json": "automated software/numerical checks; NOT biomechanical validation",
}


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def validate_against_model(spec: ExperimentSpec, lm: LoadedModel) -> dict[str, Any]:
    """Check a spec against the loaded model and convert values to native units.

    Returns {"problems": [...], "warnings": [...], "resolved": {...}}. Any
    problem means the experiment must not run.
    """
    problems: list[str] = []
    warnings: list[str] = []
    model, state = lm.model, lm.state
    cs = model.getCoordinateSet()
    ctl = PostureController(lm)
    resolved: dict[str, Any] = {"conditions": {}}

    def coord_or_problem(name: str, where: str):
        if not set_contains(cs, name):
            problems.append(f"{where}: coordinate '{name}' not in model")
            return None
        return cs.get(name)

    sc = coord_or_problem(spec.sweep.coordinate, "sweep")
    if sc is not None:
        mt = motion_type(sc)
        try:
            vals = [to_native(v, spec.sweep.unit, mt) for v in spec.sweep.values()]
        except ExperimentValidationError as exc:
            problems.append(f"sweep: {exc}")
            vals = []
        lo, hi = float(sc.getRangeMin()), float(sc.getRangeMax())
        eps = 1e-12
        out = [v for v in vals if v < lo - eps or v > hi + eps]
        if out:
            problems.append(
                f"sweep: {len(out)} value(s) outside {spec.sweep.coordinate} range "
                f"[{lo:.6g}, {hi:.6g}] {'rad' if mt == 'rotational' else 'm'}"
            )
        if spec.sweep.coordinate in ctl.locked:
            problems.append(f"sweep: {spec.sweep.coordinate} is locked in the model")
        if spec.sweep.coordinate in ctl.dependent:
            problems.append(f"sweep: {spec.sweep.coordinate} is dependent and cannot be driven")
        resolved["sweep_values_native"] = vals
        resolved["sweep_motion_type"] = mt

    for cond in spec.conditions:
        native: dict[str, float] = {}
        for fp in cond.fixed_posture:
            c = coord_or_problem(fp.coordinate, f"condition {cond.id}")
            if c is None:
                continue
            try:
                v = to_native(fp.value, fp.unit, motion_type(c))
            except ExperimentValidationError as exc:
                problems.append(f"condition {cond.id}: {fp.coordinate}: {exc}")
                continue
            lo, hi = float(c.getRangeMin()), float(c.getRangeMax())
            if not (lo - 1e-12 <= v <= hi + 1e-12):
                problems.append(f"condition {cond.id}: {fp.coordinate}={fp.value} {fp.unit} outside range")
            native[fp.coordinate] = v
        problems.extend(f"condition {cond.id}: {p}" for p in ctl.check_request(native))
        resolved["conditions"][cond.id] = native

    muscles = model.getMuscles()
    for m in spec.outputs.muscles:
        if not set_contains(muscles, m):
            problems.append(f"outputs: muscle '{m}' not in model")
    for c in spec.outputs.moment_arm_coordinates:
        co = coord_or_problem(c, "outputs.moment_arm_coordinates")
        if co is not None and motion_type(co) != "rotational":
            warnings.append(f"{c} is not rotational; its 'moment arm' is dimensionless (dL/dq of a translation)")

    v = spec.verification
    if v.finite_difference:
        if v.fd_step_unit == "deg":
            resolved["fd_step_native"] = math.radians(v.fd_step)
        elif v.fd_step_unit == "rad":
            resolved["fd_step_native"] = v.fd_step
        else:
            problems.append("verification.fd_step_unit must be deg or rad for rotational coordinates")
    resolved["locked_coordinates"] = sorted(ctl.locked)
    resolved["dependent_coordinates"] = sorted(ctl.dependent)
    if ctl.dependent:
        warnings.append(
            "dependent coordinates (determined by constraints, reported per sample): "
            + ", ".join(sorted(ctl.dependent))
        )
    return {"problems": problems, "warnings": warnings, "resolved": resolved}


def validate_experiment(ws: Workspace, spec_path: str | Path, *, with_model: bool = True) -> dict:
    path = ws.resolve(spec_path)
    spec, _ = load_spec(path)
    result: dict[str, Any] = {
        "spec": ws.relative(path),
        "experiment_id": spec.id,
        "schema_valid": True,
        "assembly_budget": spec.assembly_budget(),
        "independent_variables": spec.independent_variables(),
    }
    if with_model:
        rm = _resolve_and_check(ws, spec)
        lm = load_model(rm.path)
        mv = validate_against_model(spec, lm)
        result.update(
            model=rm.to_dict(ws),
            model_valid=not mv["problems"],
            problems=mv["problems"],
            warnings=mv["warnings"],
            locked_coordinates=mv["resolved"]["locked_coordinates"],
            dependent_coordinates=mv["resolved"]["dependent_coordinates"],
        )
    return result


def _resolve_and_check(ws: Workspace, spec: ExperimentSpec) -> ResolvedModel:
    rm = resolve_model(ws, spec.model.ref)
    if spec.model.expected_sha256 and spec.model.expected_sha256 != rm.sha256:
        raise ModelIntegrityError(
            f"model sha256 {rm.sha256} != expected_sha256 {spec.model.expected_sha256} in spec"
        )
    return rm


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def run_experiment(ws: Workspace, spec_path: str | Path, *, make_figures: bool = True) -> dict:
    src = ws.resolve(spec_path)
    spec, _raw = load_spec(src)  # static validation before anything is written
    spec_sha = sha256_file(src)
    stamp = utc_now().replace("-", "").replace(":", "")
    run_dir = _new_run_dir(ws.runs_dir / spec.id, f"{stamp}-{spec_sha[:8]}")
    shutil.copyfile(src, run_dir / "spec.json")

    manifest: dict[str, Any] = {
        "manifest_version": "opensim-mcp/run-manifest/v1",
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
        import_opensim()
        manifest["software"] = software_versions(include_opensim=True)
        manifest["warnings"] += configure_opensim_logging(run_dir / "opensim.log")

        rm = _resolve_and_check(ws, spec)
        manifest["model"] = rm.to_dict(ws)
        lm = load_model(rm.path)
        manifest["numerics"] = {"assembly_accuracy": lm.assembly_accuracy}
        mv = validate_against_model(spec, lm)
        manifest["warnings"] += mv["warnings"]
        if mv["problems"]:
            raise ExperimentValidationError("Experiment is invalid for this model", mv["problems"])
        res = mv["resolved"]

        _write_json(run_dir / "model_snapshot.json", _snapshot(lm, spec))

        per_condition = {}
        for cond in spec.conditions:
            per_condition[cond.id] = coordinate_sweep(
                lm,
                sweep_coordinate=spec.sweep.coordinate,
                values=res["sweep_values_native"],
                fixed_posture=res["conditions"][cond.id],
                muscles=list(spec.outputs.muscles),
                moment_arm_coordinates=list(spec.outputs.moment_arm_coordinates),
                fd_step=res.get("fd_step_native") if spec.verification.finite_difference else None,
                posture_tol=spec.verification.posture_abs_tol,
            )
            manifest["warnings"] += [f"[{cond.id}] {w}" for w in per_condition[cond.id]["warnings"]]

        _write_tables(run_dir, spec, per_condition)
        checks = _verification(spec, rm, per_condition)
        _write_json(run_dir / "verification.json", checks)

        if make_figures:
            from opensim_bio_mcp.visualization.plots import plot_run

            manifest["figures"] = plot_run(run_dir)

        failed = [c["id"] for c in checks["checks"] if c["status"] == "fail"]
        manifest["status"] = "succeeded" if not failed else "completed_with_failed_checks"
        manifest["failed_checks"] = failed
    except Exception as exc:  # report, never hide
        manifest["status"] = "failed"
        manifest["error"] = (
            exc.to_dict() if isinstance(exc, OpenSimMCPError)
            else {"code": "unexpected", "type": type(exc).__name__, "message": str(exc)}
        )
        manifest["traceback"] = traceback.format_exc()
    finally:
        manifest["finished_at"] = utc_now()
        _write_reproduce(run_dir, ws, src)
        manifest["artifacts"] = {
            p.relative_to(run_dir).as_posix(): sha256_file(p)
            for p in sorted(run_dir.rglob("*"))
            if p.is_file() and p.name != "manifest.json"
        }
        _write_json(run_dir / "manifest.json", manifest)

    return summarize_run(ws, run_dir)


def summarize_run(ws: Workspace, run_dir: Path) -> dict:
    run_dir = ws.resolve(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    out = {
        "run_dir": ws.relative(run_dir),
        "experiment_id": manifest.get("experiment_id"),
        "status": manifest.get("status"),
        "failed_checks": manifest.get("failed_checks", []),
        "warnings": manifest.get("warnings", []),
        "error": manifest.get("error"),
        "artifacts": sorted(manifest.get("artifacts", {})),
        "model": manifest.get("model"),
        "software": manifest.get("software"),
    }
    ver = run_dir / "verification.json"
    if ver.is_file():
        out["checks"] = [
            {k: c.get(k) for k in ("id", "status", "summary")}
            for c in json.loads(ver.read_text())["checks"]
        ]
    return out


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _new_run_dir(parent: Path, base: str) -> Path:
    """Create a fresh run directory; never reuse or overwrite an existing one."""
    parent.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        candidate = parent / (base if n == 1 else f"{base}-{n}")
        try:
            candidate.mkdir(exist_ok=False)
            return candidate
        except FileExistsError:
            continue
    raise RuntimeError(f"could not allocate a run directory under {parent}")


def _snapshot(lm: LoadedModel, spec: ExperimentSpec) -> dict:
    cs = lm.model.getCoordinateSet()
    ms = lm.model.getMuscles()
    return {
        "model_name": lm.model.getName(),
        "coordinates": [coordinate_info(cs.get(i), lm.state) for i in range(cs.getSize())],
        "selected_muscles": [muscle_info(ms.get(m)) for m in spec.outputs.muscles],
        "constraints": [
            {"name": c.getName(), "type": c.getConcreteClassName()}
            for c in (lm.model.getConstraintSet().get(i) for i in range(lm.model.getConstraintSet().getSize()))
        ],
    }


def _sweep_cols(spec: ExperimentSpec, sample: dict) -> dict:
    cols = {"sweep_value_native": sample["value"]}
    if "value_deg" in sample:
        cols["sweep_value_deg"] = sample["value_deg"]
    return cols


def _write_tables(run_dir: Path, spec: ExperimentSpec, per_condition: dict) -> None:
    lengths, arms, posture = [], [], []
    for cid, res in per_condition.items():
        samples = {s["index"]: s for s in res["samples"]}
        for r in res["lengths"]:
            lengths.append({"condition": cid, **r, **_sweep_cols(spec, samples[r["sample"]])})
        for r in res["moment_arms"]:
            arms.append({"condition": cid, **r, **_sweep_cols(spec, samples[r["sample"]])})
        for r in res["posture"]:
            posture.append({"condition": cid, **r})
    _write_csv(run_dir / "lengths.csv", lengths,
               ["condition", "sample", "sweep_value_native", "sweep_value_deg", "muscle", "musculotendon_length_m"])
    _write_csv(run_dir / "moment_arms.csv", arms,
               ["condition", "sample", "sweep_value_native", "sweep_value_deg", "muscle", "coordinate",
                "moment_arm_m", "moment_arm_fd_m", "fd_scheme", "abs_diff_m"])
    _write_csv(run_dir / "posture.csv", posture,
               ["condition", "sample", "coordinate", "role", "requested", "achieved"])


def _verification(spec: ExperimentSpec, rm: ResolvedModel, per_condition: dict) -> dict:
    v = spec.verification
    checks: list[dict] = []

    checks.append({
        "id": "model_integrity",
        "type": "software",
        "status": "pass" if rm.pinned else "recorded",
        "summary": ("model bytes match upstream-pinned git blob sha1"
                    if rm.pinned else "user-supplied model: sha256 recorded, not pinned upstream"),
        "details": {"sha256": rm.sha256, "git_blob_sha1": rm.git_blob_sha1},
    })

    worst = max((s["max_posture_deviation"], cid, s["index"], s["worst_coordinate"])
                for cid, r in per_condition.items() for s in r["samples"])
    checks.append({
        "id": "posture_held",
        "type": "numerical",
        "status": "pass" if worst[0] <= v.posture_abs_tol else "fail",
        "summary": f"max |achieved - requested| = {worst[0]:.3g} (tol {v.posture_abs_tol:g})",
        "details": {"worst": {"deviation": worst[0], "condition": worst[1], "sample": worst[2], "coordinate": worst[3]}},
    })

    if v.finite_difference:
        rows = [dict(r, condition=cid) for cid, res in per_condition.items()
                for r in res["moment_arms"] if "abs_diff_m" in r]
        bad = sorted((r for r in rows if r["abs_diff_m"] > v.moment_arm_abs_tol_m),
                     key=lambda r: -r["abs_diff_m"])
        max_diff = max((r["abs_diff_m"] for r in rows), default=0.0)
        checks.append({
            "id": "moment_arm_fd_agreement",
            "type": "numerical",
            "status": "pass" if rows and not bad else ("fail" if bad else "not_run"),
            "summary": (f"{len(rows) - len(bad)}/{len(rows)} samples within {v.moment_arm_abs_tol_m:g} m; "
                        f"max |r_solver - (-dL/dq)| = {max_diff:.3g} m"),
            "details": {
                "definition": "r_fd = -dL/dq by central (or one-sided 3-point at range ends) difference",
                "fd_step": v.fd_step, "fd_step_unit": v.fd_step_unit,
                "tolerance_m": v.moment_arm_abs_tol_m,
                "tolerance_rationale": v.tolerance_rationale,
                "worst_rows": bad[:20],
            },
        })

    span = defaultdict(float)
    for res in per_condition.values():
        for r in res["moment_arms"]:
            span[(r["muscle"], r["coordinate"])] = max(span[(r["muscle"], r["coordinate"])], abs(r["moment_arm_m"]))
    non_spanning = sorted(f"{m} / {c}" for (m, c), x in span.items() if x < SPAN_THRESHOLD_M)
    checks.append({
        "id": "muscle_spans_coordinate",
        "type": "model_sanity",
        "status": "pass" if not non_spanning else "warn",
        "summary": ("every selected muscle has a non-zero moment arm about every selected coordinate"
                    if not non_spanning else f"{len(non_spanning)} muscle/coordinate pair(s) with |r| < {SPAN_THRESHOLD_M:g} m everywhere"),
        "details": {"max_abs_moment_arm_m": {f"{m} / {c}": x for (m, c), x in sorted(span.items())},
                    "non_spanning": non_spanning},
    })

    for chk in v.invariance_checks:
        checks.append(_invariance(chk, per_condition))

    return {
        "note": ("These checks establish software and numerical consistency of the computation. "
                 "They do not establish that the model represents any real person (biomechanical validity)."),
        "checks": checks,
    }


def _invariance(chk, per_condition: dict) -> dict:
    def series(cid: str, muscle: str) -> dict[int, float]:
        res = per_condition[cid]
        if chk.quantity == "musculotendon_length":
            return {r["sample"]: r["musculotendon_length_m"] for r in res["lengths"] if r["muscle"] == muscle}
        return {r["sample"]: r["moment_arm_m"] for r in res["moment_arms"]
                if r["muscle"] == muscle and r["coordinate"] == chk.coordinate}

    worst = {}
    ref_id = chk.across_conditions[0]
    for m in chk.muscles:
        ref = series(ref_id, m)
        dev = 0.0
        for cid in chk.across_conditions[1:]:
            other = series(cid, m)
            dev = max([dev] + [abs(other[k] - ref[k]) for k in ref])
        worst[m] = dev
    max_dev = max(worst.values())
    return {
        "id": chk.id,
        "type": "model_sanity",
        "status": "pass" if max_dev <= chk.abs_tol_m else "fail",
        "summary": f"{chk.description}: max deviation across {chk.across_conditions} = {max_dev:.3g} m (tol {chk.abs_tol_m:g})",
        "details": {"max_deviation_m_by_muscle": worst, "quantity": chk.quantity, "coordinate": chk.coordinate},
    }


def _write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt(r.get(k)) for k in columns})


def _fmt(v):
    if isinstance(v, float):
        return repr(v)  # full double precision, round-trippable
    return "" if v is None else v


def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n")


def _write_reproduce(run_dir: Path, ws: Workspace, src: Path) -> None:
    (run_dir / "REPRODUCE.md").write_text(
        "# Reproduce this run\n\n"
        "No AI agent is needed. From the opensim-bio-mcp repository, with the conda env active:\n\n"
        "```bash\n"
        "conda activate opensim-bio-mcp\n"
        f"opensim-bio-mcp fetch-models --workspace <WORKSPACE>   # if the model is not present\n"
        f"opensim-bio-mcp run-experiment {ws.relative(src)} --workspace <WORKSPACE>\n"
        "```\n\n"
        "`spec.json` in this folder is the exact input used (its sha256 is in manifest.json).\n"
        "Compare the new run's CSVs with this run's: same model sha256 and OpenSim version\n"
        "should give identical values (the computation is deterministic).\n"
    )
