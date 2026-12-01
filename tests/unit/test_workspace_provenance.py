import os

import pytest

from opensim_bio_mcp.core.provenance import git_blob_sha1, sha256_file, sha256_json
from opensim_bio_mcp.core.workspace import Workspace
from opensim_bio_mcp.errors import WorkspaceError


def test_requires_explicit_workspace(monkeypatch):
    monkeypatch.delenv("OPENSIM_BIO_MCP_WORKSPACE", raising=False)
    with pytest.raises(WorkspaceError):
        Workspace.open(None)


def test_layout_created(workspace):
    for d in ("models", "experiments", "runs", "logs"):
        assert (workspace.root / d).is_dir()


def test_relative_paths_resolve_against_root_not_cwd(workspace, tmp_path, monkeypatch):
    (workspace.root / "experiments" / "a.json").write_text("{}")
    monkeypatch.chdir(tmp_path)
    assert workspace.resolve("experiments/a.json") == workspace.root / "experiments" / "a.json"


@pytest.mark.parametrize("bad", ["../outside.txt", "/etc/passwd", "experiments/../../x"])
def test_escape_rejected(workspace, tmp_path, bad):
    (tmp_path / "outside.txt").write_text("x")
    with pytest.raises(WorkspaceError):
        workspace.resolve(bad, must_exist=False)


def test_symlink_escape_rejected(workspace, tmp_path):
    target = tmp_path / "secret.txt"
    target.write_text("secret")
    link = workspace.root / "experiments" / "link.txt"
    os.symlink(target, link)
    with pytest.raises(WorkspaceError):
        workspace.resolve("experiments/link.txt")


def test_nul_rejected(workspace):
    with pytest.raises(WorkspaceError):
        workspace.resolve("experiments/a\x00.json", must_exist=False)


def test_missing_path_reported(workspace):
    with pytest.raises(WorkspaceError, match="does not exist"):
        workspace.resolve("experiments/nope.json")


def test_git_blob_sha1_matches_git(tmp_path):
    # `printf 'hello\n' | git hash-object --stdin` == ce013625030ba8dba906f756967f9e9ca394464a
    p = tmp_path / "h.txt"
    p.write_bytes(b"hello\n")
    assert git_blob_sha1(p) == "ce013625030ba8dba906f756967f9e9ca394464a"


def test_sha256(tmp_path):
    p = tmp_path / "h.txt"
    p.write_bytes(b"hello\n")
    assert sha256_file(p) == "5891b5b522d5df086d0ff0b110fbd9d21bb4fc7163af34d08286a2e846f6be03"


def test_sha256_json_is_key_order_independent():
    assert sha256_json({"a": 1, "b": [1, 2]}) == sha256_json({"b": [1, 2], "a": 1})
