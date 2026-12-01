# Evidence for D-024: the two-wrap F-001 case on OpenSim 4.6 and on OpenSim `main`

Every number quoted in `docs/DECISIONS.md` D-024 can be recomputed from the files in this folder.

## What was run

The example experiment (`spec.json`, identical to `experiments/knee_flexion_muscle_geometry/spec.json`)
on two OpenSim builds, with the same pinned model, Rajagopal2016 (sha256 `3f5c5f23…6bf4`):

| Folder | OpenSim | Run id | Status |
|---|---|---|---|
| `release-4.6/` | `4.6-2026-04-01-ba89560bc`, conda `opensim-org::opensim 4.6` | `20261126T215942Z-cf630a6a` | `completed_with_failed_checks` |
| `main-8e2c950/` | `4.6-2026-11-30-8e2c950`, the macOS wheel built by opensim-core CI run 46481504595 from a push to `main` at commit `8e2c9505`, 15 commits after the fix `ad5d3030` ([opensim-core #4485](https://github.com/opensim-org/opensim-core/pull/4485)); artifact sha256 `26cea737d00e92c071fe3113d853b4400e8a6b5f7fa12f49d1e53ea493a5f14e`, equal to the digest GitHub records | `20261201T024642Z-cf630a6a` | `completed_with_failed_checks` |

Both runs used this package's code from its development repository, before the public release.
Between the two source commits recorded in `provenance.json`, the package code differs only by the
rename to `opensim_bio_mcp` and a registry entry for another model. The `main` run's checkout is marked
dirty; at that time the only uncommitted files were new evidence files, not code.

## Files

| File | Content |
|---|---|
| `spec.json` | the experiment spec (both runs) |
| `<build>/verification.json` | the run's checks, as written by the run |
| `<build>/moment_arms.csv`, `<build>/lengths.csv` | the run's results, as written by the run |
| `<build>/provenance.json` | extract of the run's `manifest.json`: versions, model hashes, source commit, platform, and the sha256 the manifest records for each file above. Local interpreter paths are removed. |
| `two_wrap_repro.py` | standalone reproduction (OpenSim API only): gasmed_r at knee 2°, 10° and 40° |
| `<build>/two_wrap_repro_output.txt` | its output on that build, including OpenSim's log lines. Produced under the script's earlier file name; the script differs only in its docstring. |
| `compare.py`, `comparison_output.txt` | recomputes the tables below from the CSV files (no OpenSim needed) |

Check the copies against the hashes recorded at run time:

```bash
python -c "import hashlib,json,pathlib as p;[print(d,f,hashlib.sha256((p.Path(d,f) if p.Path(d,f).exists() else p.Path(f)).read_bytes()).hexdigest()==h) for d in ('release-4.6','main-8e2c950') for f,h in json.load(open(p.Path(d,'provenance.json')))['artifacts_sha256_from_manifest'].items()]"
```

## Results

`moment_arm_fd_agreement`, quoted from `verification.json`:
* 4.6: fail, "1930/2016 samples within 0.0001 m; max |r_solver - (-dL/dq)| = 0.018 m"
* main: fail, "1990/2016 samples within 0.0001 m; max |r_solver - (-dL/dq)| = 0.000303 m"

All other checks pass on both builds with identical messages.

From `comparison_output.txt`:
* Rows above 0.1 mm on 4.6: gasmed_r 39 (knee 0–24°, max 18.000 mm), gaslat_r 21 (0–12°, 11.730 mm),
  bfsh_r 24 (96–110°, 0.303 mm), grac_r 2 (0°, 0.119 mm). On `main`: bfsh_r and grac_r only, same values.
* Change from 4.6 to `main`: musculotendon length gasmed_r 6.2437 mm and gaslat_r 2.5656 mm, solver
  moment arm gasmed_r 0.6272 mm and gaslat_r 0.0978 mm, all at knee 0°. The other ten muscles show
  0.0000 mm at the printed precision.

From `two_wrap_repro_output.txt`, gasmed_r, `computeMomentArm` vs −dL/dq of `getLength`:

| Knee | 4.6 | main |
|---|---|---|
| 2° | +0.01780 vs +0.00058 m | +0.01730 vs +0.01732 m |
| 10° | +0.01861 vs +0.00384 m | +0.01843 vs +0.01844 m |
| 40° | +0.02470 vs +0.02470 m | +0.02470 vs +0.02470 m |

On 4.6, both stored wrap arcs are shorter than the straight chord between their own tangent points at
2° and 10°; on `main`, every stored arc is longer than its chord.

## What this does and does not show

* It shows that the two-wrap disagreement for these two muscles, in this model and experiment, is
  gone on OpenSim `main`, and that the single-wrap cases (bfsh_r, grac_r) are unchanged.
* It does not cover other models, other muscles, Moco results, or other platforms (macOS arm64 only).
* Numerical consistency only. Nothing here concerns biomechanical validity.
* These are numbers computed by OpenSim from the Rajagopal 2016 model. The model file itself is not
  included; fetch it with `opensim-bio-mcp fetch-models`.
