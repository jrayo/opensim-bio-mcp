"""Recompute the D-024 tables from the run files in this folder (no OpenSim needed).

Usage: python compare.py
Prints, for OpenSim 4.6 release and OpenSim main 8e2c950:
  * rows of moment_arms.csv where |r_solver - (-dL/dq)| > 0.1 mm, per muscle;
  * the per-muscle maximum change in musculotendon length and solver moment arm between the builds.
"""
import csv
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILDS = {"OpenSim 4.6 release": HERE / "release-4.6", "OpenSim main 8e2c950": HERE / "main-8e2c950"}
TOL_M = 1e-4  # the spec's moment_arm_abs_tol_m


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def failures(run):
    out = defaultdict(list)
    for r in rows(run / "moment_arms.csv"):
        if float(r["abs_diff_m"]) > TOL_M:
            out[r["muscle"]].append((float(r["sweep_value_deg"]), float(r["abs_diff_m"])))
    return out


def keyed(run, name, value):
    table = {}
    for r in rows(run / name):
        key = (r["condition"], r["sample"], r["muscle"], r.get("coordinate", ""))
        table[key] = (float(r["sweep_value_deg"]), float(r[value]))
    return table


def main():
    for label, run in BUILDS.items():
        f = failures(run)
        print(f"== {label}: {sum(map(len, f.values()))} rows above {TOL_M * 1000:.1f} mm")
        for muscle, v in sorted(f.items()):
            degs = [d for d, _ in v]
            print(f"   {muscle:<10} n={len(v):3d}  knee {min(degs):5.1f}-{max(degs):5.1f} deg"
                  f"  max {1000 * max(x for _, x in v):.3f} mm")
    old, new = BUILDS.values()
    for name, value, label in [("lengths.csv", "musculotendon_length_m", "musculotendon length"),
                               ("moment_arms.csv", "moment_arm_m", "solver moment arm")]:
        a, b = keyed(old, name, value), keyed(new, name, value)
        assert a.keys() == b.keys()
        worst = defaultdict(lambda: (0.0, None))
        for k in a:
            d = abs(b[k][1] - a[k][1])
            if d >= worst[k[2]][0]:
                worst[k[2]] = (d, a[k][0])
        print(f"\n{label}: max |main - 4.6| per muscle")
        for muscle, (d, deg) in sorted(worst.items(), key=lambda kv: -kv[1][0]):
            where = f"  at knee {deg:.0f} deg" if d > 1e-9 else ""
            print(f"   {muscle:<10} {1000 * d:9.4f} mm{where}")


if __name__ == "__main__":
    main()
