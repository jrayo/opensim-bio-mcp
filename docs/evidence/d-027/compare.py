"""Recompute every number in docs/design/model-audit-review.md and D-027 from this folder (and ../d-024).

Usage: python compare.py        (no OpenSim needed; reads runs/<build>/<run>/...)
"""
import csv
import gzip
import io
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
TOL = 1e-4


def rows(build, run, name):
    p = RUNS / build / run / name
    if p.suffix == ".gz":
        return list(csv.DictReader(io.TextIOWrapper(gzip.open(p), "utf-8")))
    return list(csv.DictReader(open(p, newline="")))


def js(build, run, name):
    p = RUNS / build / run / name
    if name.endswith(".jsonl"):
        return [json.loads(x) for x in p.read_text().splitlines()]
    return json.loads(p.read_text())


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p / 100 * len(xs)))]


def clean_muscles(build, run):
    inv = js(build, run, "inventory.json")["muscles"]
    return {m for m, r in inv.items() if r["audited"] and not r["wraps"]
            and not ({"ConditionalPathPoint", "MovingPathPoint"} & set(r["point_classes"]))}


def section(title):
    print(f"\n== {title}")


def hashes():
    section("0. Evidence integrity: copied files vs the sha256 recorded in each run manifest")
    bad = n = 0
    for prov in sorted(RUNS.glob("*/*/provenance.json")):
        for f, h in json.loads(prov.read_text())["artifacts_sha256_from_manifest"].items():
            p = prov.parent / f
            data = p.read_bytes() if p.exists() else gzip.open(str(p) + ".gz").read()
            n += 1
            bad += __import__("hashlib").sha256(data).hexdigest() != h
    print(f"   {n} files checked, {bad} mismatches")


def summary():
    section("1. Runs: status, muscles by status, independent cross-check")
    for d in sorted(RUNS.glob("*/*")):
        b, r = d.parent.name, d.name
        p, s, x = js(b, r, "provenance.json"), js(b, r, "summary.json"), js(b, r, "cross_check.json")
        print(f"   [{b}] {r}: {p['status']}; {s['muscles_by_status']}; cross-check {x['status']} "
              f"({x['rows_checked']} rows, max diffs {x['max_abs_length_diff_m']:.1e}/"
              f"{x['max_abs_solver_moment_arm_diff_m']:.1e}/{x['max_abs_fd_moment_arm_diff_m']:.1e} m)")


def golden():
    section("2. Golden cases 1-2 still hold: audit vs knee experiment rows (../d-024)")
    for b in ("release-4.6", "main-8e2c950"):
        with open(HERE.parent / "d-024" / b / "moment_arms.csv", newline="") as f:
            exp = {(r["condition"], r["sample"], r["muscle"]): r for r in csv.DictReader(f)}
        aud = {(r["posture"], r["sample"], r["muscle"]): r for r in rows(b, "rajagopal2016-knee-golden", "samples.csv.gz")}
        e = {k for k, r in exp.items() if float(r["abs_diff_m"]) > TOL}
        a = {k for k, r in aud.items() if r["classification"] in ("inconsistent", "inconclusive", "discontinuity_in_stencil")}
        print(f"   {b}: experiment failing {len(e)}, audit flagged {len(a)}, identical {a == e}; classes "
              f"{dict(Counter(r['classification'] for r in aud.values()))}")


def noise_floor():
    section("3a. Noise floor: A1 rows of muscles without wraps or moving/conditional points (OpenSim 4.6)")
    for run in ("rajagopal2016-lower-limb-r", "rajagopallaiuhlrich2023-lower-limb-r", "gait2392-lower-limb-r", "arm26"):
        cm = clean_muscles("release-4.6", run)
        rs = [r for r in rows("release-4.6", run, "samples.csv.gz") if r["check"] == "moment_arm_consistency"]
        c = [r for r in rs if r["muscle"] in cm]
        d = [float(r["abs_diff_m"]) for r in c]
        dev = max(float(r["max_posture_deviation"]) for r in rs)
        rmax = max(abs(float(r["moment_arm_solver_m"])) for r in c)
        h = 1e-3
        print(f"   {run}: {len(cm)} muscles, {len(c)} rows; max posture deviation {dev:.2e} rad; d p50 {pct(d, 50):.2e}, "
              f"p99 {pct(d, 99):.2e}, max {max(d):.2e} m; noise model max|r|*dq_dev/h = {rmax:.3f}*{dev:.2e}/{h:g} = "
              f"{rmax * dev / h:.2e} m")


