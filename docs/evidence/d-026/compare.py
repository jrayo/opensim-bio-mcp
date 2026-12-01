"""Recompute every number D-026 quotes from the files in this folder (and ../d-024). No OpenSim needed.

Usage: python compare.py
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILDS = ("release-4.6", "main-8e2c950")
RUNS = ("rajagopal2016-knee-golden", "rajagopal2016-lower-limb-r", "rajagopallaiuhlrich2023-lower-limb-r", "arm26")


def load(build, run, name):
    p = HERE / build / run / name
    if name.endswith(".jsonl"):
        return [json.loads(x) for x in p.read_text().splitlines()]
    if name.endswith(".csv"):
        with open(p, newline="") as f:
            return list(csv.DictReader(f))
    return json.loads(p.read_text())


def value(f):
    return f.get("max_abs_diff_m") or f.get("max_shortfall_m") or f.get("max_residual_m") or 0.0


def golden():
    print("== Golden cases 1-2: audit A1 rows vs the knee experiment's moment_arm_fd_agreement rows (../d-024)")
    for build in BUILDS:
        with open(HERE.parent / "d-024" / build / "moment_arms.csv", newline="") as f:
            exp = {(r["condition"], r["sample"], r["muscle"]): r for r in csv.DictReader(f)}
        aud = {(r["posture"], r["sample"], r["muscle"]): r for r in load(build, RUNS[0], "samples.csv")}
        expected = {k for k, r in exp.items() if float(r["abs_diff_m"]) > 1e-4}
        flagged = {k for k, r in aud.items() if r["classification"] in ("inconsistent", "inconclusive")}
        ds = max(abs(float(aud[k]["moment_arm_solver_m"]) - float(exp[k]["moment_arm_m"])) for k in aud)
        df = max(abs(float(aud[k]["moment_arm_fd_h_m"]) - float(exp[k]["moment_arm_fd_m"])) for k in aud)
        print(f"   {build}: rows {len(aud)}, experiment failing {len(expected)}, audit flagged {len(flagged)}, "
              f"identical sets {flagged == expected}; max |solver diff| {ds:.2e} m, max |FD diff| {df:.2e} m")


def runs():
    for run in RUNS:
        print(f"\n== {run}")
        for build in BUILDS:
            prov = load(build, run, "provenance.json")
            summ = load(build, run, "summary.json")
            ver = {c["id"]: (c["status"], c["summary"]) for c in load(build, run, "verification.json")["checks"]}
            xc = load(build, run, "cross_check.json")
            cost = prov["cost"]
            print(f"   [{build}] status {prov['status']}; muscles {summ['muscles_by_status']}; "
                  f"evaluations {cost['posture_evaluations']}, {cost['wall_time_per_evaluation_s']:.4f} s each")
            print(f"      posture_held {ver['posture_held'][0]}: {ver['posture_held'][1]}")
            print(f"      fd_convergence {ver['fd_convergence'][0]}: {ver['fd_convergence'][1]}")
            print(f"      cross-check {xc['status']}: {xc['rows_checked']} rows ({xc['rows_flagged_in_run']} flagged); "
                  f"max diff length {xc['max_abs_length_diff_m']:.1e}, solver {xc['max_abs_solver_moment_arm_diff_m']:.1e}, "
                  f"FD {xc['max_abs_fd_moment_arm_diff_m']:.1e} m (tol {xc['tolerance_m']:g})")
            best = defaultdict(lambda: (0.0, None))
            for f in load(build, run, "findings.jsonl"):
                if f["classification"] == "expected_event":
                    continue
                k = (f["muscle"], f["check"], f["classification"], f.get("pattern") or "-")
                if value(f) > best[k][0]:
                    rng = f.get("range_deg") or [x * 57.29577951308232 for x in f["range_native"]]
                    best[k] = (value(f), f"{f['coordinate']} @ {f['reference_posture']}, "
                                         f"{rng[0]:.1f}..{rng[1]:.1f} deg, wraps {f.get('engaged_wraps', '-')}")
            for k, (v, where) in sorted(best.items()):
                print(f"      {k[0]:13} {k[1]:32} {k[2]:26} max {1000 * v:7.3f} mm  {where}  pattern {k[3]}")


def negative_control():
    print("\n== Negative control: muscles without wrap objects (lower-limb audits)")
    for build in BUILDS:
        for run in RUNS[1:3]:
            inv = load(build, run, "inventory.json")["muscles"]
            nowrap = {m for m, r in inv.items() if r["audited"] and not r["wraps"]}
            hit = {f["muscle"] for f in load(build, run, "findings.jsonl")} & nowrap
            print(f"   [{build}] {run}: {len(nowrap)} muscles without wraps, with findings: {sorted(hit) or 'none'}")


if __name__ == "__main__":
    golden()
    runs()
    negative_control()
