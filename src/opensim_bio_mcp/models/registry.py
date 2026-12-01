"""Pinned model registry, fetching, and integrity verification.

A model is referenced either by registry id (preferred: pinned upstream commit
and git blob hash) or by a path inside the workspace (hashed and recorded, but
not pinned to any upstream source).
"""

from __future__ import annotations

import json
import os
import stat
import urllib.request
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from opensim_bio_mcp.core.provenance import git_blob_sha1, sha256_file, utc_now
from opensim_bio_mcp.core.workspace import Workspace
from opensim_bio_mcp.errors import InvalidInputError, ModelIntegrityError, ModelNotFoundError

PROVENANCE_FILE = "PROVENANCE.json"


def load_registry() -> dict:
    text = resources.files("opensim_bio_mcp.models").joinpath("registry.json").read_text("utf-8")
    return json.loads(text)


def registry_entry(model_id: str) -> dict:
    for m in load_registry()["models"]:
        if m["id"] == model_id:
            return m
    known = ", ".join(m["id"] for m in load_registry()["models"])
    raise ModelNotFoundError(f"Unknown model id '{model_id}'. Known ids: {known}")


def registry_model_path(ws: Workspace, model_id: str) -> Path:
    entry = registry_entry(model_id)
    return ws.models_dir / model_id / entry["file"]


@dataclass
class ResolvedModel:
    path: Path
    registry_id: str | None
    sha256: str
    git_blob_sha1: str
    pinned: bool  # True when verified against an upstream-pinned hash
    provenance: dict

    def to_dict(self, ws: Workspace | None = None) -> dict:
        return {
            "path": ws.relative(self.path) if ws else str(self.path),
            "registry_id": self.registry_id,
            "sha256": self.sha256,
            "git_blob_sha1": self.git_blob_sha1,
            "pinned_to_upstream": self.pinned,
            "provenance": self.provenance,
        }


def resolve_model(ws: Workspace, ref: str) -> ResolvedModel:
    """Resolve a registry id or workspace path to a verified model file."""
    if not ref or not isinstance(ref, str):
        raise InvalidInputError("Model reference must be a registry id or a workspace path.")
    looks_like_path = ref.endswith(".osim") or "/" in ref or os.sep in ref
    if not looks_like_path:
        return _resolve_registry(ws, ref)
    path = ws.resolve(ref, must_exist=True)
    if path.suffix != ".osim" or not path.is_file():
        raise InvalidInputError(f"Not an .osim file: {ref}")
    # A path that is a fetched registry model is verified as such.
    for m in load_registry()["models"]:
        if path == registry_model_path(ws, m["id"]).resolve():
            return _resolve_registry(ws, m["id"])
    return ResolvedModel(
        path=path,
        registry_id=None,
        sha256=sha256_file(path),
        git_blob_sha1=git_blob_sha1(path),
        pinned=False,
        provenance={"source": "user-supplied file inside workspace; not pinned upstream"},
    )


def _resolve_registry(ws: Workspace, model_id: str) -> ResolvedModel:
    entry = registry_entry(model_id)
    path = registry_model_path(ws, model_id)
    if not path.is_file():
        raise ModelNotFoundError(
            f"Model '{model_id}' is not in the workspace yet. Run: "
            f"opensim-bio-mcp fetch-models --workspace {ws.root} --model {model_id}"
        )
    verify_against_registry(path, entry)
    prov_path = path.parent / PROVENANCE_FILE
    provenance = json.loads(prov_path.read_text()) if prov_path.is_file() else {}
    sha = sha256_file(path)
    if provenance.get("sha256") and provenance["sha256"] != sha:
        raise ModelIntegrityError(
            f"{path.name}: sha256 differs from the value recorded at fetch time."
        )
    return ResolvedModel(
        path=path.resolve(),
        registry_id=model_id,
        sha256=sha,
        git_blob_sha1=entry["source"]["git_blob_sha1"],
        pinned=True,
        provenance=provenance,
    )


def verify_against_registry(path: Path, entry: dict) -> None:
    src = entry["source"]
    size = path.stat().st_size
    if size != src["size_bytes"]:
        raise ModelIntegrityError(
            f"{path.name}: size {size} B != pinned {src['size_bytes']} B "
            f"(upstream commit {src['commit'][:12]})."
        )
    blob = git_blob_sha1(path)
    if blob != src["git_blob_sha1"]:
        raise ModelIntegrityError(
            f"{path.name}: git blob sha1 {blob} != pinned {src['git_blob_sha1']}."
        )


def fetch_model(ws: Workspace, model_id: str, *, timeout_s: float = 60.0) -> dict:
    """Download a registry model at its pinned commit and verify it.

    The file is written read-only so that tools cannot modify the original.
    Existing verified files are left untouched.
    """
    entry = registry_entry(model_id)
    dest = registry_model_path(ws, model_id)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file():
        verify_against_registry(dest, entry)
        return {"model_id": model_id, "path": str(dest), "status": "already_present_verified"}

    url = entry["source"]["url"]
    tmp = dest.with_suffix(".download")
    with urllib.request.urlopen(url, timeout=timeout_s) as resp:  # noqa: S310 (pinned https URL)
        tmp.write_bytes(resp.read())
    try:
        verify_against_registry(tmp, entry)
    except ModelIntegrityError:
        tmp.unlink(missing_ok=True)
        raise
    tmp.rename(dest)
    os.chmod(dest, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    provenance = {
        "model_id": model_id,
        "file": entry["file"],
        "url": url,
        "repository": entry["source"]["repository"],
        "commit": entry["source"]["commit"],
        "upstream_path": entry["source"]["path"],
        "git_blob_sha1": entry["source"]["git_blob_sha1"],
        "size_bytes": entry["source"]["size_bytes"],
        "sha256": sha256_file(dest),
        "retrieved_at": utc_now(),
        "license": entry["license"],
        "citation": entry["citation"],
    }
    (dest.parent / PROVENANCE_FILE).write_text(json.dumps(provenance, indent=2) + "\n")
    return {"model_id": model_id, "path": str(dest), "status": "fetched_verified", "sha256": provenance["sha256"]}


def list_models(ws: Workspace | None) -> list[dict]:
    out = []
    for m in load_registry()["models"]:
        item = {k: m[k] for k in ("id", "name", "description", "citation", "license", "known_limitations")}
        item["source"] = {k: m["source"][k] for k in ("repository", "commit", "path")}
        if ws is not None:
            p = registry_model_path(ws, m["id"])
            if not p.is_file():
                item["status"] = "not_fetched"
            else:
                try:
                    verify_against_registry(p, m)
                    item["status"] = "present_verified"
                except ModelIntegrityError as exc:
                    item["status"] = f"integrity_failure: {exc}"
            item["workspace_path"] = ws.relative(p) if p.exists() else None
        out.append(item)
    return out
