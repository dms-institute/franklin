"""A local viewer for a bound cell model.

Franklin's design studio renders mechanical assemblies: solids, mates, geometry
in a WebGL viewport. A cell model is not geometry — it is a bipartite graph of
metabolites and reactions carrying flux — so this reuses the studio's *design
language* and serving pattern rather than its viewport, and draws the thing the
data actually is.

What the viewer is for
----------------------
Colouring the network by **evidence tier**. Every other metabolic viewer shows
flux; this one shows where the model is standing on measurements and where it
is standing on assumptions, in the same picture. A pathway that carries most of
the flux and is drawn entirely in the "assumed" colour is the single most useful
thing a modeller can be shown, and it is invisible in a conventional flux map.

Deliberately dependency-free: no plotting library, no external JavaScript, and
no import from ``physical_agent``. Bio stays installable on its own, and the
page has nothing to fetch from a CDN.
"""

from __future__ import annotations

import json
import copy
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from ..analysis.sensitivity import flux_bound_sensitivity
from ..analysis.variability import flux_variability
from ..core.cell import capabilities, standard_template
from ..core.integration import solve_coupled
from ..core.scale import standard_scale_registry
from ..data.pack import DataPack
from ..submodels.expression import ExpressionSubmodel
from ..submodels.metabolism import MetabolismSubmodel
from ..validation import essentiality
from .page import PAGE

DEFAULT_PORT = 8790


@dataclass(slots=True)
class ViewerState:
    """What the server holds between requests."""

    pack: DataPack
    proteome_genes: int = 4400
    knockouts: frozenset[str] = frozenset()

    def working_pack(self) -> DataPack:
        return self.pack


def _network(pack: DataPack, fluxes: dict[str, float]) -> dict[str, Any]:
    """The bipartite graph the page draws.

    Metabolites and reactions are both nodes: a reaction is an object with its
    own evidence, and collapsing it to an edge would leave nowhere to attach
    that. Currency metabolites are marked rather than removed — ATP touches
    almost everything, and letting it pull the whole layout into a hairball is
    the classic failure of a naive metabolic map.
    """

    currency = {
        "atp_c", "adp_c", "pi_c", "nad_c", "nadh_c", "h2o_c", "co2_c",
        "coa_c", "o2_c", "nh4_c",
    }
    metabolite_nodes = [
        {
            "id": key,
            "name": pack.metabolites.get(key, key),
            "kind": "metabolite",
            "currency": key in currency,
        }
        for key in pack.metabolite_ids()
    ]
    reaction_nodes = []
    edges = []
    for reaction in pack.reactions:
        flux = float(fluxes.get(reaction.id, 0.0))
        lower = pack.parameters.get(f"{reaction.id}.lower_bound")
        upper = pack.parameters.get(f"{reaction.id}.upper_bound")

        # Colour by the evidence behind the bound that is actually *binding*,
        # falling back to the weakest when nothing binds.
        #
        # The weakest-of-both rule is right for an audit and wrong as a visual
        # channel: nearly every bound defaults to ASSUMED, so every reaction
        # came out the same colour and the view carried no information. What a
        # modeller needs to see is the pedigree of the constraints shaping the
        # answer — an open bound of 1000 that never binds is not what the
        # result rests on, however badly evidenced it is.
        binding = None
        if abs(flux - reaction.upper_bound) < 1e-6:
            binding = upper
        elif abs(flux - reaction.lower_bound) < 1e-6:
            binding = lower
        candidates = [p for p in (lower, upper) if p is not None]
        weakest = max((p.evidence for p in candidates), default=None)
        best = min((p.evidence for p in candidates), default=None)
        tier = binding.evidence if binding is not None else weakest
        reaction_nodes.append(
            {
                "id": reaction.id,
                "name": reaction.name,
                "kind": "reaction",
                "flux": flux,
                "subsystem": reaction.subsystem,
                # `is not None`, never truthiness. Evidence is ordered
                # strongest-first, so MEASURED_IN_ORGANISM is 0 — and `if tier`
                # on an IntEnum of value zero is False. Written the obvious way,
                # the single best-evidenced reaction in the model rendered as
                # the worst, which is the exact inverse of what this view exists
                # to show and looked entirely plausible on screen.
                "evidence": tier.name if tier is not None else "ASSUMED",
                "binding": binding is not None,
                "weakest_evidence": weakest.name if weakest is not None else "ASSUMED",
                "best_evidence": best.name if best is not None else "ASSUMED",
                "borrowed_from": next(
                    (
                        p.source_organism
                        for p in (lower, upper)
                        if p is not None and p.source_organism
                    ),
                    "",
                ),
                "genes": sorted(reaction.genes()),
                "rule": reaction.gene_reaction_rule,
                "bounds": [reaction.lower_bound, reaction.upper_bound],
            }
        )
        for metabolite, coefficient in reaction.metabolites.items():
            edges.append(
                {
                    "source": metabolite if coefficient < 0 else reaction.id,
                    "target": reaction.id if coefficient < 0 else metabolite,
                    "reaction": reaction.id,
                    "coefficient": coefficient,
                    "flux": flux,
                }
            )
    return {
        "nodes": metabolite_nodes + reaction_nodes,
        "edges": edges,
        "currency": sorted(currency),
    }


