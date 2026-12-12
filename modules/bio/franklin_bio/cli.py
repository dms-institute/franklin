"""Command line for Franklin Bio.

Verbs match what a user actually does: look at a model, screen it, sweep
conditions, size the cell, render it, produce a report, or serve the viewer.

Every command takes ``--pack`` so a published BiGG model can be dropped in
without touching code, which is the whole point of the template/pack split.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .analysis.sensitivity import flux_bound_sensitivity
from .analysis.variability import flux_variability
from .core.cell import capabilities, standard_template
from .core.integration import solve_coupled
from .core.scale import standard_scale_registry
from .data.pack import DataPack
from .geometry.cell import size_cell
from .geometry.render import render_cutaway_svg, render_svg
from .report import render_html
from .submodels.expression import ExpressionSubmodel
from .submodels.metabolism import MetabolismSubmodel
from .validation import essentiality
from .validation.conditions import run_campaign


def load_pack(path: str | None) -> DataPack:
    if not path:
        from .data.packs import ecoli_core

        return ecoli_core.load()
    return DataPack.from_cobra_json(path)


def _analyse(pack: DataPack, *, proteome_genes: int = 4400) -> dict[str, Any]:
    engine = MetabolismSubmodel()
    solution = engine.solve(pack)
    coupled = solve_coupled(
        pack,
        expression=ExpressionSubmodel().configure(
            pack.gene_ids(), proteome_genes=proteome_genes
        ),
    )
    geometry = size_cell(
        coupled.growth_rate_per_h,
        respiratory_flux_mmol_gdw_h=abs(solution.fluxes.get("OXPHOS", 0.0)),
    )
    return {
        "pack": pack.as_dict(),
        "capabilities": capabilities(standard_template(genes=pack.gene_ids())),
        "growth": solution.as_dict(),
        "coupled": coupled.as_dict(),
        "geometry": geometry.as_dict(),
        "essentiality": essentiality.screen(pack).as_dict(),
        "conditions": run_campaign(pack).as_dict(),
        "sensitivity": flux_bound_sensitivity(
            pack, lambda p: engine.solve(p, audit=False).objective_value
        ).as_dict(),
        "_geometry_object": geometry,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="franklin-bio",
                                     description="Franklin Bio")
    parser.add_argument("--pack", help="COBRA/BiGG JSON model; omit for the bundled pack")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("info", help="pack summary and submodel status")
    sub.add_parser("growth", help="flux balance and the coupled fixed point")
    sub.add_parser("essentiality", help="single-gene knockout screen")
    sub.add_parser("conditions", help="growth across conditions")
    sub.add_parser("variability", help="flux variability at the optimum")
    sub.add_parser("sensitivity", help="evidence-weighted parameter sensitivity")

    render = sub.add_parser("render", help="write cell figures")
    render.add_argument("--out", default="runs/bio", help="output directory")
    render.add_argument("--cutaway", action="store_true", help="half-section view")

    report = sub.add_parser("report", help="write a single HTML report")
    report.add_argument("--out", default="runs/bio/report.html")

    serve = sub.add_parser("serve", help="run the interactive viewer")
    serve.add_argument("--port", type=int, default=8790)

    args = parser.parse_args(argv)
    pack = load_pack(args.pack)

    if args.command == "serve":
        from .viewer.server import serve as run_viewer

        run_viewer(pack, port=args.port)
        return 0

    if args.command == "info":
        print(json.dumps(
            {"pack": pack.as_dict(),
             "capabilities": capabilities(standard_template(genes=pack.gene_ids())),
             "scales": standard_scale_registry().as_dict(),
             "validation": pack.validate() or "clean"},
            indent=2, default=str))
        return 0

    if args.command == "growth":
        engine = MetabolismSubmodel()
        solution = engine.solve(pack)
        coupled = solve_coupled(
            pack,
            expression=ExpressionSubmodel().configure(
                pack.gene_ids(), proteome_genes=4400),
        )
        print(json.dumps({"flux_balance": solution.as_dict(),
                          "coupled": coupled.as_dict()}, indent=2, default=str))
        return 0

    if args.command == "essentiality":
        print(json.dumps(essentiality.screen(pack).as_dict(), indent=2, default=str))
        return 0

    if args.command == "conditions":
        print(json.dumps(run_campaign(pack).as_dict(), indent=2, default=str))
        return 0

    if args.command == "variability":
        print(json.dumps(flux_variability(pack).as_dict(), indent=2, default=str))
        return 0

    if args.command == "sensitivity":
        engine = MetabolismSubmodel()
        print(json.dumps(
            flux_bound_sensitivity(
                pack, lambda p: engine.solve(p, audit=False).objective_value
            ).as_dict(), indent=2, default=str))
        return 0

    result = _analyse(pack)
    geometry = result.pop("_geometry_object")

    if args.command == "render":
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        written = []
        flat = out / "cell.svg"
        flat.write_text(render_svg(geometry, title=pack.organism))
        written.append(flat)
        if args.cutaway:
            cut = out / "cell_cutaway.svg"
            cut.write_text(render_cutaway_svg(geometry, title=pack.organism))
            written.append(cut)
        for path in written:
            print(path)
        return 0

    if args.command == "report":
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_html(result, title=f"Franklin Bio — {pack.organism}"))
        print(out)
        return 0

    parser.error(f"unhandled command {args.command}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
