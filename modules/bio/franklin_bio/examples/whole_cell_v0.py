"""Whole-cell v0.1 end to end, including the retrofit.

Binds the standard template to a pack, grows it, screens every gene for
essentiality, audits the evidence each call rests on, then **swaps the pack**
for a variant organism and re-runs the identical template — which is the point
of the split.

Run with::

    PYTHONPATH=modules/bio python -m franklin_bio.examples.whole_cell_v0
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from ..core.cell import capabilities, standard_template
from ..data.pack import DataPack
from ..data.packs import ecoli_core
from ..validation import essentiality

OUTPUT_DIR = Path("runs/bio")


def anaerobic_variant(pack: DataPack) -> DataPack:
    """A second 'organism': the same network with no oxygen available.

    A cheap but genuine retrofit — the template is untouched, only the pack
    changes, and the biology changes with it. A real retrofit would be a
    different BiGG model through ``from_cobra_json``.
    """

    payload = pack.to_cobra_dict()
    for reaction in payload["reactions"]:
        if reaction["id"] == "EX_o2":
            reaction["upper_bound"] = 0.0
    variant = DataPack.from_cobra_dict(
        payload,
        organism=f"{pack.organism}, anaerobic",
        evidence={"known_essential": dict(pack.known_essential)},
    )
    variant.model_id = "ecoli_core_reduced_anaerobic"
    variant.notes = "same network, oxygen uptake closed"
    return variant


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"schema": "franklin_bio.whole_cell.v0_1"}

    print("== template capabilities")
    for row in capabilities():
        mark = "wired   " if row["status"] == "wired" else "declared"
        print(f"  [{mark}] {row['submodel']:52s} {row['formalism']}")
        if row["status"] != "wired":
            print(f"             {row['reason']}")
    report["capabilities"] = capabilities()

    template = standard_template()
    print(f"\n  unmet state variables: {sorted(template.unmet())}")
    print(f"  caveat: {template.notes}")

    print("\n== pack")
    pack = ecoli_core.load()
    issues = pack.validate()
    print(f"  {pack.organism}")
    print(f"  validation: {'clean' if not issues else issues}")
    for key, value in pack.as_dict().items():
        if key in {"n_reactions", "n_metabolites", "n_genes", "objective",
                   "evidence_summary"}:
            print(f"  {key}: {value}")
    report["pack"] = pack.as_dict()

    print("\n== growth")
    model = template.bind(pack)
    print(f"  {model.describe()}")
    solution = model.growth_rate()
    print(f"  objective {solution.objective_value:.4f}  "
          f"({len(solution.active_reactions())} active reactions)")
    print(f"  {solution.audit.qualify()}")
    report["growth"] = solution.as_dict()

    print("\n== gene essentiality")
    result = essentiality.screen(pack)
    summary = result.as_dict()
    print(f"  {summary['n_genes']} genes, {summary['n_scored']} scored")
    print(f"  predicted essential: {summary['n_predicted_essential']}")
    print(f"  confusion: {summary['confusion']}   accuracy {summary['accuracy']:.2f}")
    for note in summary["diagnosis"]:
        print(f"  - {note}")
    print(f"  evidence profile: {summary['evidence_profile']}")
    print(f"  calls resting on estimated-or-weaker parameters: "
          f"{summary['n_weakly_supported']}")
    report["essentiality"] = summary

    print("\n== retrofit: same template, different pack")
    variant = anaerobic_variant(pack)
    variant_model = template.bind(variant)
    print(f"  {variant_model.describe()}")
    variant_solution = variant_model.growth_rate()
    print(f"  objective {variant_solution.objective_value:.4f} "
          f"(aerobic was {solution.objective_value:.4f})")
    if variant_solution.growing():
        variant_result = essentiality.screen(variant)
        vs = variant_result.as_dict()
        print(f"  essentiality: {vs['n_predicted_essential']} essential "
              f"(aerobic: {summary['n_predicted_essential']})")
        moved = {
            call.gene
            for call in variant_result.calls
            if call.predicted_essential
        } ^ {
            call.gene for call in result.calls if call.predicted_essential
        }
        print(f"  genes whose essentiality changed with the pack: {sorted(moved)}")
        report["retrofit"] = {
            "pack": variant.as_dict(),
            "growth": variant_solution.as_dict(),
            "essentiality": vs,
            "essentiality_changed": sorted(moved),
        }
    else:
        print("  no growth without oxygen in this reduced network")
        report["retrofit"] = {
            "pack": variant.as_dict(),
            "growth": variant_solution.as_dict(),
        }

    path = OUTPUT_DIR / "whole_cell_v0.json"
    path.write_text(json.dumps(report, indent=2, default=str))
    print(f"\nwrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
