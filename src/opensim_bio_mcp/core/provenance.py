"""Hashing and software/platform provenance for run manifests."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import opensim_bio_mcp


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def git_blob_sha1(path: Path) -> str:
    """The SHA-1 git assigns to a file's contents (``git hash-object``).

    GitHub's contents API reports this value, which lets us pin a third-party
    file to an upstream commit and verify it locally without trusting the
    download channel.
    """
    data = Path(path).read_bytes()
    h = hashlib.sha1()
    h.update(b"blob %d\x00" % len(data))
    h.update(data)
    return h.hexdigest()


def sha256_json(obj) -> str:
    """Hash of a canonical JSON encoding (sorted keys, no whitespace)."""
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pkg_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def repo_git_commit() -> dict | None:
    """Commit and dirty flag of the opensim-bio-mcp source checkout, if it is one."""
    src = Path(opensim_bio_mcp.__file__).resolve().parent
    try:
        commit = subprocess.run(
            ["git", "-C", str(src), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5, check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(src), "status", "--porcelain"],
            capture_output=True, text=True, timeout=5, check=True,
        ).stdout.strip() != ""
        return {"commit": commit, "dirty": dirty}
    except Exception:
        return None


def software_versions(include_opensim: bool = True) -> dict:
    versions = {
        "opensim_bio_mcp": opensim_bio_mcp.__version__,
        "python": sys.version.split()[0],
        "numpy": _pkg_version("numpy"),
        "matplotlib": _pkg_version("matplotlib"),
        "pydantic": _pkg_version("pydantic"),
        "mcp": _pkg_version("mcp"),
    }
    if include_opensim:
        from opensim_bio_mcp.core.opensim_import import opensim_available, opensim_version

        ok, _ = opensim_available()
        versions["opensim"] = opensim_version() if ok else None
    return versions


def platform_info() -> dict:
    return {
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "python_implementation": platform.python_implementation(),
        "python_executable": sys.executable,
    }
