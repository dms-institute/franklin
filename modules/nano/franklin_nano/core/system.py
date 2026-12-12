"""The NanoSystem: what is in the beaker, on the chip, and around it.

A NanoSystem is deliberately a container of declarations rather than a mesh or
a coordinate list. Levels consume the declarations they understand and ignore
the rest: the particle backend reads species, medium and geometry; the
continuum backend reads geometry, electrodes and transport properties; the
reduced model reads none of it and only wants trajectories. That is what lets
one object address five levels of physics without becoming the union of five
file formats.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any

from .provenance import Quantity


@dataclass(slots=True)
class Species:
    """A chemical or particulate constituent."""

    name: str
    kind: str  # "nanoparticle" | "ion" | "polymer" | "molecule" | "solvent"
    properties: dict[str, Quantity] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "properties": {k: v.as_dict() for k, v in self.properties.items()},
        }


@dataclass(slots=True)
class Medium:
    """The carrier the species live in."""

    name: str
    properties: dict[str, Quantity] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "properties": {k: v.as_dict() for k, v in self.properties.items()},
        }


@dataclass(slots=True)
class Electrode:
    """A contact that can drive or read the medium.

    Electrodes are the entire interface between a material and computation:
    ``drive`` channels carry U, ``sense`` channels carry Y. A system with no
    sense electrode has no observable, and the computational-matter analysis
    says so rather than inventing one.
    """

    name: str
    position_m: tuple[float, float, float]
    role: str  # "drive" | "sense" | "ground"
    area_m2: float = 1.0e-8

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Geometry:
    """The cell the material occupies."""

    extent_m: tuple[float, float, float]
    boundary: str = "periodic_xy_walls_z"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class NanoSystem:
    """A nanoscale or mesoscale system under design."""

    name: str
    geometry: Geometry
    medium: Medium
    species: list[Species] = field(default_factory=list)
    electrodes: list[Electrode] = field(default_factory=list)
    #: Composition as volume fractions keyed by species name.
    concentrations: dict[str, Quantity] = field(default_factory=dict)
    #: Named interaction models the levels may consult, e.g. "dlvo".
    interaction_models: dict[str, str] = field(default_factory=dict)
    conditions: dict[str, Quantity] = field(default_factory=dict)
    fabrication: list[str] = field(default_factory=list)
    notes: str = ""

    def species_named(self, name: str) -> Species:
        for item in self.species:
            if item.name == name:
                return item
        raise KeyError(f"no species {name!r} in {self.name!r}")

    def drive_channels(self) -> list[Electrode]:
        return [e for e in self.electrodes if e.role == "drive"]

    def sense_channels(self) -> list[Electrode]:
        return [e for e in self.electrodes if e.role == "sense"]

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "geometry": self.geometry.as_dict(),
            "medium": self.medium.as_dict(),
            "species": [s.as_dict() for s in self.species],
            "electrodes": [e.as_dict() for e in self.electrodes],
            "concentrations": {
                k: v.as_dict() for k, v in self.concentrations.items()
            },
            "interaction_models": dict(self.interaction_models),
            "conditions": {k: v.as_dict() for k, v in self.conditions.items()},
            "fabrication": list(self.fabrication),
            "notes": self.notes,
        }

    def digest(self) -> str:
        """Content hash of the system as declared.

        Results are cached against this, so two systems that differ only in a
        note share a cache entry and two that differ in a concentration do not.
        """

        blob = json.dumps(self.as_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()
