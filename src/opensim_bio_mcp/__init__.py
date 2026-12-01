"""opensim-bio-mcp: typed, reproducible access to OpenSim for humans and AI agents.

The package is layered so that every layer works without the ones above it:

    core/          environment, workspace sandboxing, provenance, OpenSim import guard
    models/        pinned model registry, integrity checks, model inspection
    analysis/      deterministic computations on a loaded model (muscle geometry)
    experiments/   versioned experiment specs and a runner that writes artifacts
    visualization/ plots generated from written artifacts
    server/        MCP server (stdio) that delegates OpenSim work to a worker process

OpenSim is the only source of numerical results. Nothing in this package
estimates, interpolates or synthesises a simulation output.
"""

__version__ = "0.1.0.dev0"
