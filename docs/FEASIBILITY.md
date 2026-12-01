# Phase 0 — Feasibility

Status date: 2026-11-26. Every claim below carries its evidence. Statements
marked **UNVERIFIED** were not executed against a real OpenSim installation
(see §1 for why).

## 1. Environment actually inspected

| Environment | What it is | OpenSim possible? | Evidence |
|---|---|---|---|
| Your Mac (`macbookpro-lan`) | macOS, **arm64** (Apple Silicon), Claude desktop app 7.37095.0 | **Yes**: official `osx-arm64` conda builds of OpenSim 4.6 exist | `get_device_info`: platform darwin, arch arm64 |
| VM linked to your Mac (agent shell) | Ubuntu 22.04.5, **aarch64**, 4 CPU, 3.8 GiB RAM, Python 3.10, `uv` 0.13.8, no conda | **No**: no `linux-aarch64` OpenSim build, and the egress allowlist blocks PyPI and anaconda.org (`X-Proxy-Error: blocked-by-allowlist`) | `uname -a`, `curl -v` 403 |
| Cloud workspace (agent shell) | Linux x86_64, Python 3.13, `mcp` 2.3.0 installed | **No**: the policy proxy returns 403 for conda and PyPI | `curl`: "CONNECT tunnel failed, response 403" |

**Consequence (the one genuine blocker):** the agent could not execute OpenSim
anywhere. All OpenSim-dependent code is written against API signatures read
from `opensim-core` source (§3). It was tested only against an analytic **test
double**, which checks our plumbing and not OpenSim's numbers. The real
integration tests exist and are run by `scripts/setup_macos.sh` on your Mac.
No conda installation was visible to the agent (your `~/.conda` folder exists
but is not shared with this session). The setup script detects
micromamba, mamba or conda, and tells you to install Miniforge if none is found.

## 2. OpenSim distribution (verified 2026-11-26)

* **Latest release: OpenSim 4.6**, tagged "Latest" on GitHub (`opensim-org/opensim-core` releases).
  Release notes: Catch2 tests, static-optimization improvements, new contact and
  muscle classes (`ExponentialContactForce`, `MeyerFregly2016Muscle`),
  `Component::extractComponent/removeComponent`, C++20, a PyPI publishing
  workflow, and Python tutorial notebooks. No change is labelled breaking. Moco's
  `MocoJointReactionGoal::setWeight` was renamed.
* **Conda (`opensim-org` channel)**, the primary install path: `opensim-4.6` builds
  exist for `osx-arm64`, `linux-64` and `win-64`, each for py311, py312 and py313,
  numpy build string `np24` (macOS builds dated 2026-04-13, Linux 2026-04-17).
  **No `linux-aarch64` build.** 4.5.x builds are also available.
* **PyPI `opensim` 4.6** (builds 4.6-1 on 2026-04-26 and 4.6-2 on 2026-06-23) has
  official-looking wheels: cp311–cp313, macOS 15+ universal2,
  manylinux_2_28 x86_64 and win_amd64. **PyPI flags "inconsistent provenance"**
  on these files, so the project does not depend on them by default (D-003).
* **pyopensim** is an *unofficial* PyPI repackaging (4.5.2.x). Not used.
* **Moco**: Moco ships inside the OpenSim 4.x conda package. The separate
  `opensim-moco` conda package stops at 4.5. `get_environment_info` reports
  `moco_available` (via `hasattr(opensim, "MocoStudy")`). **UNVERIFIED on 4.6/arm64.**
* **Python**: MCP SDK v2 requires Python ≥ 3.11 and OpenSim 4.6 supports 3.11–3.13,
  so the pinned interpreter is **3.12**.

## 3. OpenSim API used, verified from source headers (`opensim-core` main)

| Call | Signature (C++) | Notes |
|---|---|---|
| `Model(path)`, `initSystem()` | `explicit Model(const std::string&)`, `SimTK::State& initSystem()` | |
| `Model.assemble(state)` | `void assemble(State&, const Coordinate* = NULL, double weight = 10)` | Satisfies constraints. Behaviour on independent coordinates is not documented, so we **measure** it (posture read-back). |
| `Model.realizePosition(state)` | `void realizePosition(const State&) const` | |
| `Model.getMuscles()` | `const Set<Muscle>&` | |
| `Coordinate.setValue(s, v, enforceConstraints=true)` | | We pass `False`, then assemble once. |
| `Coordinate.getRangeMin/Max()` | | "Rotational coordinate range in radians and Translational in meters." |
| `Coordinate.getMotionType()` | enum `Undefined=0, Rotational=1, Translational=2, Coupled=3` | |
| `Coordinate.getLocked/isDependent/isConstrained(s)` | | |
| `PathActuator.getLength(s)` | `virtual double getLength(const State&) const` | No doc comment upstream. |
| `PathActuator.computeMomentArm(s, coord)` | `virtual double computeMomentArm(const State&, Coordinate&) const` | No sign doc upstream; see below. |

