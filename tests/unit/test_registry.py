import os
import stat

import pytest

from opensim_bio_mcp.errors import InvalidInputError, ModelIntegrityError, ModelNotFoundError, WorkspaceError
from opensim_bio_mcp.models.registry import (
    list_models,
    load_registry,
    registry_entry,
    registry_model_path,
    resolve_model,
    verify_against_registry,
)


def test_registry_entries_are_complete_and_pinned():
    reg = load_registry()
    assert reg["schema_version"] == "opensim-mcp/model-registry/v1"
    for m in reg["models"]:
        src = m["source"]
        assert len(src["commit"]) == 40 and len(src["git_blob_sha1"]) == 40
        assert src["commit"] in src["url"], "URL must point at the pinned commit, not a branch"
        assert src["url"].startswith("https://")
        assert m["license"]["verified_for_redistribution"] is False  # until a human verifies it
        assert m["citation"] and m["known_limitations"]


def test_unknown_id(workspace):
    with pytest.raises(ModelNotFoundError):
        resolve_model(workspace, "no_such_model")


def test_not_fetched_gives_actionable_error(workspace):
    with pytest.raises(ModelNotFoundError, match="fetch-models"):
        resolve_model(workspace, "arm26")
    assert {m["id"]: m["status"] for m in list_models(workspace)}["arm26"] == "not_fetched"


def test_tampered_file_detected(workspace):
    entry = registry_entry("arm26")
    p = registry_model_path(workspace, "arm26")
    p.parent.mkdir(parents=True)
    p.write_bytes(b"x" * entry["source"]["size_bytes"])  # right size, wrong content
    with pytest.raises(ModelIntegrityError, match="git blob"):
        verify_against_registry(p, entry)
    with pytest.raises(ModelIntegrityError):
        resolve_model(workspace, "arm26")
    status = {m["id"]: m["status"] for m in list_models(workspace)}["arm26"]
    assert status.startswith("integrity_failure")


def test_user_model_path_is_hashed_not_pinned(workspace):
    p = workspace.models_dir / "mine" / "m.osim"
    p.parent.mkdir(parents=True)
    p.write_text("<OpenSimDocument/>")
    rm = resolve_model(workspace, "models/mine/m.osim")
    assert rm.pinned is False and len(rm.sha256) == 64


def test_non_osim_and_outside_paths_rejected(workspace, tmp_path):
    (workspace.models_dir / "x.txt").write_text("x")
    with pytest.raises(InvalidInputError):
        resolve_model(workspace, "models/x.txt")
    (tmp_path / "evil.osim").write_text("x")
    with pytest.raises(WorkspaceError):
        resolve_model(workspace, str(tmp_path / "evil.osim"))
