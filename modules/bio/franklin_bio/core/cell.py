"""The cell template: submodels, their formalisms, and the integration contract.

A whole-cell model is a set of submodels using *different mathematics* —
constraint-based for metabolism, stochastic for low-copy gene expression, ODEs
for signalling, discrete events for replication — advanced over a shared
timestep and reconciled on the state they hold in common. That partition is the
substance of the approach, and it is organism-agnostic.

So the template declares the partition and the contract; the pack supplies the
organism. ``CellModel = CellTemplate + DataPack``, and retrofitting a different
organism swaps the second argument.

Submodels that are not implemented are *declared*, not omitted. A template that
silently contained only metabolism would let a caller believe a growth
prediction accounted for expression burden when it did not. Listing them as
unavailable, with what they would supply, keeps the boundary of the model
visible from inside it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from ..data.pack import DataPack
from .provenance import EvidenceAudit
from .scale import ScaleLayer, normalize_level, standard_scale_registry


@runtime_checkable
class Submodel(Protocol):
    """One component of the cell, in one formalism."""

    name: str
    formalism: str

    def provides(self) -> frozenset[str]: ...

    def requires(self) -> frozenset[str]: ...

    def availability(self) -> tuple[bool, str]: ...


@dataclass(slots=True)
class DeclaredSubmodel:
    """A submodel the template names but does not implement."""

    name: str
    formalism: str
    _provides: frozenset[str]
    _requires: frozenset[str] = frozenset()
    reason: str = "not implemented in v0.1"
    level: str = ScaleLayer.CELL.value

    def provides(self) -> frozenset[str]:
        return self._provides

    def requires(self) -> frozenset[str]:
        return self._requires

    def availability(self) -> tuple[bool, str]:
        return False, self.reason

    def scale_layer(self) -> ScaleLayer:
        return normalize_level(self.level)


@dataclass(slots=True)
class CellTemplate:
    """Organism-agnostic structure: which submodels, and how they compose."""

    name: str
    submodels: list[Any] = field(default_factory=list)
    #: Seconds advanced per integration step. The contract that lets submodels
    #: with different natural timescales be composed at all.
    timestep_s: float = 1.0
    notes: str = ""

    def available(self) -> list[Any]:
        return [item for item in self.submodels if item.availability()[0]]

    def missing(self) -> list[Any]:
        return [item for item in self.submodels if not item.availability()[0]]

    def provides(self) -> frozenset[str]:
        out: frozenset[str] = frozenset()
        for item in self.available():
            out |= item.provides()
        return out

    def unmet(self) -> dict[str, str]:
        """State variables a declared-but-missing submodel would have supplied."""

        out: dict[str, str] = {}
        for item in self.missing():
            for variable in item.provides():
                out[variable] = item.name
        return out

    def bind(self, pack: DataPack) -> "CellModel":
        return CellModel(template=self, pack=pack)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "timestep_s": self.timestep_s,
            "submodels": [
                {
                    "name": item.name,
                    "formalism": item.formalism,
                    "available": item.availability()[0],
                    "reason": item.availability()[1],
                    "provides": sorted(item.provides()),
                    "level": normalize_level(
                        getattr(item, "level", ScaleLayer.CELL)
                    ).value,
                }
                for item in self.submodels
            ],
            "provides": sorted(self.provides()),
            "unmet": self.unmet(),
            "notes": self.notes,
            "scales": standard_scale_registry().as_dict(),
        }


@dataclass(slots=True)
class CellModel:
    """A template bound to one organism's data."""

    template: CellTemplate
    pack: DataPack

    def validate(self) -> list[str]:
        return self.pack.validate()

    def metabolism(self):
        for item in self.template.available():
            if item.name.startswith("metabolism"):
                return item
        raise RuntimeError(
            f"template {self.template.name!r} has no available metabolism submodel"
        )

    def growth_rate(self, *, knockouts: set[str] | None = None):
        return self.metabolism().solve(self.pack, knockouts=knockouts)

    def describe(self) -> str:
        available = len(self.template.available())
        total = len(self.template.submodels)
        return (
            f"{self.template.name} bound to {self.pack.organism} "
            f"({self.pack.model_id}): {available}/{total} submodels available, "
            f"{len(self.pack.reactions)} reactions, "
            f"{len(self.pack.gene_ids())} genes"
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "template": self.template.as_dict(),
            "pack": self.pack.as_dict(),
            "description": self.describe(),
        }


def standard_template(*, genes: list[str] | None = None) -> CellTemplate:
    """The v0.5 template: metabolism and expression, coupled; the rest declared.

    Two formalisms now, which is what makes the composition claim testable
    rather than notional — a linear program and a stochastic process sharing
    state through a fixed point. The remaining declared submodels are the rest
    of the partition, named with the formalism each needs.

    ``genes`` configures expression. Without it the expression submodel reports
    itself unavailable rather than inventing a proteome, and the template falls
    back to metabolism alone with growth as a capacity ceiling.
    """

    from ..submodels.expression import ExpressionSubmodel
    from ..submodels.metabolism import MetabolismSubmodel

    expression = ExpressionSubmodel()
    if genes:
        expression.configure(genes)

    return CellTemplate(
        name="whole-cell-v0.5",
        timestep_s=1.0,
        submodels=[
            MetabolismSubmodel(),
            expression,
            DeclaredSubmodel(
                name="replication:discrete-cell-cycle",
                formalism="discrete_event",
                _provides=frozenset({"replication_state", "division_time"}),
                _requires=frozenset({"growth_rate"}),
                reason="not implemented in v0.1",
            ),
            DeclaredSubmodel(
                name="signalling:ode-network",
                formalism="ode",
                _provides=frozenset({"regulator_activity"}),
                reason="not implemented in v0.1",
            ),
        ],
        notes=(
            "With expression configured, growth is solved as a fixed point "
            "against the ATP cost of maintaining the proteome, so it is a "
            "prediction rather than a ceiling. Regulation is still absent, so "
            "the model cannot represent a cell choosing not to grow as fast as "
            "it could."
        ),
    )


def capabilities(template: CellTemplate | None = None) -> list[dict[str, Any]]:
    """What is wired, in the same spirit as Franklin's adapter registry."""

    rungs = template or standard_template()
    rows = []
    for item in rungs.submodels:
        available, reason = item.availability()
        rows.append(
            {
                "submodel": item.name,
                "formalism": item.formalism,
                "status": "wired" if available else "declared",
                "reason": reason,
                "provides": sorted(item.provides()),
                "level": normalize_level(
                    getattr(item, "level", ScaleLayer.CELL)
                ).value,
                "physical_validation": False,
            }
        )
    return rows
