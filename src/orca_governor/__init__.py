"""Domain-agnostic governance kernel for multi-agent work."""

from orca_governor.arbiter import arbitrate
from orca_governor.brief import seal, seal_verified, synthesize
from orca_governor.proposal_gate import commit
from orca_governor.router import route
from orca_governor.triage import triage

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "arbitrate",
    "commit",
    "route",
    "seal",
    "seal_verified",
    "synthesize",
    "triage",
]