class _Handler(BaseHTTPRequestHandler):
    state: ViewerState

    # Quiet: one line per request is noise when the page polls.
    def log_message(self, *args: Any) -> None:  # noqa: A003
        return

    def _send(self, payload: bytes, kind: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, payload: Any, status: int = 200) -> None:
        self._send(
            json.dumps(payload, default=str).encode("utf-8"),
            "application/json",
            status,
        )

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        route = parsed.path
        query = parse_qs(parsed.query)
        state = self.state

        try:
            if route in {"/", "/index.html"}:
                self._send(PAGE.encode("utf-8"), "text/html; charset=utf-8")
                return

            if route == "/api/scales":
                self._json(standard_scale_registry().as_dict())
                return

            if route == "/api/model":
                pack = state.working_pack()
                knockouts = set(query.get("ko", []))
                engine = MetabolismSubmodel()
                solution = engine.solve(pack, knockouts=knockouts or None)
                reference = engine.solve(pack)
                self._json(
                    {
                        "pack": pack.as_dict(),
                        "template": capabilities(standard_template(genes=pack.gene_ids())),
                        "scales": standard_scale_registry().as_dict(),
                        "growth": solution.objective_value,
                        "wild_type_growth": reference.objective_value,
                        "feasible": solution.feasible,
                        "knockouts": sorted(knockouts),
                        "genes": pack.gene_ids(),
                        "audit": solution.audit.as_dict() if solution.audit else None,
                        "network": _network(pack, solution.fluxes),
                        "notes": pack.notes,
                    }
                )
                return

            if route == "/api/essentiality":
                report = essentiality.screen(state.working_pack())
                self._json(report.as_dict())
                return

            if route == "/api/coupled":
                pack = state.working_pack()
                expression = ExpressionSubmodel().configure(
                    pack.gene_ids(), proteome_genes=state.proteome_genes
                )
                self._json(solve_coupled(pack, expression=expression).as_dict())
                return

            if route == "/api/sensitivity":
                pack = state.working_pack()
                engine = MetabolismSubmodel()
                report = flux_bound_sensitivity(
                    pack, lambda p: engine.solve(p, audit=False).objective_value
                )
                self._json(report.as_dict())
                return

            if route == "/api/variability":
                self._json(flux_variability(state.working_pack()).as_dict())
                return

            self._json({"error": f"no route {route}"}, status=404)
        except Exception as exc:  # noqa: BLE001 - surface it in the UI
            # A modelling error is the interesting case here, so it goes to the
            # page rather than only to the console the user is not watching.
            self._json({"error": f"{type(exc).__name__}: {exc}"}, status=500)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        state = self.state

        if parsed.path == "/api/condition":
            # Swapping the pack is the module's central move, so the viewer
            # exposes it as a control rather than requiring a restart.
            payload = copy.deepcopy(state.pack.to_cobra_dict())
            oxygen = float(body.get("oxygen", 1000.0))
            for reaction in payload["reactions"]:
                if reaction["id"] == "EX_o2":
                    reaction["upper_bound"] = oxygen
                if reaction["id"] == "EX_glc":
                    reaction["upper_bound"] = float(body.get("glucose", 10.0))
            variant = DataPack.from_cobra_dict(
                payload,
                organism=state.pack.organism,
                evidence={"known_essential": dict(state.pack.known_essential)},
            )
            variant.model_id = state.pack.model_id
            variant.notes = state.pack.notes
            state.pack = variant
            self._json({"ok": True, "oxygen": oxygen})
            return

        if parsed.path == "/api/proteome":
            state.proteome_genes = int(body.get("genes", 4400))
            self._json({"ok": True, "proteome_genes": state.proteome_genes})
            return

        self._json({"error": f"no route {parsed.path}"}, status=404)


def serve(
    pack: DataPack | None = None,
    *,
    port: int = DEFAULT_PORT,
    host: str = "127.0.0.1",
) -> None:
    """Run the viewer until interrupted."""

    if pack is None:
        from ..data.packs import ecoli_core

        pack = ecoli_core.load()

    handler = type("BioViewerHandler", (_Handler,), {"state": ViewerState(pack=pack)})
    server = ThreadingHTTPServer((host, port), handler)
    print(f"Franklin Bio viewer on http://{host}:{port}  ({pack.organism})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Franklin Bio viewer")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args(argv)
    serve(port=args.port, host=args.host)
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
