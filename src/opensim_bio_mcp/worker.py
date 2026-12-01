"""Run one allowlisted job in a separate process.

Why a subprocess: OpenSim is a large C++ library. A segfault, an infinite
loop in a solver, or runaway memory in it must not take down the MCP server,
and must be reported as an error with a log, not as silence. The parent
enforces a wall-clock timeout (and, on POSIX, a CPU-time limit); the child's
stdout/stderr go to a log file in <workspace>/logs/.

Child usage (internal):  python -m opensim_bio_mcp.worker <job> <args.json> <result.json>
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

from opensim_bio_mcp.core.provenance import utc_now
from opensim_bio_mcp.core.workspace import ENV_VAR, Workspace
from opensim_bio_mcp.errors import ExecutionError, ExecutionTimeoutError, OpenSimMCPError

CPU_LIMIT_VAR = "OPENSIM_BIO_MCP_CPU_LIMIT_S"


def run_job(ws: Workspace, job: str, args: dict, *, timeout_s: float) -> dict:
    """Execute `job` in a child process. Returns the job's result dict or raises."""
    from opensim_bio_mcp.jobs import JOBS

    if job not in JOBS:
        raise ExecutionError(f"Unknown job '{job}'")
    ws.logs_dir.mkdir(parents=True, exist_ok=True)
    stamp = utc_now().replace(":", "").replace("-", "")
    log_path = ws.logs_dir / f"{stamp}-{job}-{os.getpid()}.log"
    with tempfile.TemporaryDirectory(prefix="osmcp-") as tmp:
        args_path, result_path = Path(tmp) / "args.json", Path(tmp) / "result.json"
        args_path.write_text(json.dumps(args))
        env = dict(os.environ, **{ENV_VAR: str(ws.root), CPU_LIMIT_VAR: str(int(timeout_s) + 5)})
        with open(log_path, "w") as log:
            try:
                proc = subprocess.run(
                    [sys.executable, "-m", "opensim_bio_mcp.worker", job, str(args_path), str(result_path)],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    cwd=str(ws.root), env=env, timeout=timeout_s,
                )
            except subprocess.TimeoutExpired:
                raise ExecutionTimeoutError(
                    f"Job '{job}' exceeded {timeout_s:g} s and was killed. Log: {ws.relative(log_path)}"
                ) from None
        if result_path.is_file():
            payload = json.loads(result_path.read_text())
            if payload.get("ok"):
                return payload["result"]
            err = payload.get("error", {})
            raise _rebuild(err, log_path, ws)
        raise ExecutionError(
            f"Worker for '{job}' exited with code {proc.returncode} without a result "
            f"(crash?). Log tail:\n{_tail(log_path)}\nLog: {ws.relative(log_path)}"
        )


def _apply_cpu_limit() -> None:
    """Set RLIMIT_CPU in the child (preexec_fn is unsafe in threaded parents)."""
    raw = os.environ.get(CPU_LIMIT_VAR)
    if not raw or os.name != "posix":
        return
    try:
        import resource

        cpu = int(raw)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 5))
    except Exception:
        pass


def _tail(path: Path, n: int = 20) -> str:
    try:
        return "\n".join(path.read_text(errors="replace").splitlines()[-n:])
    except Exception:
        return "<no log>"


class WorkerReportedError(OpenSimMCPError):
    def __init__(self, err: dict, log: str):
        super().__init__(err.get("message", "worker error"))
        self.code = err.get("code", "error")
        self.err = err
        self.log = log

    def to_dict(self) -> dict:
        return dict(self.err, log=self.log)


def _rebuild(err: dict, log_path: Path, ws: Workspace) -> OpenSimMCPError:
    return WorkerReportedError(err, ws.relative(log_path))


def _child(job: str, args_path: str, result_path: str) -> int:
    from opensim_bio_mcp.jobs import JOBS

    _apply_cpu_limit()
    try:
        ws = Workspace.open()
        args = json.loads(Path(args_path).read_text())
        result = JOBS[job](ws, **args)
        payload = {"ok": True, "result": result}
    except OpenSimMCPError as exc:
        traceback.print_exc()
        payload = {"ok": False, "error": exc.to_dict()}
    except Exception as exc:
        traceback.print_exc()
        payload = {"ok": False, "error": {"code": "unexpected", "type": type(exc).__name__, "message": str(exc)}}
    Path(result_path).write_text(json.dumps(payload, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(_child(*sys.argv[1:4]))
