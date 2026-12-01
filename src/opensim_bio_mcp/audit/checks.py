"""A1-A4: classify sampled rows, group them into findings, and match findings to known patterns.

Pure functions over the rows produced by `audit.sweep.run_sweeps`; no OpenSim calls here.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from importlib import resources
from typing import Any, Iterable

CHECK_VERSIONS = {
    "moment_arm_consistency": 2,  # v2 (D-027): inconclusive rule d - u > tol; default second FD step 2h
    "uncrossed_coordinate_moment_arm": 2,
    "wrap_arc_chord": 2,
    "path_continuity": 2,
}

ASSUMPTIONS = {
    "moment_arm_consistency": "r = -dL/dq for a frictionless, workless path whose length is the length of the force path (Sherman et al. 2013)",
    "uncrossed_coordinate_moment_arm": "a muscle has zero moment arm about a coordinate outside its spanned set (inventory)",
    "wrap_arc_chord": "the stored wrapped length of an engaged wrap is at least the chord between its tangent points",
    "path_continuity": "L(q) changes smoothly except where a wrap engages or releases or a path point changes state",
}

LIMITATION = "numerical consistency only; says nothing about biomechanical validity"


# ---------------------------------------------------------------------------
# Row classification
# ---------------------------------------------------------------------------

def classify_rows(rows: list[dict], tol_m: float, step_factor: float = 2.0) -> None:
    """Adds `check` and `classification` to every audited row, in place.

    The finite-difference uncertainty u = |r_fd(h) - r_fd(k h)| is the change between the two steps.
    A1 (spanning muscles): with d = |r_solver - r_fd(h)|, d <= tol is `consistent`; d - u > tol is
    `inconsistent` (the excess cannot be explained by the FD); otherwise `inconclusive`.
    A2 (muscles that do not span the swept coordinate): the same rule applied to |r_solver| and to
    |r_fd(h)|, each of which should be zero.
    `fd_converged` (u < tol/10) is recorded separately.

    Step-ratio diagnosis (D-027), for rows that exceed the tolerance and use central differences at both
    steps: rho = (r_fd(h) - r_solver) / (r_fd(k h) - r_solver). A genuine inconsistency does not depend
    on the step (rho ~ 1); a length jump inside the stencil gives an excess proportional to 1/h
    (rho ~ k); truncation gives an excess proportional to h^2 (rho ~ 1/k^2). When rho is closest (in
    log scale) to k, the row is classified `discontinuity_in_stencil`: -dL/dq is undefined there and the
    row says nothing about the moment arm.
    """
    import math

    for r in rows:
        if not r["audited"]:
            r["check"], r["classification"] = None, "not_audited"
            continue
        u = abs(r["moment_arm_fd_h_m"] - r["moment_arm_fd_h2_m"])
        r["fd_uncertainty_m"] = u
        r["fd_converged"] = u < tol_m / 10
        r["abs_diff_m"] = abs(r["moment_arm_solver_m"] - r["moment_arm_fd_h_m"])
        if r["spans"]:
            r["check"] = "moment_arm_consistency"
            exceeded, beyond = r["abs_diff_m"] > tol_m, r["abs_diff_m"] - u > tol_m
            r["nonzero"] = None
        else:
            r["check"] = "uncrossed_coordinate_moment_arm"
            s, f = abs(r["moment_arm_solver_m"]), abs(r["moment_arm_fd_h_m"])
            exceeded = s > tol_m or f > tol_m
            beyond = s > tol_m or f - u > tol_m  # the solver value carries no FD uncertainty
            r["nonzero"] = ("both" if s > tol_m and f > tol_m else "solver" if s > tol_m else "fd" if f > tol_m else None)
        r["step_ratio"] = None
        if not exceeded:
            r["classification"] = "consistent"
            continue
        e1 = r["moment_arm_fd_h_m"] - r["moment_arm_solver_m"]
        e2 = r["moment_arm_fd_h2_m"] - r["moment_arm_solver_m"]
        if (r.get("fd_scheme") == "central" and r.get("fd_scheme_h2", "central") == "central"
                and e2 != 0 and e1 / e2 > 0 and abs(e1) > tol_m):
            rho = e1 / e2
            r["step_ratio"] = rho
            targets = {"genuine": 1.0, "jump": step_factor, "truncation": 1.0 / step_factor ** 2}
            nearest = min(targets, key=lambda t: abs(math.log(rho) - math.log(targets[t])))
            if nearest == "jump":
                r["classification"] = "discontinuity_in_stencil"
                continue
        r["classification"] = "inconsistent" if beyond else "inconclusive"


def continuity_rows(rows: list[dict], tol_m: float, point_state_muscles: set[str]) -> list[dict]:
    """A4: per step between adjacent samples, residual |dL + mean(r_fd) * dq| of the trapezoid rule.

    For a smooth L the residual is the trapezoid truncation error, about dq^3/12 times the third
    derivative of L. It is estimated per step from the second difference of r_fd at the step's ends,
    est = dq/12 * max|r[i+1] - 2 r[i] + r[i-1]|. A step is flagged only when the residual exceeds both
    `tol_m` and 2 * est; a slope discontinuity inside a step gives a residual of about three times est.

    Check version 2 (phase-2 review, D-027): the test is applied twice, with the derivative (and its
    curvature estimate) taken from -dL/dq by finite differences and from the solver moment arm. A step is
    flagged when the solver view flags it and either the FD view also flags it or an endpoint sample was
    classified `discontinuity_in_stencil` (classify_rows must run first). A real discontinuity of L is
    large in the solver view. A moment-arm defect (A1) inflates only the solver view, and is not
    corroborated. A finite-difference stencil that straddles a length jump corrupts the FD view (both
    its residual and its curvature estimate), so the step-ratio diagnosis corroborates instead; the
    solver residual is then reported, otherwise the smaller of the two.
    """
    seq = defaultdict(list)
    for r in rows:
        if r["audited"]:
            seq[(r["posture"], r["coordinate"], r["muscle"])].append(r)
    out = []
    for (pid, c, m), rs in seq.items():
        rs.sort(key=lambda x: x["sample"])
        views = {}
        for key in ("moment_arm_fd_h_m", "moment_arm_solver_m"):
            r = [x[key] for x in rs]
            views[key] = (r, [None] + [abs(r[i + 1] - 2 * r[i] + r[i - 1]) for i in range(1, len(r) - 1)] + [None])
        for i, (a, b) in enumerate(zip(rs, rs[1:])):
            dq = b["value"] - a["value"]
            dl = b["length_m"] - a["length_m"]
            flagged_by, res, ests = {}, {}, {}
            for key, (r, d2) in views.items():
                res[key] = abs(dl + 0.5 * (r[i] + r[i + 1]) * dq)
                curv = [x for x in (d2[i], d2[i + 1]) if x is not None]
                ests[key] = abs(dq) / 12 * max(curv) if curv else 0.0
                flagged_by[key] = res[key] > tol_m and res[key] > 2 * ests[key]
            resid_fd, resid_solver = res["moment_arm_fd_h_m"], res["moment_arm_solver_m"]
            est = ests["moment_arm_fd_h_m"]
            straddle = any(x.get("classification") == "discontinuity_in_stencil" for x in (a, b))
            # A discontinuity of L must show in the solver view, and be corroborated either by the FD view or,
            # where an FD stencil straddles the jump (which corrupts the FD view), by the step-ratio diagnosis.
            flagged = flagged_by["moment_arm_solver_m"] and (flagged_by["moment_arm_fd_h_m"] or straddle)
            resid = resid_solver if straddle else min(resid_fd, resid_solver)
            if not flagged:
                cls = "consistent"
            elif a["engaged_wraps"] != b["engaged_wraps"]:
                cls = "expected_event"
            elif m in point_state_muscles:
                cls = "possible_point_state_change"
            else:
                cls = "unexplained_discontinuity"
            out.append({"posture": pid, "coordinate": c, "muscle": m, "sample": a["sample"],
                        "sample_next": b["sample"], "value": a["value"], "value_next": b["value"],
                        "residual_m": resid, "residual_fd_m": resid_fd, "residual_solver_m": resid_solver,
                        "smooth_error_estimate_m": est, "smooth_error_estimate_solver_m": ests["moment_arm_solver_m"],
                        "engaged_wraps": [a["engaged_wraps"], b["engaged_wraps"]],
                        "classification": cls})
    return out


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------

def _runs(items: list[dict], key) -> Iterable[list[dict]]:
    """Group items (sorted by sample) into runs of consecutive samples with the same key."""
    run: list[dict] = []
    for it in items:
        if run and (it["sample"] != run[-1]["sample"] + 1 or key(it) != key(run[-1])):
            yield run
            run = []
        run.append(it)
    if run:
        yield run


def _range(run: list[dict]) -> dict:
    vals = [r["value"] for r in run] + [r.get("value_next") for r in run if r.get("value_next") is not None]
    out = {"samples": [run[0]["sample"], run[-1].get("sample_next", run[-1]["sample"])],
           "range_native": [min(vals), max(vals)], "n_samples": len(run)}
    degs = [r.get("value_deg") for r in run if r.get("value_deg") is not None]
    if degs:
        out["range_deg"] = [min(degs), max(degs)]
    return out


def findings_from(rows: list[dict], cont: list[dict], wrap_rows: list[dict], wrap_tol: float,
                  checks: list[str], spanned: dict[str, list[str]] | None = None) -> list[dict]:
    """Group classified rows into findings. A3 findings are kept only for muscles that span the swept
    coordinate (`spanned`); for the others the wrap state does not change along the sweep (check
    version 2)."""
    out: list[dict] = []
    groups = defaultdict(list)
    for r in rows:
        if r.get("check") in checks and r["classification"] in ("inconsistent", "inconclusive", "discontinuity_in_stencil"):
            groups[(r["check"], r["posture"], r["coordinate"], r["muscle"])].append(r)
    for (chk, pid, c, m), items in groups.items():
        items.sort(key=lambda x: x["sample"])
        for run in _runs(items, key=lambda x: x["classification"]):
            f = {"check": chk, "check_version": CHECK_VERSIONS[chk], "muscle": m, "coordinate": c,
                 "reference_posture": pid, **_range(run),
                 "max_abs_diff_m": max(x["abs_diff_m"] for x in run),
                 "max_abs_solver_m": max(abs(x["moment_arm_solver_m"]) for x in run),
                 "max_abs_fd_m": max(abs(x["moment_arm_fd_h_m"]) for x in run),
                 "fd_converged": all(x["fd_converged"] for x in run),
                 "engaged_wraps": sorted({x["engaged_wraps"] for x in run}),
                 "classification": run[0]["classification"]}
            if chk == "uncrossed_coordinate_moment_arm":
                f["nonzero"] = sorted({x["nonzero"] for x in run if x["nonzero"]})
            out.append(f)

    if "wrap_arc_chord" in checks:
        wg = defaultdict(list)
        for w in wrap_rows:
            if spanned is not None and w["coordinate"] not in spanned.get(w["muscle"], []):
                continue
            if w["shortfall_m"] > wrap_tol:
                wg[(w["posture"], w["coordinate"], w["muscle"], w["wrap_object"])].append(w)
        for (pid, c, m, wo), items in wg.items():
            items.sort(key=lambda x: x["sample"])
            for run in _runs(items, key=lambda x: True):
                out.append({"check": "wrap_arc_chord", "check_version": 2, "muscle": m, "coordinate": c,
                            "reference_posture": pid, "wrap_object": wo, **_range(run),
                            "max_shortfall_m": max(x["shortfall_m"] for x in run),
                            "classification": "inconsistent"})

    if "path_continuity" in checks:
        cg = defaultdict(list)
        for s in cont:
            if s["classification"] != "consistent":
                cg[(s["posture"], s["coordinate"], s["muscle"])].append(s)
        for (pid, c, m), items in cg.items():
            items.sort(key=lambda x: x["sample"])
            for run in _runs(items, key=lambda x: x["classification"]):
                out.append({"check": "path_continuity", "check_version": 2, "muscle": m, "coordinate": c,
                            "reference_posture": pid, **_range(run),
                            "max_residual_m": max(x["residual_m"] for x in run),
                            "engaged_wraps": sorted({w for x in run for w in x["engaged_wraps"]}),
                            "classification": run[0]["classification"]})

    for f in out:
        f["assumption"] = ASSUMPTIONS[f["check"]]
        f["limitations"] = [LIMITATION]
    out.sort(key=lambda f: (f["muscle"], f["check"], f["reference_posture"], f["coordinate"], f["samples"][0]))
    return out


# ---------------------------------------------------------------------------
# Known patterns
# ---------------------------------------------------------------------------

def load_known_patterns() -> dict:
    text = resources.files("opensim_bio_mcp.audit").joinpath("known_patterns.json").read_text("utf-8")
    return json.loads(text)


def opensim_build_date(version: str | None) -> str | None:
    """'version 4.6-2026-04-01-ba89560bc, ...' -> '2026-04-01' (None if absent)."""
    m = re.search(r"\d+\.\d+(?:\.\d+)?-(\d{4}-\d{2}-\d{2})-", version or "")
    return m.group(1) if m else None


def match_patterns(findings: list[dict], wrap_rows: list[dict], wrap_tol: float, opensim_version: str | None,
                   catalog: dict, wrap_types: dict[str, str] | None = None) -> None:
    """Sets `pattern` (id, or None), `pattern_note` and `attribution` on each finding, in place.

    A label means: every evidence condition of the pattern holds AND the engaged-wrap configuration at
    every sample of the finding is one in which the pattern was validated. It does not quantify how much
    of the disagreement the pattern explains (`attribution: "conditions_met"`).
    `wrap_types` maps wrap-object name to its class (from the inventory)."""
    build = opensim_build_date(opensim_version)
    wrap_types = wrap_types or {}
    short = defaultdict(set)
    engaged_objs = defaultdict(set)
    for w in wrap_rows:
        key = (w["posture"], w["coordinate"], w["muscle"], w["sample"])
        engaged_objs[key].add(w["wrap_object"])
        if w["shortfall_m"] > wrap_tol:
            short[(w["posture"], w["coordinate"], w["muscle"])].add(w["sample"])
    by_id = {p["id"]: p for p in catalog["patterns"]}
    for f in findings:
        f["pattern"], f["pattern_note"], f["attribution"] = None, "unexplained", None
        p = by_id.get("two_engaged_wraps_getlength")
        if p is None or f["check"] not in p["applies_to_checks"] or f["classification"] != "inconsistent":
            continue
        if not f["engaged_wraps"] or min(f["engaged_wraps"]) < 2:
            continue
        lo, hi = f["samples"]
        if not any(lo <= s <= hi for s in short[(f["reference_posture"], f["coordinate"], f["muscle"])]):
            continue
        valid = sorted(p["validated_configuration"]["engaged_wrap_types"])
        configs = {tuple(sorted(wrap_types.get(o, "unknown") for o in
                                engaged_objs[(f["reference_posture"], f["coordinate"], f["muscle"], s)]))
                   for s in range(lo, hi + 1)}
        if configs != {tuple(valid)}:
            f["pattern_note"] = (f"evidence resembles {p['id']}, but the engaged wraps ({sorted(configs)}) are outside "
                                 f"its validated configuration ({valid}): unexplained")
            continue
        if build is None:
            f["pattern"], f["attribution"] = p["id"], "conditions_met"
            f["pattern_note"] = "matches the evidence conditions; OpenSim build date could not be read, so the fix condition is undetermined"
        elif build < p["fix_date"]:
            f["pattern"], f["attribution"] = p["id"], "conditions_met"
            f["pattern_note"] = (f"OpenSim build {build} predates the fix ({p['fixed_upstream']}); conditions met, "
                                 "share of the disagreement explained not quantified")
        else:
            f["pattern_note"] = (f"evidence resembles {p['id']}, but OpenSim build {build} is not older than the fix "
                                 f"date {p['fix_date']}: unexplained")


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

def summarize(inventory: dict, findings: list[dict]) -> dict[str, Any]:
    per: dict[str, dict] = {}
    for m, rec in inventory["muscles"].items():
        per[m] = {"status": "consistent" if rec["audited"] else "not_audited", "findings": defaultdict(int),
                  "flags": rec.get("flags", [])}
        if not rec["audited"]:
            per[m]["reason"] = rec["reason"]
    for f in findings:
        e = per[f["muscle"]]
        e["findings"][f"{f['check']}:{f['classification']}"] += 1
        if f["classification"] in ("inconsistent", "unexplained_discontinuity"):
            e["status"] = "flagged"
        elif f["classification"] in ("inconclusive", "discontinuity_in_stencil") and e["status"] == "consistent":
            e["status"] = "inconclusive"
    counts = defaultdict(int)
    for e in per.values():
        counts[e["status"]] += 1
        e["findings"] = dict(e["findings"])
    by_class = defaultdict(int)
    for f in findings:
        by_class[f"{f['check']}:{f['classification']}"] += 1
    return {"muscles_by_status": dict(counts), "findings_by_check_and_class": dict(by_class),
            "n_findings": len(findings), "muscles": per}
