"""Shared V1 progression prerequisite; recovery evidence is never authority."""
import json

from .contracts import canonical_hash
from .human_decision import HumanDecisionRejected
from .transaction_completeness import validated_formal_boundaries


def require_no_unresolved_formal_recovery(runtime, *, applying_evidence=None, issuing_envelope=None):
    """Validate canonical transactions before any forward progression.

    Only the exact evidence currently applied by the serialized Port may finish
    its own EVIDENCE_ISSUED receipt. Q4's nested projection check may also read
    during this Port's exact PROCESSING issuance. A later retry is not recovery.
    """
    boundaries = validated_formal_boundaries(runtime)
    port = runtime.human_decision_port
    current = None
    if applying_evidence is not None:
        if getattr(port, "_applying_evidence", None) is not applying_evidence:
            raise HumanDecisionRejected("HUMAN_DECISION_RECOVERY_REQUIRED")
        current = applying_evidence.descriptor()
    if issuing_envelope is not None and getattr(port, "_issuing", None) is not issuing_envelope:
        raise HumanDecisionRejected("HUMAN_DECISION_RECOVERY_REQUIRED")
    for path in (port.root / "receipts").glob("*.json"):
        receipt = json.loads(path.read_text())
        if receipt.get("status") == "APPLIED":
            continue
        if (issuing_envelope is not None and receipt.get("status") == "PROCESSING"
                and receipt.get("envelope") == issuing_envelope
                and receipt.get("envelope_hash") == canonical_hash(issuing_envelope)):
            continue
        if (current is not None and receipt.get("status") == "EVIDENCE_ISSUED"
                and receipt.get("canonical_human_evidence") == current
                and receipt.get("envelope") == current["human_decision"]
                and receipt.get("envelope_hash") == canonical_hash(current["human_decision"])):
            continue
        raise HumanDecisionRejected("HUMAN_DECISION_RECOVERY_REQUIRED")
    return boundaries
