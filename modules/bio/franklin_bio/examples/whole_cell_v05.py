"""Whole-cell v0.5: two formalisms coupled, plus the analyses that use evidence.

Runs the full v0.5 surface — the coupled fixed point between metabolism and
expression, flux variability, evidence-weighted sensitivity, essentiality, and
the pack retrofit.

Run with::

    PYTHONPATH=modules/bio python -m franklin_bio.examples.whole_cell_v05
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from ..analysis.sensitivity import flux_bound_sensitivity
from ..analysis.variability import flux_variability
from ..core.cell import capabilities, standard_template
from ..core.integration import solve_coupled
from ..data.packs import ecoli_core
from ..submodels.expression import ExpressionSubmodel
from ..submodels.metabolism import MetabolismSubmodel
from ..validation import essentiality
from .whole_cell_v0 import anaerobic_variant

OUTPUT_DIR = Path("runs/bio")


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"schema": "franklin_bio.whole_cell.v0_5"}

    pack = ecoli_core.load()
    genes = pack.gene_ids()
    template = standard_template(genes=genes)

    print("== template")
    for row in capabilities(template):
        mark = "wired   " if row["status"] == "wired" else "declared"
        print(f"  [{mark}] {row['submodel']:52s} {row['formalism']}")
    print(f"  formalisms in play: "
          f"{sorted({r['formalism'] for r in capabilities(template) if r['status'] == 'wired'})}")
    report["capabilities"] = capabilities(template)

    print("\n== coupled fixed point: metabolism <-> expression")
    expression = ExpressionSubmodel().configure(genes, proteome_genes=4400)
    state = solve_coupled(pack, expression=expression)
    print(f"  unburdened growth   {state.unburdened_growth_per_h:.4f} /h")
    print(f"  coupled growth      {state.growth_rate_per_h:.4f} /h")
    print(f"  proteome ATP demand {state.expression.atp_demand_mmol_gdw_h:.3f} mmol/gDW/h "
          f"(scaled x{state.expression.proteome_scale:.0f} from "
          f"{len(genes)} modelled genes to a 4400-gene proteome)")
    print(f"  burden cost         {state.burden_cost() * 100:.1f}% of capacity")
    print(f"  converged={state.converged} in {state.iterations} iterations "
          f"(residual {state.residual:.2e})")
    print(f"  {state.audit.qualify()}")
    report["coupled"] = state.as_dict()

    print("\n== expression noise (what the steady state cannot show)")
    trace = expression.simulate(state.growth_rate_per_h, duration_s=1800.0, seed=3)
    protein = trace["protein"][-1]
    mrna = trace["mrna"][-1]
    print(f"  final mRNA per gene:    mean {mrna.mean():.2f}  max {mrna.max():.0f}")
    print(f"  final protein per gene: mean {protein.mean():.0f}  "
          f"CV {protein.std() / max(protein.mean(), 1e-9):.3f}")
    report["expression_noise"] = {
        "mean_mrna": float(mrna.mean()),
        "mean_protein": float(protein.mean()),
        "protein_cv": float(protein.std() / max(protein.mean(), 1e-9)),
    }

    print("\n== flux variability at 99% of optimum")
    variability = flux_variability(pack)
    print(f"  {variability.verdict()}")
    for name, members in variability.by_class().items():
        print(f"    {name:20s} {len(members):3d}  {', '.join(members[:6])}")
    report["variability"] = variability.as_dict()

    print("\n== evidence-weighted sensitivity")
    engine = MetabolismSubmodel()
    sensitivity = flux_bound_sensitivity(
        pack, lambda p: engine.solve(p, audit=False).objective_value
    )
    print(f"  {sensitivity.verdict()}")
    print(f"  {'parameter':28s} {'evidence':22s} {'influence':>10s} {'exposure':>10s}")
    for entry in sensitivity.dominant()[:6]:
        print(f"  {entry.parameter:28s} {entry.evidence.name:22s} "
              f"{entry.influence:10.4f} {entry.exposure:10.4f}")
    print(f"  measurement plan: {sensitivity.measurement_plan()}")
    report["sensitivity"] = sensitivity.as_dict()

    print("\n== essentiality")
    screen = essentiality.screen(pack)
    summary = screen.as_dict()
    print(f"  confusion {summary['confusion']}  accuracy {summary['accuracy']:.2f}")
    for note in summary["diagnosis"]:
        print(f"  - {note}")
    report["essentiality"] = summary

    print("\n== retrofit: same template, anaerobic pack")
    variant = anaerobic_variant(pack)
    variant_state = solve_coupled(
        variant,
        expression=ExpressionSubmodel().configure(
            variant.gene_ids(), proteome_genes=4400
        ),
    )
    print(f"  coupled growth {variant_state.growth_rate_per_h:.4f} /h "
          f"(aerobic {state.growth_rate_per_h:.4f})")
    print(f"  burden cost    {variant_state.burden_cost() * 100:.1f}% "
          f"(aerobic {state.burden_cost() * 100:.1f}%)")
    report["retrofit"] = variant_state.as_dict()

    path = OUTPUT_DIR / "whole_cell_v05.json"
    path.write_text(json.dumps(report, indent=2, default=str))
    print(f"\nwrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
