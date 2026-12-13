# PhysIDE vs designing a robot

**Verdict: no.** PhysIDE is not sufficient as the environment a practicing
engineer would use to design a robot end-to-end (CONOPS → released CAD / PCB /
software → shop → lab → certified plant).

It **is** sufficient as a **local Physical IDE** for shop-scale articulated
machines: catalogue parts, port mates, typed requirements, MuJoCo on the
authored assembly, evidence hashes, and `fab_ready` software gates. That is a
real product slice. It is not SolidWorks + Onshape PDM + Ansys + KiCad + ROS 2
+ a test lab.

Hosted [https://physide.org](https://physide.org) is a capacity-capped demo.
Real work is local `make design-studio`.

`physical_validation` stays false. Missing stays missing. This page is
**declared** product honesty, not a measurement.

## Query the inventory

The typed source of truth is
`hardware/robot_design_sufficiency.py` (schema
`franklin.robot_design_sufficiency.v1`). Claiming
`sufficient_for_end_to_end_robot_design=true` is a known failure.

```bash
python3 -m physical_agent robot-design-sufficiency --assess
python3 -m physical_agent robot-design-sufficiency --domain electronics
python3 -m physical_agent robot-design-sufficiency --class named_missing
```

MCP (open orientation tools; no harness ack required):

- `get_robot_design_sufficiency_schema`
- `get_robot_design_sufficiency` (`domain`, `gap_class`, `assess_only`)

Also call `list_adapter_capabilities` for the open-stack foundation map.

## How to read a gap

| Class | Meaning |
| --- | --- |
| `absent` | Not in the product. |
| `named_missing` | Declared in `adapters/registry.py` until a real backend is bound. |
| `present_not_dor` | A module exists at estimated / declared / envelope fidelity; an engineer still needs another tool as design-of-record. |
| `refused` | Product law (invariants). Do not implement as a feature. |

## What it already covers

Editable assemblies (parts, ports, mates, drives, nets); catalogue and PartSpec
tables; custom OpenCascade feature trees; typed requirements that stay
unevaluated rather than silently passing; motion / IK / path samples;
inverse-dynamics drive sizing; lumped motor thermal; ISO fits; GD&T arithmetic;
ISO 13849 *inputs*; fatigue *screens*; system electronics *package* (not PCB);
MJCF of the live machine; software HIL protocol; shop kit designations (no
carts); MCP + Studio Propose with a geometry judge; hashed transcripts.

A three-axis T-slot arm sample plus a simulator-backed authoring loop is not a
product robot.

Constructible slices that now exist at estimated/declared fidelity (still not
design-of-record): brake-formed unfold, instance patterns, named mate
non-convergence, AABB section + balloon explode, Hex2 mesh-quality / two-mesh
delta, null-space IK, xacro wrapper, DXF kerf inset, joining/CM/regulatory
records, pinhole FOV, STO proof-test *procedures*, locked-path digest, IEC
62443 / env-hazard checklists, board stackup / pin mux / EMC plan authoring,
Monte Carlo FK scatter. KiCad, ROS 2, OpenFOAM, certified FEA, purchasing, and
hardware actuation were not implemented and will not be stubbed. Later screens:
control bandwidth from a named mode, scanner `S = v T + C`, fluid `P·Q` leak
power, E(T) interpolation — still estimated/declared, not design-of-record.

## Domains

Every domain below has typed rows in the inventory. Use `--domain ID`.

| ID | Title |
| --- | --- |
| `systems` | Systems engineering and product lifecycle |
| `cad` | Mechanical CAD |
| `catalogue` | Catalogue, sourcing, and detailed components |
| `structure` | Structure, materials, thermofluids |
| `mechanisms` | Mechanisms, kinematics, dynamics |
| `actuation` | Actuation and powertrain |
| `electronics` | Electronics |
| `sensing` | Sensing, perception, calibration |
| `controls` | Controls, software, middleware |
| `safety` | Safety and compliance |
| `manufacturing` | Manufacturing, quality, shop floor |
| `simulation` | Simulation completeness |
| `studio` | Human engineer UX (Studio) |
| `knowledge` | Knowledge, citations, datasheets |
| `refused` | Intentionally not missing |

## Named missing adapters

These stay `status=missing` until a real adapter is bound. The inventory
cross-checks them against the registry.

- Capella / Arcadia (`capella_architecture`)
- FreeCAD (`freecad_cad`)
- SALOME / Gmsh (`salome_mesh`)
- Code_Aster (`code_aster_structural`)
- scikit-fem Hex2 on rectangular members (`scikit_fem_structural`, **partial**, not certified)
- OpenFOAM (`openfoam_cfd`), SU2 (`su2_cfd`)
- MOOSE (`moose_multiphysics`), Elmer (`elmer_multiphysics`)
- OpenModelica (`openmodelica`)
- OpenMDAO (`openmdao`)
- Project Chrono (`project_chrono`)
- KiCad (`kicad_pcb`)
- ROS 2 / Gazebo (`ros2_gazebo`)
- FreeCAD CAM / LinuxCNC (`freecad_cam`)

Wired Franklin paths are almost all `fidelity=estimated` and cannot set
`physical_validation=True`. CalculiX and scikit-fem are **partial**
(rectangular members only), not missing. Arbitrary-solid / certified FEA,
KiCad, ROS 2, OpenFOAM, and FreeCAD stay named-missing.

## Intentionally not missing

Do not "fix" these by adding them:

- Purchasing / checkout / carts
- Unrestricted fabrication and hazardous bio/chem
- Weapon, targeting, autonomous engagement
- Agent edits to e-stop, torque-limit, collision-stop, or authorization
- Claiming sim or `fab_ready` as physical validation
- Claiming voxel FEA or MuJoCo as certified analysis
- A paid cloud CAD that replaces the local kernel

## Bottom line

PhysIDE is the right *shape* of tool for robot design (assembly as source of
truth, verifiers decide, missing stays missing). It is years of
discipline-specific depth short of what an engineer would actually design a
robot *in*.

You can author and judge a shop-scale articulated machine in PhysIDE; you
cannot take a robot from requirement to released CAD, PCB, firmware, factory,
and certified plant without leaving PhysIDE for almost every specialist tool,
and PhysIDE cannot yet consume those tools' results except as hashed external
evidence.
