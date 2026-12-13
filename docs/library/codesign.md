# Integrated co-design

One source program compiles an architecture brief, a functional morphology, or
an explicit articulated structure into constructive geometry, grounded drives,
packaging checks, tendon mechanics, structural evidence, and an optional
closed-loop MuJoCo experiment. No product template is implicit in the schema.

## Architecture source

`architecture_intent` is the useful source when an agent knows the intended
topology but should not have to spell out every compiled link. It declares one
root member and ordered serial chains. Each chain names its parent anchor,
attachment, end offset, joint axes/limits, material, and either an explicit
section or a declared-load bending screen. The compiler emits the ordinary,
editable `FunctionalMorphologySpec`; subsequent drive selection and packaging
use that same graph. Generated members are dressed by default
(`mechanism_dress.py`): housings track the compiled joint interface, links
taper into them, and cable exits are named sites. That is a visual language
on estimated geometry, not a manufacturer product.

The bending screen is a first candidate, not release structural proof. It
records the load, material strength, safety factor, and omitted effects; joint
load paths, holes, buckling, fatigue, FEA, tolerances, and physical testing stay
open until evidence addresses them.

## Tendon and contact mechanics

End-effector programs can carry cable rated tension, capstan coefficient,
actual interior route bend radii, minimum permitted bend radius, and required
joint output torques. Franklin measures the route, screens post-capstan tendon
effort, capacity, joint torque, and bend radius, and names missing inputs.
Polyline turns are only a route proxy: pulley contact, wear, fatigue,
termination strength, grasp mechanics, and tactile calibration remain unproven.

## Optional dynamics

`dynamics_validation` is never implicit. When requested for a free-standing
assembly, the coupled compiler runs its registered centroidal torque/contact
controller against the compiled MuJoCo model, uses an authored torque limit or
the weakest selected reducer limit, and saves the controller trace in the
report. This is a standing-balance experiment, not footstep planning, gait
generation, MPC, calibrated friction, or hardware validation.

## FEL contract loop

FEL can own the requirement/evidence side of that compile. Embed a compiler
program with `compiler = "franklin.codesign.v1"`, an exact CoDesignSpec JSON
source, and optional explicit `FEL requirement → Franklin requirement` bindings.
Then use:

```text
fel compile design.fel --program arm
fel_set_compiler_program → fel_compile_codesign
POST /api/fel/codesign
```

The compiler result returns to the same FEL design as generated requirements,
evidence nodes, coverage, hashes, and explicit convergence, packaging, and
structural verdicts. A requested dynamic experiment becomes a fourth FEL
verdict. An unmatched FEL requirement remains unresolved; requirement names are
never matched by prose similarity.

The live MCP form can also commit the same deterministic request through a
Franklin DesignSession, preserving Studio geometry, undo history, and replay.

## Evidence boundary

Franklin's current co-design loop is estimated rigid-body engineering. Its
results are therefore imported to FEL at `assumed`, even where a numerical
checker passed. A requirement that demands `simulated`, `bounded`, or `tested`
continues to fail coverage until evidence of that real strength is attached.
`physical_validation` remains false.

## Interfaces

`get_codesign_schema`, `compile_codesign`, `inspect_codesign`,
`fel_set_compiler_program`, `fel_list_compiler_programs`,
`fel_compile_codesign`.

Studio: `/api/codesign` and `/api/fel/codesign`. Failures are structured; a
failed FEL request does not replace the current Studio assembly.
