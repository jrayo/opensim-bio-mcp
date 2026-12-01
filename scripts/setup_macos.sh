#!/usr/bin/env bash
# One-shot setup and verification on macOS (Apple Silicon) or Linux x86_64.
#
#   bash scripts/setup_macos.sh            # create env, install, fetch models, run tests + experiment
#
# Uses the first of: micromamba, mamba, conda. Network is needed for conda,
# pip (mcp SDK) and the two pinned model files from raw.githubusercontent.com.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO="$(pwd)"
ENV_NAME=opensim-bio-mcp
WS="${OPENSIM_BIO_MCP_WORKSPACE:-$REPO/workspace}"

say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }

say "Platform"
uname -a
if [[ "$(uname -s)" == "Darwin" ]]; then sw_vers || true; fi

say "Locating a conda-compatible package manager"
if command -v micromamba >/dev/null; then PM=micromamba
elif command -v mamba >/dev/null; then PM=mamba
elif command -v conda >/dev/null; then PM=conda
else
  cat <<'EOF'
No conda/mamba/micromamba found. Install Miniforge (conda-forge defaults), then re-run:
  brew install --cask miniforge      # or see https://github.com/conda-forge/miniforge
  conda init "$(basename "$SHELL")" && exec "$SHELL"
EOF
  exit 1
fi
echo "using $PM ($($PM --version | head -1))"

say "Creating/updating env '$ENV_NAME' from environment.yml"
if $PM env list | awk '{print $1}' | grep -qx "$ENV_NAME"; then
  $PM env update -n "$ENV_NAME" -f environment.yml
else
  $PM env create -n "$ENV_NAME" -f environment.yml -y 2>/dev/null || $PM env create -n "$ENV_NAME" -f environment.yml
fi
RUN=("$PM" run -n "$ENV_NAME")

say "Installing opensim-bio-mcp (editable, no dependency changes)"
"${RUN[@]}" python -m pip install -e ".[dev]" --no-deps

say "OpenSim import check"
"${RUN[@]}" python -c "import opensim, sys; print('OpenSim', opensim.GetVersionAndDate(), '| python', sys.version.split()[0]); print('Moco:', hasattr(opensim, 'MocoStudy'))"

say "Workspace: $WS"
"${RUN[@]}" opensim-bio-mcp init-workspace --workspace "$WS"
"${RUN[@]}" opensim-bio-mcp fetch-models --workspace "$WS"

say "Unit + integration tests (integration uses the real OpenSim)"
OPENSIM_BIO_MCP_TEST_WORKSPACE="$WS" "${RUN[@]}" python -m pytest -v

say "First experiment"
set +e
"${RUN[@]}" opensim-bio-mcp run-experiment experiments/knee_flexion_muscle_geometry/spec.json --workspace "$WS" | tee "$WS/logs/last_run_summary.json"
status=${PIPESTATUS[0]}
set -e
LATEST="$(ls -dt "$WS"/runs/knee-flexion-muscle-geometry/*/ | head -1)"
echo "run directory: $LATEST (exit $status: 0 succeeded, 3 completed with failed checks, 1 failed)"

say "Independent cross-check against the raw OpenSim API"
"${RUN[@]}" python scripts/verify_direct_opensim.py "$LATEST" --every 5 || true

PY="$("${RUN[@]}" python -c 'import sys; print(sys.executable)')"
BIN="$(dirname "$PY")/opensim-bio-mcp"
say "MCP client configuration"
cat <<EOF
Codex (~/.codex/config.toml):

[mcp_servers.opensim]
command = "$BIN"
args = ["serve", "--workspace", "$WS"]
startup_timeout_sec = 30
tool_timeout_sec = 900

or:  codex mcp add opensim -- "$BIN" serve --workspace "$WS"

Claude Code:  claude mcp add opensim -- "$BIN" serve --workspace "$WS"
EOF
