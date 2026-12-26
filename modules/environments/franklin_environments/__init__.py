# SPDX-License-Identifier: Apache-2.0
"""Franklin Environments: living digital twins of real places.

A place is one small file: its rooms in metres, the parts that make it work, and
what feeds what. From it this module draws the place, says what stops when a part
stops, solves the air and wiring with Franklin Classical, and writes a scene for a
robot simulator. Franklin Core does not import this package.
"""

from .place import Place, load, save
from .report import report

__all__ = ["Place", "load", "report", "save"]
__version__ = "0.1.0"