def second_step():
    section("3b. Second FD step h/10 vs 2h (same h = 1e-3 rad), Rajagopal2016, OpenSim 4.6")
    for base in ("knee-golden", "lower-limb-r"):
        A = {(r["posture"], r["coordinate"], r["sample"], r["muscle"]): r
             for r in rows("release-4.6", f"review-fd01x-rajagopal2016-{base}", "samples.csv.gz")}
        B = {(r["posture"], r["coordinate"], r["sample"], r["muscle"]): r
             for r in rows("release-4.6", f"review-fd2x-rajagopal2016-{base}", "samples.csv.gz")}
        cm = clean_muscles("release-4.6", f"review-fd2x-rajagopal2016-{base}")
        out = []
        for lab, R in (("h/10", A), ("2h", B)):
            u = [float(r["fd_uncertainty_m"]) for r in R.values() if r["check"] == "moment_arm_consistency" and r["muscle"] in cm]
            fl = {k for k, r in R.items() if r["classification"] in ("inconsistent", "inconclusive", "discontinuity_in_stencil")}
            out.append((lab, u, fl, Counter(r["classification"] for r in R.values())))
        dfh = max(abs(float(A[k]["moment_arm_fd_h_m"]) - float(B[k]["moment_arm_fd_h_m"])) for k in A)
        for lab, u, fl, cls in out:
            us = f"clean u p50 {pct(u, 50):.2e} p99 {pct(u, 99):.2e} max {max(u):.2e} m; " if u else ""
            print(f"   {base} {lab:4}: {us}flagged rows {len(fl)}; {dict(cls)}")
        print(f"   {base}: same flagged rows {out[0][2] == out[1][2]}; max |r_fd(h)| difference between runs {dfh:.2e} m")


def sensitivity():
    section("3c. Tolerance sensitivity, Rajagopal2016 lower limb, OpenSim 4.6 (A1 pairs = muscle x coordinate)")
    run = "rajagopal2016-lower-limb-r"
    inv = js("release-4.6", run, "inventory.json")["muscles"]
    pair = defaultdict(lambda: [0.0, 0.0])
    for r in rows("release-4.6", run, "samples.csv.gz"):
        if r["check"] != "moment_arm_consistency" or r["classification"] == "discontinuity_in_stencil":
            continue
        k = (r["muscle"], r["coordinate"])
        d, u = float(r["abs_diff_m"]), float(r["fd_uncertainty_m"])
        pair[k][0] = max(pair[k][0], d)
        pair[k][1] = max(pair[k][1], d - u)
    bins = [0, 1e-6, 1e-5, 2e-5, 5e-5, 1e-4, 2e-4, 5e-4, 1e-3, 1e-2, 1]
    h = Counter()
    for d, _ in pair.values():
        for lo, hi in zip(bins, bins[1:]):
            if lo <= d < hi:
                h[(lo, hi)] += 1
    print("   pairs by max d: " + "  ".join(f"[{lo:.0e},{hi:.0e}):{h[(lo, hi)]}" for lo, hi in zip(bins, bins[1:])))
    for tol in (2e-5, 5e-5, 1e-4, 2e-4, 5e-4, 1e-3):
        fl = {k for k, (d, ex) in pair.items() if ex > tol}
        print(f"   tol {tol:.0e} m: {len(fl)} pairs, {len({m for m, _ in fl})} muscles")
    grey = sorted((v[0], k) for k, v in pair.items() if 2e-5 <= v[0] < 1e-4)
    print("   pairs with 2e-5 <= max d < 1e-4: " + ", ".join(f"{k[0]}/{k[1]} {v * 1e3:.3f} mm ({len(inv[k[0]]['wraps'])} wrap)" for v, k in grey))


def arc_chord():
    section("3d. Wrap arc vs chord: largest shortfall (chord - arc); negative = arc longer than chord")
    for b in ("release-4.6", "main-8e2c950"):
        for run in ("rajagopal2016-lower-limb-r", "rajagopallaiuhlrich2023-lower-limb-r", "arm26"):
            inv = js(b, run, "inventory.json")["muscles"]
            sf = defaultdict(lambda: -1.0)
            for w in rows(b, run, "wrap_state.csv.gz"):
                sf[w["muscle"]] = max(sf[w["muscle"]], float(w["shortfall_m"]))
            one = [v for m, v in sf.items() if len(inv[m]["wraps"]) == 1]
            multi = {m: f"{v:.2e}" for m, v in sorted(sf.items()) if len(inv[m]["wraps"]) >= 2}
            print(f"   [{b}] {run}: {len(one)} single-wrap muscles, max shortfall {max(one):.2e} m; multi-wrap {multi}")


