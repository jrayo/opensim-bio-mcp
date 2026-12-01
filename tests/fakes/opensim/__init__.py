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


class Muscle(_Named):
    """L(q) closed form; r = -dL/dq_total (or +dL/dq when bad_sign)."""

    def __init__(self, name, L, dL, bad_sign=False):
        super().__init__(name)
        self._L, self._dL, self._bad = L, dL, bad_sign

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

    return [
        Muscle("vas", L_vas, dL_vas),
        Muscle("ham", L_ham, dL_ham),
        Muscle("gas", L_gas, dL_gas),
        Muscle("bad_sign", L_ham, dL_ham, bad_sign=True),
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
        return _Set([])

    def getMarkerSet(self):
        return _Set([])

    def getConstraintSet(self):
        return _Set([_Named("beta_coupler")])

    def getForceSet(self):
        return _Set([])
