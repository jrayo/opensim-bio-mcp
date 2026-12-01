"""Typed errors. Every error carries a stable machine-readable ``code``.

Failures are reported, never hidden: callers (CLI, MCP tools) turn these into
explicit error responses instead of partial or substituted results.
"""

from __future__ import annotations


class OpenSimMCPError(Exception):
    code = "error"

    def to_dict(self) -> dict:
        return {"code": self.code, "type": type(self).__name__, "message": str(self)}


class OpenSimUnavailableError(OpenSimMCPError):
    """The `opensim` Python package cannot be imported in this interpreter."""

    code = "opensim_unavailable"


class WorkspaceError(OpenSimMCPError):
    """A path is outside the configured workspace, or the workspace is invalid."""

    code = "workspace_violation"


class InvalidInputError(OpenSimMCPError):
    code = "invalid_input"


class ModelNotFoundError(OpenSimMCPError):
    code = "model_not_found"


class ModelIntegrityError(OpenSimMCPError):
    """A model file does not match its pinned hash."""

    code = "model_integrity"


class ExperimentValidationError(OpenSimMCPError):
    code = "experiment_invalid"

    def __init__(self, message: str, problems: list[str] | None = None):
        super().__init__(message)
        self.problems = problems or []

    def to_dict(self) -> dict:
        d = super().to_dict()
        d["problems"] = self.problems
        return d


class ExecutionError(OpenSimMCPError):
    """OpenSim (or the worker process) failed while computing."""

    code = "execution_failed"


class ExecutionTimeoutError(ExecutionError):
    code = "execution_timeout"