**Moment arm definition, from `MomentArmSolver.cpp`.** The solver applies a
unit tension to the path (`addInEquivalentForces(s, 1.0, ...)`) and maps it to
generalized forces with Jᵀ. It returns `~coupling * generalizedForces`. The
coupling vector comes from setting the target coordinate's speed to 1 and
projecting velocity constraints (`projectU`), so coupler constraints are
handled generically. It unlocks the coordinate on an internal state copy. By
virtual work this should equal −dL/dq along the constraint manifold. **We do
not assume this.** Every run checks it with a finite difference. See also
Sherman, Seth & Delp (2013).

**UNVERIFIED Python-binding details.** These are written defensively and
confirmed by the integration tests: `Set.contains(name)`, `Set.get(name)`,
`opensim.State(state)` copy constructor, `GetVersionAndDate()`,
`Logger.setLevelString/addFileSink`, and `Joint.get_coordinates(i)`.

## 4. Headless operation, file formats, visualization

* All computations here are headless (no visualizer is created). OpenSim prints
  logs to stdout, which MCP SDK v2 tolerates. Measured with SDK 2.3.0: both
  Python `print` and raw `os.write(1, ...)` inside a tool left the stdio protocol
  intact. Logs are also routed to `opensim.log`.
* Formats: `.osim` (XML model), `.mot`/`.sto` (motions and states), `.trc`
  (markers). Milestone 1 reads only `.osim`.
* Visualization options (Phase 5, not built): Simbody visualizer (needs a GUI),
  OpenSim Creator, geometry export to Blender. Mesh geometry is **not**
  fetched yet; computations don't need it.

## 5. Models

| Id | Pin | Why |
|---|---|---|
| `rajagopal2016` | `opensim-models@d9b05d47`, git blob `f0bbab84…`, 874 820 B | Peer-reviewed (IEEE TBME 2016); distributed with OpenSim 4.5+; knee with patellar coupling, which exercises constraint handling |
| `arm26` | same commit, blob `2ff45814…`, 90 192 B | Fast integration fixture |

Upstream README: Rajagopal2016.osim was converted to 4.5 XML with
`fiber_damping=0.1`. `RajagopalLaiUhlrich2023.osim` (Lai 2017 + Uhlrich 2022
changes: deeper knee flexion, revised knee-muscle paths) is the obvious second
model for a comparison experiment.

## 6. Licensing

* OpenSim core: Apache-2.0. MCP Python SDK: MIT.
* `opensim-models` repo: **no license file or statement found** in README or root.
* Rajagopal full-body model: SimTK project page lists "MIT Use Agreement". The
  agreement text was not retrievable (link target is a placeholder).
  **Unresolved.**
* Policy until resolved: models are downloaded into the user's workspace at
  pinned URLs and are **never committed or redistributed** (`.gitignore`
  excludes `workspace/`).

## 7. Existing work

* **No OpenSim (musculoskeletal) MCP server found.** The packages named
  `opensim-mcp` on registries (glama.ai, lobehub) target **OpenSimulator**, the
  virtual-world server. **Name collision**: pick a distinct package name before
  publishing (resolved: `opensim-bio-mcp`, see DECISIONS D-023).
* Related, not MCP: OpenCap (video → OpenSim pipeline), OpenSim Creator, the
  official Jupyter tutorials (added in 4.6). A broader survey of AI-agent ×
  biomechanics work is assigned to the research reviewer (human or agent), see ROADMAP.

## 8. Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| A Python-binding detail differs on 4.6 (e.g. `Set.contains`) | medium | Guarded calls; integration tests pinpoint failures on first run |
| `assemble()` perturbs independent coordinates | low–medium | Achieved posture read back and checked every sample (`posture_held`) |
| Wrapping-surface discontinuities break FD agreement locally | medium | Failures listed individually, not averaged away |
| Rajagopal knee-muscle paths at deep flexion | known (Lai 2017) | Sweep limited to 0–110°; 2023 model as follow-up |
| conda solve conflicts (numpy 2 / np24 build) | low | Single pinned env file; fallback: PyPI wheel after provenance check |
| Native crash in OpenSim kills the server | low | Worker subprocess + timeout + CPU limit |
