"""Workspace sandbox: every file the server reads or writes lives under one root.

Layout:
    <root>/models/<model_id>/...   pinned third-party models (read-only after fetch)
    <root>/experiments/...         experiment specifications (inputs)
    <root>/runs/<exp_id>/<run_id>/ execution artifacts (outputs, never overwritten)
    <root>/logs/                   worker logs
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from opensim_bio_mcp.errors import WorkspaceError

ENV_VAR = "OPENSIM_BIO_MCP_WORKSPACE"


@dataclass(frozen=True)
class Workspace:
    root: Path

    @classmethod
    def open(cls, path: str | os.PathLike | None = None, *, create: bool = False) -> "Workspace":
        raw = path if path is not None else os.environ.get(ENV_VAR)
        if not raw:
            raise WorkspaceError(
                f"No workspace configured. Pass --workspace or set {ENV_VAR}."
            )
        _reject_nul(str(raw))
        root = Path(raw).expanduser()
        if create:
            root.mkdir(parents=True, exist_ok=True)
        if not root.is_dir():
            raise WorkspaceError(f"Workspace is not a directory: {root}")
        ws = cls(root.resolve())
        if create:
            ws.ensure_layout()
        return ws

    # Sub-directories -------------------------------------------------------
    @property
    def models_dir(self) -> Path:
        return self.root / "models"

    @property
    def experiments_dir(self) -> Path:
        return self.root / "experiments"

    @property
    def runs_dir(self) -> Path:
        return self.root / "runs"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    def ensure_layout(self) -> None:
        for d in (self.models_dir, self.experiments_dir, self.runs_dir, self.logs_dir):
            d.mkdir(parents=True, exist_ok=True)

    # Path validation -------------------------------------------------------
    def resolve(self, candidate: str | os.PathLike, *, must_exist: bool = True) -> Path:
        """Resolve a user-supplied path and require it to stay inside the root.

        Relative paths are interpreted relative to the workspace root (never the
        process cwd). Symlinks are resolved before the containment check, so a
        link pointing outside the workspace is rejected.
        """
        s = str(candidate)
        _reject_nul(s)
        if not s.strip():
            raise WorkspaceError("Empty path.")
        p = Path(s).expanduser()
        if not p.is_absolute():
            p = self.root / p
        try:
            resolved = p.resolve(strict=must_exist)
        except FileNotFoundError:
            raise WorkspaceError(f"Path does not exist inside the workspace: {s}") from None
        if not resolved.is_relative_to(self.root):
            raise WorkspaceError(f"Path escapes the workspace: {s}")
        return resolved

    def relative(self, path: Path) -> str:
        return str(Path(path).resolve().relative_to(self.root))


def _reject_nul(s: str) -> None:
    if "\x00" in s:
        raise WorkspaceError("Path contains a NUL byte.")