def refinement():
    section("4. Continuity: grid refinement of flagged steps (x4 and x16 finer than the 41-sample audits)")
    print("   residual = max over the refined window of |dL + mean(r) dq|, r from FD and from the solver;"
          " order p = log(res_x4/res_x16)/log 4: ~0 length jump, ~1 slope kink, >=2 smooth")
    cases = defaultdict(dict)
    for d in sorted(RUNS.glob("*/review-refine-*")):
        b, r = d.parent.name, d.name
        tag, k = r[len("review-refine-"):].rsplit("-x", 1)
        rs = sorted(rows(b, r, "samples.csv.gz"), key=lambda x: int(x["sample"]))
        L = [float(x["length_m"]) for x in rs]
        q = [float(x["value"]) for x in rs]
        res = {}
        for key in ("moment_arm_fd_h_m", "moment_arm_solver_m"):
            v = [float(x[key]) for x in rs]
            e = [abs((L[i + 1] - L[i]) + (v[i] + v[i + 1]) / 2 * (q[i + 1] - q[i])) for i in range(len(L) - 1)]
            i = max(range(len(e)), key=e.__getitem__)
            res[key] = (e[i], math.degrees(q[i]), math.degrees(q[i + 1]))
        cls = Counter(x["classification"] for x in rows(b, r, "continuity.csv.gz"))
        cases[(tag, b)][int(k)] = (res, cls)
    for (tag, b), d in sorted(cases.items()):
        (r4, c4), (r16, c16) = d[4], d[16]
        f4, f16 = r4["moment_arm_fd_h_m"][0], r16["moment_arm_fd_h_m"][0]
        s4, s16 = r4["moment_arm_solver_m"][0], r16["moment_arm_solver_m"][0]
        pf, ps = math.log(f4 / f16) / math.log(4), math.log(s4 / s16) / math.log(4)
        at = r16["moment_arm_solver_m"]
        print(f"   {tag:28} [{b}] FD {f4:.2e}->{f16:.2e} p={pf:5.2f}; solver {s4:.2e}->{s16:.2e} p={ps:5.2f}; "
              f"worst x16 step {at[1]:.3f}..{at[2]:.3f} deg; A4 v2 classes x16 {dict(c16)}")


def spanned():
    section("5. Spanned-coordinate rule vs measured dependence (max |-dL/dq| > 1e-4 m anywhere in the sweep), OpenSim 4.6")
    for run in ("rajagopal2016-lower-limb-r", "rajagopallaiuhlrich2023-lower-limb-r", "gait2392-lower-limb-r", "arm26"):
        inv = js("release-4.6", run, "inventory.json")["muscles"]
        mx, ms = defaultdict(float), defaultdict(float)
        for r in rows("release-4.6", run, "samples.csv.gz"):
            if r["audited"] == "True":
                k = (r["muscle"], r["coordinate"])
                mx[k] = max(mx[k], abs(float(r["moment_arm_fd_h_m"])))
                ms[k] = max(ms[k], abs(float(r["moment_arm_solver_m"])))
        c = Counter((k[1] in inv[k[0]]["spanned_coordinates"], v > TOL) for k, v in mx.items())
        solver_only = sorted(f"{m}/{co}" for (m, co), v in ms.items() if v > TOL and co not in inv[m]["spanned_coordinates"])
        off = {m: r["point_dependency_coordinates_off_chain"] for m, r in inv.items() if r.get("point_dependency_coordinates_off_chain")}
        print(f"   {run}: {sum(c.values())} pairs; spanned & dependent {c[(True, True)]}, spanned & inert {c[(True, False)]}, "
              f"not spanned & independent {c[(False, False)]}, NOT spanned & dependent {c[(False, True)]}; "
              f"solver-only non-zero outside the spanned set: {solver_only or 'none'}; point coordinates off chain: {off or 'none'}")


def patterns_and_ratio():
    section("6. Known-pattern labels and step-ratio diagnosis in the base runs")
    for b in ("release-4.6", "main-8e2c950"):
        for run in ("rajagopal2016-lower-limb-r", "rajagopallaiuhlrich2023-lower-limb-r", "gait2392-lower-limb-r", "arm26"):
            f = js(b, run, "findings.jsonl")
            lab = sorted({x["muscle"] for x in f if x.get("pattern")})
            near = sorted({(x["muscle"], x["pattern_note"][:60]) for x in f if "outside its validated" in (x.get("pattern_note") or "")})
            jumps = [x for x in rows(b, run, "samples.csv.gz") if x["classification"] == "discontinuity_in_stencil"]
            js_ = sorted({(x["muscle"], x["coordinate"], round(float(x["value_deg"]), 2)) for x in jumps})
            print(f"   [{b}] {run}: labelled {lab or 'none'}; outside validated configuration {near or 'none'}; "
                  f"discontinuity_in_stencil rows {len(jumps)} at {js_ or '-'}")


def largest():
    section("7. Largest A1/A2 findings per muscle (inconsistent), base runs")
    for b in ("release-4.6", "main-8e2c950"):
        for run in ("rajagopal2016-lower-limb-r", "rajagopallaiuhlrich2023-lower-limb-r", "gait2392-lower-limb-r", "arm26"):
            best = defaultdict(float)
            for x in js(b, run, "findings.jsonl"):
                if x["check"] in ("moment_arm_consistency", "uncrossed_coordinate_moment_arm") and x["classification"] == "inconsistent":
                    best[(x["muscle"], x["check"][:6])] = max(best[(x["muscle"], x["check"][:6])], x["max_abs_diff_m"])
            print(f"   [{b}] {run}: " + (", ".join(f"{m} {c} {v * 1e3:.3f}" for (m, c), v in sorted(best.items(), key=lambda kv: -kv[1])) or "none") + " (mm)")


if __name__ == "__main__":
    hashes()
    summary()
    golden()
    noise_floor()
    second_step()
    sensitivity()
    arc_chord()
    refinement()
    spanned()
    patterns_and_ratio()
    largest()
