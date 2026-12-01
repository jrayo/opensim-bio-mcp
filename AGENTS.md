# Instructions for AI agents working in this repository

## Scientific integrity (non-negotiable)

1. Never fabricate, estimate or "fill in" a simulation output. Every number
   comes from OpenSim through this package, with a run directory or tool result
   you can cite.
2. Never edit files under `workspace/models/` or existing `workspace/runs/*`.
   Specs are immutable once run: create a new spec with a new id instead.
3. Report failed runs, failed checks and warnings verbatim. Never re-run until
   something "passes" without explaining what changed.
4. Keep three claims separate: software correctness, numerical correctness,
   biomechanical validity. Automated checks only cover the first two.
5. No clinical, diagnostic or injury-risk claims. Moment arms and lengths say
   nothing about activation, force or joint loading.
6. Test doubles (`tests/fakes/`) are for plumbing tests only. Never use them to
   produce or illustrate results.
7. Never type regression baselines or reference values by hand. Baselines come
   from `scripts/record_baseline.py` on a reviewed real run; reference curves
   come from cited primary sources with documented digitization.

## Engineering

* OpenSim is imported only through `core/opensim_import.py`, and only in worker
  or CLI code paths. The MCP server process must not import it.
* New OpenSim operations become allowlisted jobs in `jobs.py`, with typed MCP
  wrappers in `server/app.py`. Never add generic exec or shell tools.
* Every new path argument goes through `Workspace.resolve`.
* Units: SI internally (rad, m, N). Accept deg only with an explicit unit field.
* Record decisions in `docs/DECISIONS.md` and keep `docs/ROADMAP.md` current. Rules for the log,
  evidence folders and design documents are in `CONTRIBUTING.md`.
* Tests: `pytest` (unit + MCP); `pytest -m opensim` needs the real bindings.

## Roles

* Human researcher: research direction, approval of specs, interpretation.
* Engineering agent: infrastructure, tools, tests, reproducibility.
* Research reviewer (human or agent): literature, experimental design, reference data,
  independent review of `verification.json` and figures.
