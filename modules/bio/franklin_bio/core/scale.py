"""Capability declarations for the Franklin Bio v1.1 interface."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal


class ScaleLayer(str, Enum):
    """Ordered biological scales Franklin Bio may eventually host."""

    SUBCELLULAR = "subcellular"
    CELL = "cell"
    TISSUE = "tissue"
    ORGAN = "organ"
    ORGANISM = "organism"


#: Canonical ladder order for reports and the viewer switcher.
SCALE_ORDER: tuple[ScaleLayer, ...] = (
    ScaleLayer.SUBCELLULAR,
    ScaleLayer.CELL,
    ScaleLayer.TISSUE,
    ScaleLayer.ORGAN,
    ScaleLayer.ORGANISM,
)

#: Older submodel ``level`` strings map onto the ladder.
LEVEL_ALIASES: dict[str, ScaleLayer] = {
    "molecular": ScaleLayer.SUBCELLULAR,
    "network": ScaleLayer.CELL,
    "subcellular": ScaleLayer.SUBCELLULAR,
    "cell": ScaleLayer.CELL,
    "tissue": ScaleLayer.TISSUE,
    "organ": ScaleLayer.ORGAN,
    "organism": ScaleLayer.ORGANISM,
}

ScaleStatus = Literal["wired", "bridge", "declared"]


def normalize_level(level: str | ScaleLayer) -> ScaleLayer:
    """Map a submodel level string (or enum) onto ``ScaleLayer``."""

    if isinstance(level, ScaleLayer):
        return level
    key = str(level).strip().lower()
    if key not in LEVEL_ALIASES:
        known = ", ".join(sorted(LEVEL_ALIASES))
        raise ValueError(f"unknown scale level {level!r}; expected one of: {known}")
    return LEVEL_ALIASES[key]


@dataclass(slots=True)
class DeclaredScale:
    """A scale layer the registry names, with honest availability.

    Same pattern as ``DeclaredSubmodel``: unimplemented layers list what they
    would provide and why they are unavailable, so a caller cannot mistake
    absence for "not needed".
    """

    layer: ScaleLayer
    _provides: frozenset[str]
    reason: str = ""
    status: ScaleStatus = "declared"
    processes: tuple[str, ...] = ()
    notes: str = ""

    def provides(self) -> frozenset[str]:
        return self._provides

    def availability(self) -> tuple[bool, str]:
        if self.status == "declared":
            return False, self.reason or "not implemented"
        return True, self.reason

    @property
    def implemented(self) -> bool:
        return self.status in {"wired", "bridge"}

    def as_dict(self) -> dict[str, Any]:
        available, reason = self.availability()
        return {
            "layer": self.layer.value,
            "status": self.status,
            "available": available,
            "reason": reason,
            "provides": sorted(self._provides),
            "processes": list(self.processes),
            "notes": self.notes,
            "physical_validation": False,
        }


@dataclass(slots=True)
class ScaleRegistry:
    """The multi-scale ladder for one Bio template / session."""

    scales: list[DeclaredScale] = field(default_factory=list)
    notes: str = ""

    def by_layer(self, layer: ScaleLayer | str) -> DeclaredScale | None:
        target = normalize_level(layer)
        for item in self.scales:
            if item.layer is target:
                return item
        return None

    def wired(self) -> list[DeclaredScale]:
        return [item for item in self.scales if item.status == "wired"]

    def bridges(self) -> list[DeclaredScale]:
        return [item for item in self.scales if item.status == "bridge"]

    def missing(self) -> list[DeclaredScale]:
        return [item for item in self.scales if item.status == "declared"]

    def as_dict(self) -> dict[str, Any]:
        return {
            "ladder": [layer.value for layer in SCALE_ORDER],
            "scales": [item.as_dict() for item in self.scales],
            "notes": self.notes,
            # Cell-only packs must never read as multi-scale certificates.
            "multi_scale_validation": False,
            "physical_validation": False,
        }


def standard_scale_registry() -> ScaleRegistry:
    return ScaleRegistry(
        scales=[
            DeclaredScale(
                layer=ScaleLayer.SUBCELLULAR,
                status="bridge",
                _provides=frozenset(
                    {
                        "mrna_counts",
                        "protein_counts",
                        "expression_burden",
                        "atp_demand",
                    }
                ),
                processes=("expression:stochastic-transcription-translation",),
                notes=(
                    "Cross-layer bridge into cell: tau-leaping expression "
                    "supplies ATP demand that metabolism charges. Not a full "
                    "subcellular twin — no organelles, signalling cascades, or "
                    "spatial compartmentation."
                ),
            ),
            DeclaredScale(
                layer=ScaleLayer.CELL,
                status="wired",
                _provides=frozenset(
                    {
                        "growth_rate",
                        "flux_distribution",
                        "expression_burden",
                        "mrna_counts",
                        "protein_counts",
                    }
                ),
                processes=(
                    "metabolism:flux-balance",
                    "expression:stochastic-transcription-translation",
                ),
                notes=(
                    "v1.0 cell template: flux-balance metabolism coupled to "
                    "expression. Growth is a prediction when expression is "
                    "configured; regulation remains absent."
                ),
            ),
            DeclaredScale(
                layer=ScaleLayer.TISSUE,
                _provides=frozenset({"perfusion", "multicell_coupling"}),
                reason="No tissue model is wired into this cell-only release.",
            ),
            DeclaredScale(
                layer=ScaleLayer.ORGAN,
                _provides=frozenset({"organ_mechanics"}),
                reason="No organ model is wired into this release.",
            ),
            DeclaredScale(
                layer=ScaleLayer.ORGANISM,
                status="declared",
                _provides=frozenset(
                    {
                        "systemic_physiology",
                        "behavioural_output",
                    }
                ),
                reason="deferred — organism scale is later than tissue/organ",
            ),
        ],
        notes="The cell-only interface has no multi-scale or physical validation.",
    )


def scale_capabilities(
    registry: ScaleRegistry | None = None,
) -> list[dict[str, Any]]:
    """Flat rows for CLI / viewer, parallel to ``cell.capabilities``."""

    source = registry or standard_scale_registry()
    return [item.as_dict() for item in source.scales]
