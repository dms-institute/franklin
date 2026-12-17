# Solver roadmap: Franklin Everything

Franklin simulates by **wrapping established open solvers** behind the adapter registry
(`src/physical_agent/adapters/registry.py`), not by writing new physics engines. Franklin adds
the shared scene and design format, coupling between solvers, verification and honesty
(`wired` / `partial` / `missing`), the AI/MCP interface, and the link to manufacturing.

Goal: one environment that covers every physical scale and domain, from molecules to vehicles,
plus photoreal rendering, on any hardware.

## Adapter contract (every new solver)

Each adapter must provide:

1. **Capability record** in the registry: id, domain, status, fidelity, license, hardware needs.
2. **Scene translation**: Franklin design/scene → solver input (mesh, MJCF, netlist, topology…).
3. **Run**: subprocess or Python binding, with timeout, version pinning and a deterministic seed.
4. **Result translation**: solver output → typed Franklin results with units and provenance hash.
5. **Validation case**: at least one benchmark with a known analytic or published answer.
   An adapter stays `partial` until this passes in CI.
6. **Install path**: `uv` extra, conda env (as Nano's `.nano-env` worker does), or container.

**Licensing:** Franklin is Apache-2.0. GPL solvers (OpenFOAM, Code_Aster, KiCad, GROMACS,
Elmer, ngspice parts) must run as **separate processes** called through files or CLI, never
linked or vendored.

## Current state (from the registry)

- **Wired / partial:** analytic CAD, CadQuery/OpenCASCADE, deterministic physics, MuJoCo (MJCF),
  contact dynamics, centroidal gait MPC, Franklin solid FEA, CalculiX (partial),
  scikit-fem (partial), electronics authoring, HDL control, HIL.
- **Already named as missing:** FreeCAD CAD/CAM, Salome mesh, Code_Aster, OpenFOAM, SU2,
  MOOSE, Elmer, OpenModelica, OpenMDAO, Project Chrono, KiCad PCB, ROS 2 / Gazebo, Capella.
- **Nano:** atomistic, electronic, molecular (CRN, hybridization), Brownian particle,
  continuum transport, photophysics, reduced-order fits.

## What to add, by domain

Priority: **P0** = needed by current products (Drone XS, robots, printed parts), **P1** = next
6 months, **P2** = later.

### 1. Rigid body, robotics, vehicles
| Solver | Use | Priority |
|---|---|---|
| MuJoCo (+ MJX on GPU) | finish `mujoco_mjcf` → wired; batched RL | P0 |
| Genesis | GPU multiphysics robot sim, fast RL | P1 |
| Newton (NVIDIA Warp-based, open) | GPU differentiable robot physics | P1 |
| Project Chrono | vehicles, granular terrain, flexible bodies | P1 |
| Drake | contact-rich manipulation, optimization, verification | P2 |
| ROS 2 + Gazebo | software-in-the-loop for real robot stacks | P1 |

### 2. Aerial
| Solver | Use | Priority |
|---|---|---|
| PX4 SITL / ArduPilot SITL | real flight firmware against Franklin dynamics | P0 (Drone XS) |
| Betaflight SITL | FPV-class flight controller loop | P0 (Drone XS) |
| Blade-element rotor model (in-house on top of existing physics) | thrust/torque from prop geometry | P0 |

### 3. Structures and solids
| Solver | Use | Priority |
|---|---|---|
| Gmsh | universal meshing for all FEA/CFD adapters | P0 |
| CalculiX | finish → wired (static, modal, thermal) | P0 |
| Code_Aster | nonlinear, fatigue, contact | P1 |
| FEniCSx | custom PDEs, coupled problems | P1 |
| PrusaSlicer / CuraEngine CLI | print-time, supports, warp risk for printed parts | P0 |

### 4. Fluids, thermal, aero
| Solver | Use | Priority |
|---|---|---|
| OpenFOAM | general CFD, enclosure cooling, prop wash | P1 |
| SU2 | external aero, adjoint shape optimization | P1 |
| Lattice-Boltzmann (e.g. waLBerla / Palabos) | fast transient flow, GPU-friendly | P2 |

### 5. Multiphysics and systems
| Solver | Use | Priority |
|---|---|---|
| OpenModelica (FMI/FMU export) | system-level: battery, motor, thermal, controls | P0 |
| Elmer | electromagnetics + heat + structure coupled | P1 |
| MOOSE | heavy coupled multiphysics | P2 |
| preCICE | coupling layer between solvers (FSI, conjugate heat) | P1 |
| OpenMDAO | design optimization across all adapters | P1 |

### 6. Electronics and electromagnetics
| Solver | Use | Priority |
|---|---|---|
| ngspice | analog circuit simulation from Franklin netlists | P0 |
| KiCad (CLI) | PCB layout, DRC, Gerbers | P0 |
| Verilator | fast simulation of `franklin_ctrl` HDL | P1 |
| openEMS | antennas, RF, signal integrity | P2 |
| Meep | photonics / FDTD | P2 |
| FEMM / Elmer magnetics | motor design (ties to motor work) | P1 |

### 7. Molecular and materials (Franklin Nano)
| Solver | Use | Priority |
|---|---|---|
| OpenMM | GPU molecular dynamics | P0 for Nano |
| oxDNA (conda-forge) | DNA/RNA nanostructures | P0 for Nano |
| LAMMPS | materials, polymers, coarse-grained | P1 |
| GROMACS | biomolecular MD at scale | P2 |
| xTB / PySCF / Psi4 | quantum chemistry, electronic structure | P1 |
| ASE | glue layer across atomistic codes (already present) | — |

### 8. Biology and chemistry systems (Franklin Bio)
| Solver | Use | Priority |
|---|---|---|
| Tellurium / libRoadRunner (SBML) | biochemical networks | P1 |
| COPASI | stochastic kinetics | P2 |
| PhysiCell | multicellular, tissue-scale agents | P2 |
| Cantera | combustion, reaction kinetics, batteries | P1 |

### 9. Rendering: real time to photoreal
| Tool | Use | Priority |
|---|---|---|
| three.js / WebGPU | in-browser real-time viewer (Studio, everythingsimulator.org) | P0 |
| Blender Cycles (headless) | photoreal product renders, build videos | P0 |
| Mitsuba 3 | differentiable rendering, physically accurate sensor sim | P1 |
| Filament | high-quality real-time PBR on any GPU | P1 |
| OpenUSD | scene interchange with Isaac, Blender, Omniverse tools | P1 |
| Gaussian splatting (gsplat) | real-world scene capture → simulation backdrops | P2 |
| Sensor models: camera noise, lidar, IMU, depth | synthetic data for robot perception | P1 |

## Cross-cutting work

1. **Unified scene format:** one Franklin scene that can be exported to MJCF, URDF, USD, Gmsh,
   SPICE netlists and Modelica, so every adapter reads the same design.
2. **Coupling:** preCICE + FMI as the standard way two adapters exchange state in one run.
3. **Compute:** batch and GPU scheduling across adapters; shared kernels will move into the
   DMSI Compute Engine once a second workload needs them.
4. **Validation suite:** one published benchmark per adapter, run in CI; status is only
   promoted to `wired` when it passes.
5. **Packaging:** each solver installable on demand (`franklin solvers install <id>`), so the
   base install stays light and runs on CPU-only machines.

## Suggested order

1. P0 for products: finish MuJoCo and CalculiX, add Gmsh, slicer CLI, PX4/Betaflight SITL,
   ngspice, KiCad CLI, OpenModelica, Blender Cycles renders.
2. Nano P0: OpenMM, oxDNA.
3. Coupling and scene format (USD, preCICE), then CFD (OpenFOAM, SU2).
4. GPU robotics (Genesis, Newton, MJX) and photoreal sensor simulation (Mitsuba, sensor models).
5. Everything else by demand.
