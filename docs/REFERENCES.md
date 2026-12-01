# References

Accessed 2026-11-26 unless noted.

## Software and distribution

* OpenSim core releases (4.6 tagged Latest): https://github.com/opensim-org/opensim-core/releases
* OpenSim conda files (4.6 osx-arm64 / linux-64 / win-64, py311–313): https://anaconda.org/opensim-org/opensim/files
* OpenSim on PyPI (4.6 wheels; provenance warning): https://pypi.org/project/opensim/
* pyopensim (unofficial repackaging): https://pypi.org/project/pyopensim/
* What's new in OpenSim 4.5: https://opensimconfluence.atlassian.net/wiki/spaces/OpenSim/pages/53091109
* Source headers consulted (main branch):
  `OpenSim/Simulation/Model/Model.h`, `Model/PathActuator.h`,
  `SimbodyEngine/Coordinate.h`, `MomentArmSolver.h/.cpp`
  under https://github.com/opensim-org/opensim-core
* OpenSim models repository (pinned commit `d9b05d470b1a481c222372c85b75772faf8f7792`, 2025-11-05):
  https://github.com/opensim-org/opensim-models
* Rajagopal model README (pinned): https://raw.githubusercontent.com/opensim-org/opensim-models/d9b05d470b1a481c222372c85b75772faf8f7792/Models/Rajagopal/README.txt
* Full-body model SimTK project (license listed as "MIT Use Agreement"): https://simtk.org/home/full_body
* MCP Python SDK v2 docs: https://py.sdk.modelcontextprotocol.io/ · migration guide: https://py.sdk.modelcontextprotocol.io/migration/
* MCP Python SDK v1 maintenance line (for context): https://py.sdk.modelcontextprotocol.io/v1/
* Codex MCP configuration: https://developers.openai.com/codex/mcp
* Name collision (OpenSimulator MCP): https://glama.ai/mcp/servers/dstmbzd6ll

## Scientific

* Rajagopal A, Dembia CL, DeMers MS, Delp DD, Hicks JL, Delp SL. Full-body
  musculoskeletal model for muscle-driven simulation of human gait. *IEEE Trans
  Biomed Eng.* 2016;63(10):2068–2079. Knee: 1 DOF, 0–120° flexion range,
  kinematics from Arnold et al. with an articulating patella.
* Arnold EM, Ward SR, Lieber RL, Delp SL. A model of the lower limb for analysis
  of human movement. *Ann Biomed Eng.* 2010;38(2):269–279.
* Lai AKM, Arnold AS, Wakeling JM. Why are antagonist muscles co-activated in
  my simulation? *Ann Biomed Eng.* 2017;45(12):2762–2774. (Refined Rajagopal
  knee-muscle paths; up to 140° knee flexion.)
* Uhlrich SD, Jackson RW, Seth A, Kolesar JA, Delp SL. Muscle coordination
  retraining inspired by musculoskeletal simulations reduces knee contact force.
  *Sci Rep.* 2022;12:9842. (Changes incorporated in RajagopalLaiUhlrich2023.)
* Sherman MA, Seth A, Delp SL. What is a moment arm? Calculating muscle
  effectiveness in biomechanical models using generalized coordinates. *Proc
  ASME IDETC* 2013. PMC4404026.
* Delp SL, Loan JP, Hoy MG, Zajac FE, Topp EL, Rosen JM. An interactive
  graphics-based model of the lower extremity to study orthopaedic surgical
  procedures. *IEEE Trans Biomed Eng.* 1990;37(8):757–767. (gait2392 lineage.)
* Millard M, Uchida T, Seth A, Delp SL. Flexing computational muscle. *J Biomech
  Eng.* 2013;135(2):021005.

Reference *data* for curve comparison (e.g. Buford et al. 1997 knee moment
arms) is to be located and checked from primary sources in M1-close. No values
have been transcribed.
