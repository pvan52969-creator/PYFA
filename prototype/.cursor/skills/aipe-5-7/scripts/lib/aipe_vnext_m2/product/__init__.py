"""R1 Product Candidate transaction boundary."""

from .committer import CandidateCommitter
from .contracts import CandidateMaturity, GuardrailVerdict, create_candidate, create_delta
from .errors import CandidateError
from .store import CandidateRepository
from .lightweight import LightweightProductSession, start_lightweight_product

__all__ = [
    "CandidateCommitter",
    "CandidateError",
    "CandidateMaturity",
    "CandidateRepository",
    "LightweightProductSession",
    "GuardrailVerdict",
    "create_candidate",
    "create_delta",
    "start_lightweight_product",
]
