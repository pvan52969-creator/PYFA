from dataclasses import dataclass
from typing import Any, Dict, Iterable, Tuple

from .language_policy import HumanFacingLanguagePolicy


@dataclass(frozen=True)
class ContextForm:
    title: str
    summary: str
    required_action: str
    fields: Tuple[Dict[str, Any], ...] = ()

    def render(self) -> Dict[str, Any]:
        return {"card_type": "CONTEXT_FORM", "title": self.title, "summary": self.summary,
                "required_action": self.required_action, "fields": list(self.fields), "candidates": [],
                "evidence_refs": []}


@dataclass(frozen=True)
class DecisionCard:
    title: str
    summary: str
    required_action: str
    candidates: Tuple[Dict[str, Any], ...]
    evidence_refs: Tuple[str, ...] = ()

    def render(self) -> Dict[str, Any]:
        return {"card_type": "DECISION_CARD", "title": self.title, "summary": self.summary,
                "required_action": self.required_action, "fields": [], "candidates": list(self.candidates),
                "evidence_refs": list(self.evidence_refs)}


@dataclass(frozen=True)
class AcceptanceCard:
    title: str
    summary: str
    required_action: str
    evidence_refs: Tuple[str, ...] = ()

    def render(self) -> Dict[str, Any]:
        return {"card_type": "ACCEPTANCE_CARD", "title": self.title, "summary": self.summary,
                "required_action": self.required_action, "fields": [], "candidates": [],
                "evidence_refs": list(self.evidence_refs)}


@dataclass(frozen=True)
class ExternalActionCard:
    title: str
    summary: str
    required_action: str
    provider: str
    artifact_expectation: str
    evidence_refs: Tuple[str, ...] = ()

    def render(self) -> Dict[str, Any]:
        return {"card_type": "EXTERNAL_ACTION_CARD", "title": self.title, "summary": self.summary,
                "required_action": self.required_action, "provider": self.provider,
                "artifact_expectation": self.artifact_expectation, "fields": [], "candidates": [],
                "evidence_refs": list(self.evidence_refs)}


@dataclass(frozen=True)
class BlockerCard:
    title: str
    summary: str
    blocker_code: str
    required_action: str = ""

    def render(self) -> Dict[str, Any]:
        return {"card_type": "BLOCKER_CARD", "title": self.title, "summary": self.summary,
                "blocker_code": self.blocker_code, "required_action": self.required_action,
                "fields": [], "candidates": [], "evidence_refs": []}


@dataclass(frozen=True)
class ProgressSummaryCard:
    title: str
    completed: int
    total: int
    current_task: str

    def render(self) -> Dict[str, Any]:
        return {"card_type": "PROGRESS_SUMMARY_CARD", "title": self.title,
                "completed": self.completed, "total": self.total, "current_task": self.current_task,
                "fields": [], "candidates": [], "evidence_refs": []}


def normalize_card(card: Any) -> Dict[str, Any]:
    if hasattr(card, "render"):
        return card.render()
    if not isinstance(card, dict):
        raise TypeError("INVALID_HUMAN_INTERACTION_CARD")
    return dict(card)


def project_decision_card(machine_reason: Dict[str, Any], *, gate: str = "") -> Dict[str, Any]:
    projected = HumanFacingLanguagePolicy().decision_card(machine_reason)
    return {"card_type": "DECISION_CARD", **projected, "gate": gate,
            "fields": [], "candidates": [], "evidence_refs": []}


def project_blocker_card(blocker: Dict[str, Any], *, waiting: bool = False) -> Dict[str, Any]:
    projected = HumanFacingLanguagePolicy().blocker(blocker, waiting=waiting)
    return {"card_type": "BLOCKER_CARD", **projected, "fields": [], "candidates": [], "evidence_refs": []}
