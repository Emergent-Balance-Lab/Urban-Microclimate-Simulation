"""Small, deterministic urban-microclimate research prototype.

This package uses deliberately simplified transport and surface-budget
equations.  It is not a CFD solver and has not been scientifically validated.
"""

from .config import SimulationConfig
from .model import SimulationResult, UrbanMicroclimateModel

__all__ = ["SimulationConfig", "SimulationResult", "UrbanMicroclimateModel"]
__version__ = "0.5.0"
