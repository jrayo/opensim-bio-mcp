"""A0 `inventory`: static description of every muscle path, and the coordinates each one spans.

The spanned coordinates come from the joint tree, not from moment arms, so they do not depend on the
quantities the other checks examine. A muscle spans the coordinates of every joint in the smallest
subtree that connects the bodies of its path points and wrap objects, plus the coordinates that its
moving and conditional path points depend on, plus the independent coordinates of any coupler
constraint whose dependent coordinate is in that set (for example the patella coordinate coupled to
knee flexion).
"""

from __future__ import annotations

from typing import Any

from opensim_bio_mcp.models.inspection import _try


def _base_body(frame) -> str:
    return frame.findBaseFrame().getName()


def joint_tree(model) -> dict[str, dict]:
    """child body -> {parent body, joint name, coordinates of that joint}."""
    tree = {}
    js = model.getJointSet()
    for i in range(js.getSize()):
        j = js.get(i)
        child = _base_body(j.getChildFrame())
        tree[child] = {
            "parent": _base_body(j.getParentFrame()),
            "joint": j.getName(),
            "coordinates": [j.get_coordinates(k).getName() for k in range(j.numCoordinates())],
        }
    return tree


def couplers(model, osim) -> dict[str, list[str]]:
    """dependent coordinate -> independent coordinates, from CoordinateCouplerConstraints."""
    out = {}
    cs = model.getConstraintSet()
    for i in range(cs.getSize()):
        cc = osim.CoordinateCouplerConstraint.safeDownCast(cs.get(i))
        if cc is None:
            continue
        ind = cc.getIndependentCoordinateNames()
        out[cc.getDependentCoordinateName()] = [ind.get(k) for k in range(ind.getSize())]
    return out


def _to_root(tree: dict, body: str) -> list[tuple[str, str]]:
    """[(body, joint to its parent), ...] from `body` up to the root."""
    chain, seen = [], set()
    while body in tree and body not in seen:
        seen.add(body)
        chain.append((body, tree[body]["joint"]))
        body = tree[body]["parent"]
    chain.append((body, None))
    return chain


def joints_between(tree: dict, a: str, b: str) -> list[str]:
    up_a, up_b = _to_root(tree, a), _to_root(tree, b)
    bodies_b = [x for x, _ in up_b]
    joints = []
    for body, joint in up_a:
        if body in bodies_b:
            lca = body
            break
        joints.append(joint)
    else:
        lca = None
    for body, joint in up_b:
        if body == lca:
            break
        joints.append(joint)
    return [j for j in joints if j is not None]


def spanned_coordinates(tree: dict, coupled: dict, bodies: list[str]) -> list[str]:
    if not bodies:
        return []
    by_joint = {v["joint"]: v["coordinates"] for v in tree.values()}
    joints = set()
    for b in bodies[1:]:
        joints.update(joints_between(tree, bodies[0], b))
    coords = {c for j in joints for c in by_joint.get(j, [])}
    for dep in list(coords):
        coords.update(coupled.get(dep, []))
    return sorted(coords)


def muscle_inventory(muscle, tree: dict, coupled: dict, osim) -> dict[str, Any]:
    path = muscle.getPath()
    path_class = path.getConcreteClassName()
    rec: dict[str, Any] = {"muscle": muscle.getName(), "path_class": path_class}
    gp = osim.GeometryPath.safeDownCast(path)
    if gp is None:
        rec.update({"audited": False, "reason": f"path type {path_class} is not supported in audit v1"})
        return rec
    pps = gp.getPathPointSet()
    points = []
    for i in range(pps.getSize()):
        pp = pps.get(i)
        points.append({"name": pp.getName(), "class": pp.getConcreteClassName(),
                       "body": _base_body(pp.getParentFrame()),
                       "depends_on": _point_coordinates(pp, osim)})
    wraps = []
    ws = gp.getWrapSet()
    for i in range(ws.getSize()):
        pw = ws.get(i)
        wo = pw.getWrapObject()
        wraps.append({
            "name": pw.getName(),
            "wrap_object": pw.getWrapObjectName(),
            "type": wo.getConcreteClassName() if wo is not None else None,
            "body": _base_body(wo.getFrame()) if wo is not None else None,
            "quadrant": _try(lambda: wo.get_quadrant()) if wo is not None else None,
            "method": _try(lambda: int(pw.getMethod())),
            "range": [_try(lambda: int(pw.getStartPoint())), _try(lambda: int(pw.getEndPoint()))],
        })
    bodies = [p["body"] for p in points] + [w["body"] for w in wraps if w["body"]]
    point_classes: dict[str, int] = {}
    for p in points:
        point_classes[p["class"]] = point_classes.get(p["class"], 0) + 1
    flags = []
    if len(wraps) >= 2:
        flags.append("two_or_more_wrap_objects")
    if any(c in point_classes for c in ("ConditionalPathPoint", "MovingPathPoint")):
        flags.append("conditional_or_moving_points")
    if "MovingPathPoint" in point_classes:
        flags.append("moving_points")
    if "ConditionalPathPoint" in point_classes:
        flags.append("conditional_points")
    if any(w["range"] not in ([-1, -1], [None, None]) for w in wraps):
        flags.append("wrap_with_restricted_range")
    if any(w["quadrant"] not in (None, "all") for w in wraps):
        flags.append("wrap_with_quadrant")
    spanned = set(spanned_coordinates(tree, coupled, bodies))
    point_coords = {c for p in points for c in p["depends_on"]}
    for c in list(point_coords):
        point_coords.update(coupled.get(c, []))
    rec.update({
        "audited": True,
        "points": points,
        "point_classes": point_classes,
        "wraps": wraps,
        "spanned_coordinates": sorted(spanned | point_coords),
        "point_dependency_coordinates_off_chain": sorted(point_coords - spanned),
        "flags": flags,
    })
    return rec


def _point_coordinates(pp, osim) -> list[str]:
    """Coordinates a path point's location or activity depends on (moving and conditional points)."""
    cls = pp.getConcreteClassName()
    out = set()
    if cls == "MovingPathPoint":
        mp = osim.MovingPathPoint.safeDownCast(pp)
        for getter in ("getXCoordinate", "getYCoordinate", "getZCoordinate"):
            name = _try(lambda g=getter: getattr(mp, g)().getName())
            if name:
                out.add(name)
    elif cls == "ConditionalPathPoint":
        cp = osim.ConditionalPathPoint.safeDownCast(pp)
        name = _try(lambda: cp.getCoordinate().getName())
        if name:
            out.add(name)
    return sorted(out)


def build_inventory(model, muscle_names: list[str], osim) -> dict[str, Any]:
    tree = joint_tree(model)
    coupled = couplers(model, osim)
    ms = model.getMuscles()
    muscles = {n: muscle_inventory(ms.get(n), tree, coupled, osim) for n in muscle_names}
    return {
        "check": "inventory",
        "check_version": 1,
        "spanned_rule": ("coordinates of the joints in the smallest subtree of the joint tree connecting the "
                         "bodies of the path points and wrap objects, plus the coordinates that moving and "
                         "conditional path points depend on, plus independent coordinates of coupler "
                         "constraints whose dependent coordinate is in that set"),
        "spanned_rule_version": 2,
        "joint_tree": tree,
        "couplers": coupled,
        "muscles": muscles,
    }
