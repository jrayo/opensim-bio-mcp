# Contributing

Thanks for your interest. Issues and pull requests are welcome.

## Ground rules

These come from [AGENTS.md](AGENTS.md) and apply to everyone:

* Every number comes from OpenSim through this package. Never estimate or fill in a simulation
  output, in code, tests, docs or issues.
* Report failed runs and failed checks as they are. Don't loosen a tolerance until a check passes
  without explaining why.
* Keep software correctness, numerical correctness and biomechanical validity separate. No
  clinical, diagnostic or injury-risk claims.
* The OpenSim test double in `tests/fakes/` is for plumbing tests only. Never use it to produce or
  illustrate results.
* Regression baselines come only from `scripts/record_baseline.py` on a reviewed real run. Never
  type reference values by hand.

## Engineering rules

* OpenSim is imported only through `core/opensim_import.py`, and only in worker or CLI code paths.
  The MCP server process must not import it.
* A new OpenSim operation becomes an allowlisted job in `jobs.py` with a typed MCP wrapper in
  `server/app.py`. No generic exec or shell tools.
* Every new path argument goes through `Workspace.resolve`.
* SI units internally (rad, m, N). Degrees only with an explicit unit field.
* Record design decisions in `docs/DECISIONS.md`.

## Development

```bash
conda env create -f environment.yml
conda activate opensim-bio-mcp
pip install -e ".[dev]" --no-deps
pytest                      # unit and MCP tests; real-OpenSim tests run when OpenSim is importable
pytest -m opensim -v        # only the tests that need the real bindings
```

The unit and MCP tests also run without OpenSim (the real-OpenSim tests are skipped), which is what
CI does.
