"""TEST DOUBLE — NOT OpenSim. Never install, never use for results.

A tiny analytic stand-in implementing only the slice of the OpenSim Python API
that opensim_bio_mcp calls, so the software plumbing (posture control, finite
difference stencils, CSV/JSON writing, verification checks, MCP and worker
round-trips) can be tested on machines without OpenSim.

Its "model" is a toy: a knee coordinate, a hip coordinate, an ankle coordinate,
a dependent coordinate ``knee_beta = 0.5 * knee`` enforced by assemble(), and
a locked coordinate. Muscle lengths are closed-form functions of the
coordinates; computeMomentArm returns the analytic -dL/dq along the constraint
manifold. ``bad_sign`` deliberately returns +dL/dq so tests can prove the FD
check catches a sign error. The version string makes any accidental use
obvious in manifests.
"""

import math

__version__ = "0.0-TEST-DOUBLE"


def GetVersionAndDate():
    return "0.0-TEST-DOUBLE (not OpenSim)"


class _Set:
    def __init__(self, items):
        self._items = list(items)

    def getSize(self):
        return len(self._items)

    def get(self, key):
        if isinstance(key, int):
            return self._items[key]
        for it in self._items:
            if it.getName() == key:
                return it
        raise RuntimeError(f"no such item {key}")

    def contains(self, name):
        return any(it.getName() == name for it in self._items)


class _Named:
    def __init__(self, name):
        self._name = name

    def getName(self):
        return self._name

    def getConcreteClassName(self):
        return type(self).__name__


class State:
    def __init__(self, other=None):
        self.q = dict(other.q) if other is not None else {}
        self.locked = dict(other.locked) if other is not None else {}


class _Joint(_Named):
    pass


class Coordinate(_Named):
    Rotational, Translational, Coupled = 1, 2, 3

    def __init__(self, name, lo, hi, default=0.0, locked=False, dependent=False):
        super().__init__(name)
        self.lo, self.hi, self.default = lo, hi, default
        self.locked0, self.dependent = locked, dependent

    def getMotionType(self):
        return 1

    def getDefaultValue(self):
        return self.default

    def getRangeMin(self):
        return self.lo

    def getRangeMax(self):
        return self.hi

    def getValue(self, s):
        return s.q[self._name]

    def setValue(self, s, v, enforceConstraints=True):
        if s.locked[self._name]:
            return
        s.q[self._name] = float(v)

    def getLocked(self, s):
        return s.locked[self._name]

    def setLocked(self, s, b):
        s.locked[self._name] = b

    def getClamped(self, s):
        return False

    def isDependent(self, s):
        return self.dependent

    def isConstrained(self, s):
        return self.dependent

    def getJoint(self):
        return _Joint("toy_joint")


# --- path geometry (for audit plumbing tests) --------------------------------

class _Frame(_Named):
    def findBaseFrame(self):
        return self


class _Vec:
    def __init__(self, *xyz):
        self._v = [float(x) for x in xyz]

    def get(self, i):
        return self._v[i]


class _Arr:
    def __init__(self, items):
        self._items = list(items)

    def getSize(self):
        return len(self._items)

    def get(self, i):
        return self._items[i]


class PathPoint(_Named):
    def __init__(self, name, body, xyz=(0.0, 0.0, 0.0)):
        super().__init__(name)
        self._body, self._xyz = body, xyz

    def getParentFrame(self):
        return _Frame(self._body)

    def getWrapObject(self):
        return None

    def getLocationInGround(self, s):
        return _Vec(*self._xyz)


class WrapCylinder(_Named):
    def __init__(self, name, body):
        super().__init__(name)
        self._body = body

    def getFrame(self):
        return _Frame(self._body)

    def get_quadrant(self):
        return "all"


class _PathWrap(_Named):
    def __init__(self, name, wrap_object):
        super().__init__(name)
        self._wo = wrap_object

    def getWrapObject(self):
        return self._wo

    def getWrapObjectName(self):
        return self._wo.getName()

    def getMethod(self):
        return 0

    def getStartPoint(self):
        return -1

    def getEndPoint(self):
        return -1


class PathWrapPoint(_Named):
    """Toy wrap point: stored arc = 1.1 x chord, so the fake's wraps are always self-consistent."""

    def __init__(self, name, wrap_object, xyz, arc):
        super().__init__(name)
        self._wo, self._xyz, self._arc = wrap_object, xyz, arc

    def getWrapObject(self):
        return self._wo

    def getLocationInGround(self, s):
        return _Vec(*self._xyz)

    def getWrapLength(self, s):
        return self._arc

    @staticmethod
    def safeDownCast(x):
        return x if isinstance(x, PathWrapPoint) else None


class GeometryPath(_Named):
    def __init__(self, points, wraps=(), engaged=None):
        super().__init__("path")
        self._points, self._wraps, self._engaged = list(points), list(wraps), engaged

    def getPathPointSet(self):
        return _Set(self._points)

    def getWrapSet(self):
        return _Set(self._wraps)

    def getCurrentPath(self, s):
        if not self._wraps or self._engaged is None or not self._engaged(s.q):
            return _Arr(self._points)
        wo = self._wraps[0].getWrapObject()
        mid = [PathWrapPoint("pwpt1", wo, (0.0, 0.0, 0.0), 0.033), PathWrapPoint("pwpt2", wo, (0.03, 0.0, 0.0), 0.033)]
        return _Arr([self._points[0], *mid, *self._points[1:]])

    @staticmethod
    def safeDownCast(x):
        return x if isinstance(x, GeometryPath) else None


