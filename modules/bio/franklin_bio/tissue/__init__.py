"""Tissue-scale bioelectric cartoon. Not perfusion, not a whole-cell model."""

from .bioelectric import (
    BioelectricTrace,
    example_tissue_specs,
    simulate_bioelectric,
)
from .sheet import TissueError

__all__ = [
    "BioelectricTrace",
    "TissueError",
    "example_tissue_specs",
    "simulate_bioelectric",
]
