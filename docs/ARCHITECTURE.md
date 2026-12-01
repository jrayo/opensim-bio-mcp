# Architecture

## Layers

```
 MCP client (Codex, Claude, ...)            human at a terminal
        │ stdio (JSON-RPC, SDK v2)                 │
 ┌──────▼─────────────────────┐          ┌─────────▼─────────┐
 │ server/app.py  (no OpenSim)│          │ cli.py            │
 │  typed tools, path sandbox │          │ same operations   │
 └──────┬─────────────────────┘          └─────────┬─────────┘
        │ run_job(name, args, timeout)             │ in-process
 ┌──────▼─────────────────────┐                    │
 │ worker.py (subprocess)     │                    │
 │  allowlisted jobs only     │                    │
 └──────┬─────────────────────┘                    │
        └───────────────┬──────────────────────────┘
                 ┌──────▼──────┐
                 │  jobs.py    │  environment · inspect_model · muscle_geometry
                 └──────┬──────┘  validate_experiment · run_experiment
     ┌──────────────────┼────────────────────────────────────┐
     │ experiments/     │ analysis/geometry.py               │ visualization/plots.py
     │ schema (v1)      │ PostureController, sweep, FD check │ CSV → PNG only
     │ runner           │                                    │
     └──────────────────┼────────────────────────────────────┘
                 ┌──────▼─────────────────────────────┐
                 │ models/ registry (pinned) +        │
                 │ inspection; core/ workspace,       │
                 │ provenance, opensim_import (lazy)  │
                 └──────┬─────────────────────────────┘
                        ▼
                     OpenSim (authoritative engine)
```

Each layer works without the layers above it. The library is usable from plain
Python; the CLI reproduces everything without an agent; the MCP server adds
nothing numerical.

## Key decisions (details in DECISIONS.md)

* **Worker subprocess per OpenSim call.** A native crash, a hang or runaway CPU
  becomes a reported `execution_failed` / `execution_timeout` error with a log
  path. The server stays up. The cost is reloading the model on every call
  (about 1 s for Rajagopal, UNVERIFIED), which is acceptable at this stage.
  Caching comes later if measured to matter.
* **Workspace sandbox.** One root directory. All paths resolve relative to it,
  with symlinks resolved before the containment check. Models are written
  read-only at fetch time. Run directories are created with `exist_ok=False`
  semantics and never overwritten.
* **Pinned models.** Registry entries pin an upstream commit plus the git blob
  SHA-1 reported by GitHub. Local bytes are verified against it on every
  resolution. A sha256 is recorded at fetch time.
* **Specs vs. artifacts.** `experiments/…/spec.json` is an immutable input.
  `runs/<id>/<timestamp>-<spec sha8>/` holds a byte copy of the spec, the
  outputs and `manifest.json` (status, versions, platform, model provenance,
  sha256 of every artifact).
* **Posture policy.** Every evaluation re-applies a *complete* posture: model
  defaults, overridden by the request. Locked coordinates are never changed and
  dependent coordinates are never set; `assemble()` resolves constraints. The
  achieved value of every coordinate is read back and compared with the
  request. Results are therefore independent of evaluation order, and any
  side effect of assembly is measured rather than assumed absent.
* **Verification is part of the run.** Every run includes these automated checks:
  `model_integrity`, `posture_held`, `moment_arm_fd_agreement` (solver vs
  −dL/dq), `muscle_spans_coordinate`, and spec-declared invariance checks.
  A failed check gives status `completed_with_failed_checks`, never a silent pass.

## Data classification (principle 7)

`manifest.json → classification` labels each artifact: *simulated* (computed
by OpenSim from model geometry), *simulation input/state record*, *model
metadata*, or *automated software/numerical checks*. Measured data does not
exist yet in this project. When it arrives (marker data, EMG), it gets its own
label and provenance block.

## Three kinds of correctness, kept separate

| Kind | Question | How it's checked here |
|---|---|---|
| Software correctness | Does the code do what it says? | Unit tests (51), MCP protocol tests (in-process and stdio), worker crash/timeout tests |
| Numerical correctness | Are numbers consistent with OpenSim and with their definitions? | FD agreement, posture read-back, invariance checks, direct-API cross-check script, bitwise rerun reproducibility |
| Biomechanical validity | Does the model represent real humans for this question? | **Not established by any automated check.** Requires comparison with experimental data and literature, done by a human or the research agent |

## MCP tool surface (v0.1)

Read-only: `get_environment_info`, `list_models`, `inspect_model`,
`list_coordinates`, `list_muscles`, `compute_muscle_geometry`,
`get_experiment_schema`, `validate_experiment`, `list_runs`, `get_run_results`.
Writes new files only, never overwrites: `create_experiment`, `run_experiment`.

Deliberately absent: any shell or exec tool, model editing, deletion, and
scaling/IK/ID/forward dynamics/Moco (added after their implementations are
validated).

## Collaboration with other agents

The shared contract is the **experiment spec** (versioned JSON Schema, exposed
by `get_experiment_schema`) plus the **run directory**. The research agentcan write a spec and review `verification.json` and the figures without
touching code. The engineering agent extends job kinds. Humans approve specs
and interpret results.
