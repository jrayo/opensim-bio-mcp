"""Standalone reproduction of the OpenSim 4.6 two-wrap getLength defect (fixed by opensim-core #4485).

Requires only the OpenSim Python bindings and Rajagopal2016.osim (distributed with OpenSim /
opensim-models). Shows, for gasmed_r with the knee near extension (two wrap cylinders engaged):
  * stored arc length of a wrap is SHORTER than the straight chord between its own tangent points
  * computeMomentArm differs from -dL/dq of getLength by ~1-2 cm
and that both are consistent when only one wrap is engaged (knee 40 deg).

Usage: python two_wrap_repro.py /path/to/Rajagopal2016.osim
"""
import math
import sys

import numpy as np
import opensim as osim

model = osim.Model(sys.argv[1])
state = model.initSystem()
knee = model.getCoordinateSet().get("knee_angle_r")
mus = model.getMuscles().get("gasmed_r")
path = osim.GeometryPath.safeDownCast(mus.getPath())


def at(deg):
    s = osim.State(state)
    knee.setValue(s, math.radians(deg))  # enforces constraints (patella coupler)
    model.realizePosition(s)
    return s


print(osim.GetVersionAndDate())
for deg in (2.0, 10.0, 40.0):
    s = at(deg)
    h = 1e-4
    dLdq = (mus.getLength(at(deg + math.degrees(h))) - mus.getLength(at(deg - math.degrees(h)))) / (2 * h)
    print(f"knee {deg:4.1f} deg: computeMomentArm {mus.computeMomentArm(s, knee):+.5f} m, -dL/dq {-dLdq:+.5f} m")
    cp = path.getCurrentPath(s)
    for i in range(1, cp.getSize()):
        a, b = cp.get(i - 1), cp.get(i)
        if a.getWrapObject() is not None and b.getWrapObject() is not None \
                and a.getWrapObject().getName() == b.getWrapObject().getName():
            ga, gb = a.getLocationInGround(s), b.getLocationInGround(s)
            chord = math.dist([ga.get(k) for k in range(3)], [gb.get(k) for k in range(3)])
            arc = osim.PathWrapPoint.safeDownCast(b).getWrapLength(s)
            flag = "   <-- stored arc shorter than chord" if arc < chord else ""
            print(f"    {a.getWrapObject().getName():<22} stored arc {1000 * arc:7.3f} mm  chord {1000 * chord:7.3f} mm{flag}")
