"""The single place where `opensim` is imported.

Importing OpenSim lazily keeps every OpenSim-free layer (schema validation,
workspace checks, the MCP server process itself) usable and testable on
machines where OpenSim is not installed, and lets us report its absence as an
explicit, typed error instead of an ImportError deep in a call stack.
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType

from opensim_bio_mcp.errors import OpenSimUnavailableError

_cached: ModuleType | None = None


def import_opensim() -> ModuleType:
    global _cached
    if _cached is not None:
        return _cached
    try:
        import opensim  # type: ignore[import-not-found]
    except Exception as exc:  # ImportError, or a dlopen failure surfacing as OSError
        raise OpenSimUnavailableError(
            "The OpenSim Python bindings could not be imported "
            f"({type(exc).__name__}: {exc}). Install them from the official "
            "conda channel: `conda env create -f environment.yml` (see README)."
        ) from exc
    _cached = opensim
    return opensim


def opensim_available() -> tuple[bool, str | None]:
    try:
        import_opensim()
        return True, None
    except OpenSimUnavailableError as exc:
        return False, str(exc)


def opensim_version(osim: ModuleType | None = None) -> str:
    """Best-effort version string. Tries the documented C++ helpers first."""
    osim = osim or import_opensim()
    for attr in ("GetVersionAndDate", "GetVersion"):
        fn = getattr(osim, attr, None)
        if callable(fn):
            try:
                return str(fn())
            except Exception:
                pass
    return str(getattr(osim, "__version__", "unknown"))


def configure_opensim_logging(log_file: Path | None, level: str = "Info") -> list[str]:
    """Route OpenSim's own logger to a file. Returns warnings (never raises).

    OpenSim logs to stdout by default. Over MCP stdio that is harmless with SDK
    v2 (protocol streams live on private descriptors) and the worker redirects
    its stdout anyway, but a dedicated log file keeps provenance tidy.
    """
    warnings: list[str] = []
    osim = import_opensim()
    logger = getattr(osim, "Logger", None)
    if logger is None:
        return ["opensim.Logger not available; OpenSim messages go to the process stdout."]
    try:
        logger.setLevelString(level)
    except Exception as exc:
        warnings.append(f"Could not set OpenSim log level: {exc}")
    if log_file is not None:
        try:
            logger.addFileSink(str(log_file))
        except Exception as exc:
            warnings.append(f"Could not add OpenSim file log sink: {exc}")
    return warnings
