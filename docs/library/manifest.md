# Franklin docs library

Ordered table of contents for Design Studio `/reference` and for agents
reading the repo. Each page is markdown under this directory.

```yaml
sections:
  - id: start
    title: Getting started
    pages:
      - {slug: overview, title: What Franklin is, file: overview.md}
      - {slug: robot-design, title: PhysIDE vs designing a robot, file: robot-design.md}
      - {slug: engineering-method, title: The engineering method, file: engineering-method.md}
      - {slug: engineering-knowledge, title: Where knowledge comes from, file: engineering-knowledge.md}
      - {slug: install, title: Install and first run, file: install.md}
      - {slug: studio, title: Design Studio, file: studio.md}
      - {slug: scene-description, title: Seeing the design, file: scene-description.md}
      - {slug: cli, title: CLI map, file: cli.md}
      - {slug: samples, title: Samples and library compounds, file: samples.md}

  - id: design
    title: Design
    pages:
      - {slug: assemblies, title: Assemblies, ports, and mates, file: assemblies.md}
      - {slug: catalogue, title: Catalogue and part taxonomy, file: catalogue.md}
      - {slug: materials, title: Materials and mass, file: materials.md}
      - {slug: custom-geometry, title: Custom geometry and sketches, file: custom-geometry.md}
      - {slug: parameters, title: Parameters, constraints, variants, file: parameters.md}
      - {slug: projects, title: Documents, projects, subassemblies, file: projects.md}
      - {slug: mechanisms, title: Mechanism building blocks, file: mechanisms.md}
      - {slug: aerial, title: Aerial physical programs, file: aerial.md}
      - {slug: hands, title: Hands and end effectors, file: hands.md}
      - {slug: theme, title: Theme and appearance, file: theme.md}

  - id: verify
    title: Verify
    pages:
      - {slug: requirements, title: Requirements and typed faults, file: requirements.md}
      - {slug: analysis, title: Core design analysis, file: analysis.md}
      - {slug: motion, title: Motion, IK, paths, missions, file: motion.md}
      - {slug: collisions, title: Collisions and interference, file: collisions.md}
      - {slug: revise, title: Traceability, diagnose, revise, file: revise.md}
      - {slug: campaign, title: Design campaign harness, file: campaign.md}
      - {slug: engineering-citations, title: Engineering citations, file: engineering-citations.md}
      - {slug: loop-closure, title: Predictions, maturity, candidates, file: loop-closure.md}
      - {slug: calibration-dfm, title: Calibration, DFM, thermal coupling, file: calibration-dfm.md}
      - {slug: refactor-modal-pcb, title: Refactoring, modal, boards, file: refactor-modal-pcb.md}
      - {slug: lifecycle-explain, title: Traceability, branching, lifecycle, file: lifecycle-explain.md}
      - {slug: structural, title: Structural honesty and FEA, file: structural.md}
      - {slug: actuators, title: Actuators, bearings, duty, file: actuators.md}
      - {slug: safety-accuracy, title: Safety, accuracy, estimation, file: safety-accuracy.md}

  - id: electronics
    title: Electronics
    pages:
      - {slug: electrical, title: Electrical system model, file: electrical.md}
      - {slug: electronics-authoring, title: Electronics authoring, file: electronics-authoring.md}
      - {slug: harness-power, title: Harness, routing, power, file: harness-power.md}
      - {slug: wiring, title: Wiring notes, file: wiring.md}
      - {slug: hdl, title: Control HDL co-model, file: hdl.md}

  - id: simulation
    title: Simulation
    pages:
      - {slug: simulation, title: Simulation overview, file: simulation.md}
      - {slug: task-loop, title: Block-move task loop, file: task-loop.md}
      - {slug: mujoco, title: MuJoCo scenes and assembly MJCF, file: mujoco.md}
      - {slug: balance, title: Balance, ZMP, contact schedules, file: balance.md}
      - {slug: locomotion, title: Locomotion research, file: locomotion.md}
      - {slug: vision, title: Vision and labeled datasets, file: vision.md}

  - id: agents
    title: Agents and MCP
    pages:
      - {slug: mcp-overview, title: MCP overview, file: mcp-overview.md}
      - {slug: mcp-task, title: MCP task tools, file: mcp-task.md}
      - {slug: mcp-design, title: MCP design tools, file: mcp-design.md}
      - {slug: proposals, title: Proposals and AI activity, file: proposals.md}

  - id: fabrication
    title: Fabrication
    pages:
      - {slug: sourcing, title: Sourcing and shopping lists, file: sourcing.md}
      - {slug: build-guides, title: Build guides and travelers, file: build-guides.md}
      - {slug: export, title: Export STEP / STL / DXF / packages, file: export.md}
      - {slug: shopfloor, title: Drawings and shopfloor, file: shopfloor.md}
      - {slug: fab-readiness, title: Fab readiness and release, file: fab-readiness.md}

  - id: compilers
    title: Compilers
    pages:
      - {slug: compile-overview, title: Compilers overview, file: compile-overview.md}
      - {slug: compile-geometry, title: Geometry compile, file: compile-geometry.md}
      - {slug: compile-wiring, title: Wiring compile, file: compile-wiring.md}
      - {slug: compile-firmware, title: Firmware compile, file: compile-firmware.md}
      - {slug: physical-ir, title: Articulated structure and actuation IR, file: physical-ir.md}
      - {slug: codesign, title: Integrated co-design, file: codesign.md}

  - id: reference
    title: Reference
    pages:
      - {slug: adapters, title: Adapter registry, file: adapters.md}
      - {slug: fidelity, title: Evidence and fidelity vocabulary, file: fidelity.md}
      - {slug: module-map, title: Module map, file: module-map.md}
      - {slug: check-tables, title: Check reference tables, file: check-tables.md}
      - {slug: invariants, title: Invariants and safety, file: invariants.md}
      - {slug: decisions, title: Decisions log, file: decisions.md}
```
