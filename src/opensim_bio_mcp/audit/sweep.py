"""Sampling for the audit: 1-D sweeps of each coordinate from each reference posture.

At every sample, for every muscle in scope: length, solver moment arm about the swept coordinate,
-dL/dq about it at two finite-difference steps (h and a second step k*h), and the state of every engaged wrap
(stored arc and the chord between its tangent points). One posture evaluation gives the lengths of
all muscles, so the cost depends on coordinates, samples and postures, not on muscles.
"""

from __future__ import annotations

import math
from typing import Any

from opensim_bio_mcp.analysis.geometry import PostureController, _fd_points, get_coordinate, get_muscle
from opensim_bio_mcp.models.inspection import LoadedModel, motion_type


def wrap_state(gp, state, osim) -> list[dict[str, Any]]:
    """Engaged wraps on the current path: [{wrap_object, arc_m, chord_m}]."""
    cp = gp.getCurrentPath(state)
    out = []
    for i in range(1, cp.getSize()):
        a, b = cp.get(i - 1), cp.get(i)
        wa, wb = a.getWrapObject(), b.getWrapObject()
        if wa is None or wb is None or wa.getName() != wb.getName():
            continue
        pa, pb = a.getLocationInGround(state), b.getLocationInGround(state)
        chord = math.dist([pa.get(k) for k in range(3)], [pb.get(k) for k in range(3)])
        arc = float(osim.PathWrapPoint.safeDownCast(b).getWrapLength(state))
        out.append({"wrap_object": wa.getName(), "arc_m": arc, "chord_m": chord})
    return out


def run_sweeps(lm: LoadedModel, *, coordinates: dict[str, list[float]], postures: dict[str, dict[str, float]],
               muscles: list[str], spanned: dict[str, list[str]], audited: set[str], fd_step: float,
               osim, second_step_factor: float = 2.0) -> dict[str, Any]:
    ctl = PostureController(lm)
    mus = {m: get_muscle(lm.model, m) for m in muscles}
    paths = {m: osim.GeometryPath.safeDownCast(mu.getPath()) for m, mu in mus.items() if m in audited}
    with_wraps = {m for m, gp in paths.items() if gp is not None and gp.getWrapSet().getSize() > 0}
    rows: list[dict] = []
    wrap_rows: list[dict] = []
    n_eval = 0
    worst = (0.0, None, None, None)  # deviation, posture, coordinate, sample

    def lengths(posture):
        nonlocal n_eval, worst
        rep = ctl.apply(posture)
        n_eval += 1
        return {m: float(mu.getLength(ctl.state)) for m, mu in mus.items()}, rep

    for pid, base in postures.items():
        for c, values in coordinates.items():
            co = get_coordinate(lm.model, c)
            mt = motion_type(co)
            lo, hi = float(co.getRangeMin()), float(co.getRangeMax())
            for i, v in enumerate(values):
                posture = dict(base)
                posture[c] = float(v)
                L0, rep = lengths(posture)
                if rep.max_deviation > worst[0]:
                    worst = (rep.max_deviation, pid, c, i)
                r = {m: float(mu.computeMomentArm(ctl.state, co)) for m, mu in mus.items()}
                engaged = {}
                for m in with_wraps:
                    ws = wrap_state(paths[m], ctl.state, osim)
                    engaged[m] = len({w["wrap_object"] for w in ws})
                    for w in ws:
                        wrap_rows.append({"posture": pid, "coordinate": c, "sample": i, "value": float(v),
                                          "muscle": m, **w, "shortfall_m": w["chord_m"] - w["arc_m"]})
                fd = {}
                schemes = {}
                for tag, h in (("h", fd_step), ("h2", fd_step * second_step_factor)):
                    scheme, stencil = _fd_points(float(v), h, lo, hi)
                    acc = {m: 0.0 for m in mus}
                    for off, wgt in stencil:
                        if off == 0.0:
                            Ls = L0
                        else:
                            p2 = dict(posture)
                            p2[c] = float(v) + off
                            Ls, rep2 = lengths(p2)
                            if rep2.max_deviation > worst[0]:
                                worst = (rep2.max_deviation, pid, c, i)
                        for m in mus:
                            acc[m] += wgt * Ls[m]
                    fd[tag] = {m: -acc[m] for m in mus}
                    schemes[tag] = scheme
                for m in mus:
                    rows.append({
                        "posture": pid, "coordinate": c, "sample": i, "value": float(v),
                        "value_deg": math.degrees(v) if mt == "rotational" else None,
                        "muscle": m, "audited": m in audited,
                        "spans": c in spanned.get(m, []),
                        "length_m": L0[m], "moment_arm_solver_m": r[m],
                        "moment_arm_fd_h_m": fd["h"][m], "moment_arm_fd_h2_m": fd["h2"][m],
                        "fd_scheme": schemes["h"], "fd_scheme_h2": schemes["h2"],
                        "engaged_wraps": engaged.get(m, 0),
                        "max_posture_deviation": rep.max_deviation,
                    })
    return {"rows": rows, "wrap_rows": wrap_rows, "evaluations": n_eval,
            "worst_posture_deviation": {"deviation": worst[0], "posture": worst[1],
                                        "coordinate": worst[2], "sample": worst[3]}}
