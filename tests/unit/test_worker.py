import stat
import sys

import pytest

import opensim_bio_mcp.worker as worker
from opensim_bio_mcp.errors import ExecutionError, ExecutionTimeoutError


def _fake_python(tmp_path, body):
    p = tmp_path / "fakepython"
    p.write_text("#!/bin/sh\n" + body + "\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def test_unknown_job_refused(workspace):
    with pytest.raises(ExecutionError, match="Unknown job"):
        worker.run_job(workspace, "rm_rf", {}, timeout_s=5)


def test_environment_job_reports_missing_opensim(workspace, monkeypatch):
    res = worker.run_job(workspace, "environment", {}, timeout_s=60)
    if res["opensim_available"]:
        pytest.skip("real OpenSim installed; nothing to assert about its absence")
    assert "conda" in res["opensim_import_error"]


def test_error_propagates_with_code_and_log(workspace):
    with pytest.raises(worker.WorkerReportedError) as e:
        worker.run_job(workspace, "inspect_model", {"model": "arm26"}, timeout_s=60)
    d = e.value.to_dict()
    assert d["code"] in {"model_not_found", "opensim_unavailable"}
    assert d["log"].startswith("logs/")


def test_timeout_kills_worker(workspace, tmp_path, monkeypatch):
    monkeypatch.setattr(worker.sys, "executable", _fake_python(tmp_path, "sleep 30"))
    with pytest.raises(ExecutionTimeoutError):
        worker.run_job(workspace, "environment", {}, timeout_s=1)


def test_crash_without_result_reported(workspace, tmp_path, monkeypatch):
    monkeypatch.setattr(worker.sys, "executable", _fake_python(tmp_path, "echo 'Segmentation fault' >&2; exit 139"))
    with pytest.raises(ExecutionError, match="without a result") as e:
        worker.run_job(workspace, "environment", {}, timeout_s=10)
    assert "Segmentation fault" in str(e.value)