class CoordinateCouplerConstraint(_Named):
    def __init__(self, name, independent, dependent):
        super().__init__(name)
        self._ind, self._dep = list(independent), dependent

    def getIndependentCoordinateNames(self):
        return _Arr(self._ind)

    def getDependentCoordinateName(self):
        return self._dep

    @staticmethod
    def safeDownCast(x):
        return x if isinstance(x, CoordinateCouplerConstraint) else None


class _TreeJoint(_Named):
    def __init__(self, name, parent, child, coords):
        super().__init__(name)
        self._parent, self._child, self._coords = parent, child, list(coords)

    def getParentFrame(self):
        return _Frame(self._parent)

    def getChildFrame(self):
        return _Frame(self._child)

    def numCoordinates(self):
        return len(self._coords)

    def get_coordinates(self, i):
        return self._coords[i]


class Muscle(_Named):
    """L(q) closed form; r = -dL/dq_total (or +dL/dq when bad_sign)."""

    def __init__(self, name, L, dL, bad_sign=False, path=None):
        super().__init__(name)
        self._L, self._dL, self._bad = L, dL, bad_sign
        self._path = path

    def getPath(self):
        return self._path

    def getLength(self, s):
        return self._L(s.q)

    def computeMomentArm(self, s, coord):
        d = self._dL(s.q, coord.getName())
        return d if self._bad else -d

    def getMaxIsometricForce(self):
        return 1000.0

    def getOptimalFiberLength(self):
        return 0.1

    def getTendonSlackLength(self):
        return 0.2

    def getPennationAngleAtOptimalFiberLength(self):
        return 0.0


def _toy_muscles():
    # vas: monoarticular knee extensor over a "patella" (depends on knee and knee_beta)
    def L_vas(q):
        return 0.30 + 0.04 * math.sin(q["knee"]) + 0.02 * q["knee_beta"]

    def dL_vas(q, c):  # total derivative along beta = 0.5 knee
        return {"knee": 0.04 * math.cos(q["knee"]) + 0.02 * 0.5}.get(c, 0.0)

    # ham: biarticular flexor (shortens with knee flexion, lengthens with hip flexion)
    def L_ham(q):
        return 0.40 - 0.03 * q["knee"] + 0.05 * math.sin(q["hip"])

    def dL_ham(q, c):
        return {"knee": -0.03, "hip": 0.05 * math.cos(q["hip"])}.get(c, 0.0)

    # gas: biarticular, depends on ankle
    def L_gas(q):
        return 0.45 - 0.02 * q["knee"] ** 2 / 2 + 0.04 * q["ankle"]

    def dL_gas(q, c):
        return {"knee": -0.02 * q["knee"], "ankle": 0.04}.get(c, 0.0)

    shank = WrapCylinder("shank_cyl", "tibia")
    return [
        Muscle("vas", L_vas, dL_vas, path=GeometryPath([PathPoint("vas-P1", "femur"), PathPoint("vas-P2", "patella")])),
        Muscle("ham", L_ham, dL_ham, path=GeometryPath([PathPoint("ham-P1", "pelvis"), PathPoint("ham-P2", "tibia")])),
        Muscle("gas", L_gas, dL_gas, path=GeometryPath(
            [PathPoint("gas-P1", "femur"), PathPoint("gas-P2", "foot")], [_PathWrap("shank", shank)],
            engaged=lambda q: q["knee"] < 1.0)),
        Muscle("bad_sign", L_ham, dL_ham, bad_sign=True,
               path=GeometryPath([PathPoint("bad-P1", "pelvis"), PathPoint("bad-P2", "tibia")])),
    ]


class Model(_Named):
    def __init__(self, path):
        super().__init__("toy_knee_TEST_DOUBLE")
        self._coords = _Set([
            Coordinate("knee", 0.0, 2.0944),
            Coordinate("hip", -0.5, 2.0),
            Coordinate("ankle", -0.7, 0.5),
            Coordinate("knee_beta", -1.0, 2.0, dependent=True),
            Coordinate("locked_coord", -1.0, 1.0, default=0.25, locked=True),
        ])
        self._muscles = _Set(_toy_muscles())
        self._assembly_accuracy = 1e-9  # OpenSim's default; the fake's assembly is exact anyway

    def set_assembly_accuracy(self, value):
        self._assembly_accuracy = float(value)

    def get_assembly_accuracy(self):
        return self._assembly_accuracy

    def initSystem(self):
        s = State()
        for i in range(self._coords.getSize()):
            c = self._coords.get(i)
            s.q[c.getName()] = c.getDefaultValue()
            s.locked[c.getName()] = c.locked0
        self.assemble(s)
        return s

    def assemble(self, s, coord=None, weight=10):
        s.q["knee_beta"] = 0.5 * s.q["knee"]

    def realizePosition(self, s):
        pass

    def getCoordinateSet(self):
        return self._coords

    def getMuscles(self):
        return self._muscles

    def getBodySet(self):
        return _Set([])

    def getJointSet(self):
        c = self._coords
        return _Set([
            _TreeJoint("ground_pelvis", "ground", "pelvis", []),
            _TreeJoint("hip", "pelvis", "femur", [c.get("hip")]),
            _TreeJoint("knee", "femur", "tibia", [c.get("knee")]),
            _TreeJoint("patellofemoral", "femur", "patella", [c.get("knee_beta")]),
            _TreeJoint("ankle", "tibia", "foot", [c.get("ankle")]),
            _TreeJoint("toes", "foot", "toes", [c.get("locked_coord")]),
        ])

    def getMarkerSet(self):
        return _Set([])

    def getConstraintSet(self):
        return _Set([CoordinateCouplerConstraint("beta_coupler", ["knee"], "knee_beta")])

    def getForceSet(self):
        return _Set([])
