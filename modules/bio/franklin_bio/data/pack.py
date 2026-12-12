"""Organism data, separable from the model that consumes it.

A DataPack holds everything organism-specific: metabolites, reactions and their
stoichiometry, genes, gene-reaction rules, flux bounds, and the parameters
those bounds came from. The template holds everything else.

The schema is deliberately COBRA/BiGG JSON — the de facto standard that
COBRApy writes and that BiGG distributes. Inventing a new format would mean
every published model needs translating before it can be used, which is exactly
the friction that keeps whole-cell models organism-locked. A model downloaded
from BiGG loads here directly; retrofitting a different organism is
``DataPack.from_cobra_json(other_model)``.

What this adds on top of the standard schema is the evidence layer. COBRA JSON
has no place to record that a flux bound was measured in this organism while
another was borrowed from a relative, so packs may carry an ``evidence`` block
alongside; when it is absent, everything is loaded as ``ASSUMED`` and the audit
says so rather than quietly implying the model is well-founded.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.provenance import Evidence, Parameter


@dataclass(slots=True)
class Reaction:
    """One reaction: stoichiometry, bounds and the genes that enable it."""

    id: str
    name: str = ""
    #: metabolite id -> stoichiometric coefficient (negative = consumed)
    metabolites: dict[str, float] = field(default_factory=dict)
    lower_bound: float = -1000.0
    upper_bound: float = 1000.0
    #: Boolean rule over gene ids, e.g. "b0008 and (b0114 or b0115)".
    gene_reaction_rule: str = ""
    subsystem: str = ""

    def reversible(self) -> bool:
        return self.lower_bound < 0.0 < self.upper_bound

    def genes(self) -> set[str]:
        rule = self.gene_reaction_rule
        if not rule:
            return set()
        tokens = (
            rule.replace("(", " ").replace(")", " ").replace(" and ", " ")
            .replace(" or ", " ").split()
        )
        return {token for token in tokens if token not in {"and", "or"}}

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "metabolites": dict(self.metabolites),
            "lower_bound": self.lower_bound,
            "upper_bound": self.upper_bound,
            "gene_reaction_rule": self.gene_reaction_rule,
            "subsystem": self.subsystem,
        }


@dataclass(slots=True)
class DataPack:
    """Everything organism-specific, in one swappable object."""

    organism: str
    model_id: str
    reactions: list[Reaction] = field(default_factory=list)
    metabolites: dict[str, str] = field(default_factory=dict)   # id -> name
    genes: dict[str, str] = field(default_factory=dict)          # id -> name
    objective: str = ""
    parameters: dict[str, Parameter] = field(default_factory=dict)
    #: Known essentiality for validation, gene id -> True if essential.
    known_essential: dict[str, bool] = field(default_factory=dict)
    notes: str = ""
    source: str = ""

    # -- construction ----------------------------------------------------- #

    @classmethod
    def from_cobra_json(
        cls,
        path: str | Path,
        *,
        organism: str = "",
        evidence_path: str | Path | None = None,
    ) -> "DataPack":
        """Load a COBRA/BiGG JSON model.

        ``evidence_path`` optionally names a sidecar recording where each
        parameter came from. Without it every parameter loads as ``ASSUMED``,
        which is the truthful default: a bare BiGG model tells you the value
        and nothing whatsoever about its pedigree.
        """

        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_cobra_dict(
            payload,
            organism=organism,
            evidence=(
                json.loads(Path(evidence_path).read_text(encoding="utf-8"))
                if evidence_path
                else None
            ),
        )

    @classmethod
    def from_cobra_dict(
        cls,
        payload: dict[str, Any],
        *,
        organism: str = "",
        evidence: dict[str, Any] | None = None,
    ) -> "DataPack":
        reactions = []
        objective = ""
        for entry in payload.get("reactions", []):
            reactions.append(
                Reaction(
                    id=entry["id"],
                    name=entry.get("name", ""),
                    metabolites=dict(entry.get("metabolites", {})),
                    lower_bound=float(entry.get("lower_bound", -1000.0)),
                    upper_bound=float(entry.get("upper_bound", 1000.0)),
                    gene_reaction_rule=entry.get("gene_reaction_rule", ""),
                    subsystem=entry.get("subsystem", ""),
                )
            )
            if float(entry.get("objective_coefficient", 0.0)) != 0.0:
                objective = entry["id"]

        pack = cls(
            organism=organism or payload.get("organism", "unknown"),
            model_id=payload.get("id", "unnamed"),
            reactions=reactions,
            metabolites={
                entry["id"]: entry.get("name", "")
                for entry in payload.get("metabolites", [])
            },
            genes={
                entry["id"]: entry.get("name", "")
                for entry in payload.get("genes", [])
            },
            objective=objective,
            source=str(payload.get("notes", "")) or "COBRA JSON",
        )
        pack._apply_evidence(evidence)
        return pack

    def _apply_evidence(self, evidence: dict[str, Any] | None) -> None:
        """Attach evidence to flux bounds, defaulting to ASSUMED."""

        block = (evidence or {}).get("parameters", {})
        for reaction in self.reactions:
            for side, value in (
                ("lower_bound", reaction.lower_bound),
                ("upper_bound", reaction.upper_bound),
            ):
                key = f"{reaction.id}.{side}"
                record = block.get(key)
                if record:
                    tier = Evidence[record["evidence"]]
                    self.parameters[key] = Parameter(
                        name=key,
                        value=float(record.get("value", value)),
                        unit=record.get("unit", "mmol/gDW/h"),
                        evidence=tier,
                        source_organism=record.get("source_organism", ""),
                        source=record.get("source", ""),
                        sigma=record.get("sigma"),
                    )
                else:
                    self.parameters[key] = Parameter(
                        name=key,
                        value=value,
                        unit="mmol/gDW/h",
                        evidence=Evidence.ASSUMED,
                        source="no evidence recorded in the source model",
                    )
        if evidence and "known_essential" in evidence:
            self.known_essential = dict(evidence["known_essential"])

    # -- access ----------------------------------------------------------- #

    def reaction(self, reaction_id: str) -> Reaction:
        for item in self.reactions:
            if item.id == reaction_id:
                return item
        raise KeyError(f"no reaction {reaction_id!r} in pack {self.model_id!r}")

    def gene_ids(self) -> list[str]:
        found: set[str] = set(self.genes)
        for reaction in self.reactions:
            found |= reaction.genes()
        return sorted(found)

    def metabolite_ids(self) -> list[str]:
        found: set[str] = set(self.metabolites)
        for reaction in self.reactions:
            found |= set(reaction.metabolites)
        return sorted(found)

    def parameters_for(self, reaction_ids: list[str]) -> list[Parameter]:
        """Every parameter the named reactions depend on."""

        out: list[Parameter] = []
        for reaction_id in reaction_ids:
            for side in ("lower_bound", "upper_bound"):
                found = self.parameters.get(f"{reaction_id}.{side}")
                if found:
                    out.append(found)
        return out

    # -- validation ------------------------------------------------------- #

    def validate(self) -> list[str]:
        """Problems worth refusing to simulate."""

        issues: list[str] = []
        # Validate against *declared* metabolites, not against everything that
        # happens to appear in a reaction. The permissive union is right for
        # building the stoichiometry matrix and useless for validation: it
        # makes any typo self-justifying. And a typo is not a harmless one —
        # a misspelled metabolite becomes an orphan appearing in a single
        # reaction, an orphan can never balance at steady state, so the solver
        # pins that reaction's flux to zero and reports a perfectly clean
        # optimum for a model with a silently deleted reaction.
        declared = set(self.metabolites)
        appearances: dict[str, int] = {}
        seen: set[str] = set()
        for reaction in self.reactions:
            if reaction.id in seen:
                issues.append(f"duplicate reaction id {reaction.id!r}")
            seen.add(reaction.id)
            if reaction.lower_bound > reaction.upper_bound:
                issues.append(
                    f"reaction {reaction.id!r} has lower bound above upper bound"
                )
            if not reaction.metabolites:
                issues.append(f"reaction {reaction.id!r} has no metabolites")
            for metabolite in reaction.metabolites:
                appearances[metabolite] = appearances.get(metabolite, 0) + 1
                if declared and metabolite not in declared:
                    issues.append(
                        f"reaction {reaction.id!r} uses undeclared metabolite "
                        f"{metabolite!r} (likely a typo; it will be treated as an "
                        "orphan and silently force this reaction to zero flux)"
                    )
        for metabolite, count in sorted(appearances.items()):
            if count == 1:
                issues.append(
                    f"metabolite {metabolite!r} appears in exactly one reaction, "
                    "so it can never balance and pins that reaction to zero flux"
                )
        if not self.objective:
            issues.append("pack declares no objective reaction")
        elif self.objective not in seen:
            issues.append(f"objective {self.objective!r} is not a reaction")
        return issues

    def evidence_summary(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for parameter in self.parameters.values():
            counts[parameter.evidence.name] = counts.get(parameter.evidence.name, 0) + 1
        return dict(sorted(counts.items()))

    def as_dict(self) -> dict[str, Any]:
        return {
            "organism": self.organism,
            "model_id": self.model_id,
            "n_reactions": len(self.reactions),
            "n_metabolites": len(self.metabolite_ids()),
            "n_genes": len(self.gene_ids()),
            "objective": self.objective,
            "evidence_summary": self.evidence_summary(),
            "n_known_essential": sum(1 for v in self.known_essential.values() if v),
            "n_known_nonessential": sum(
                1 for v in self.known_essential.values() if not v
            ),
            "source": self.source,
            "notes": self.notes,
        }

    def to_cobra_dict(self) -> dict[str, Any]:
        """Write back out in the schema it was read from."""

        return {
            "id": self.model_id,
            "organism": self.organism,
            "metabolites": [
                {"id": key, "name": value} for key, value in sorted(self.metabolites.items())
            ],
            "genes": [
                {"id": key, "name": value} for key, value in sorted(self.genes.items())
            ],
            "reactions": [
                {
                    **reaction.as_dict(),
                    "objective_coefficient": 1.0 if reaction.id == self.objective else 0.0,
                }
                for reaction in self.reactions
            ],
        }
