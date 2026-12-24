from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.governance.runtime_evidence import _RuntimeEvidenceSourceSpec
from tests.m2.r7_fixtures import candidate as candidate_fixture, q2_inputs


def candidate(
    *,
    candidate_id: str = "R7_CORRECTIVE_04_CANDIDATE_A",
    version: int = 1,
    maturity: str = "FORMING",
) -> dict:
    value = deepcopy(candidate_fixture(maturity))
    value["candidate_id"] = candidate_id
    value["candidate_version"] = version
    value.pop("candidate_hash", None)
    value["candidate_hash"] = canonical_hash(value)
    return value


def write_bundle(root: Path, subject: dict, execution_id: str) -> tuple[_RuntimeEvidenceSourceSpec, Path]:
    bundle = root / execution_id
    repository = bundle / "candidate-repository"
    candidate_path = repository / subject["candidate_id"] / "versions" / f"{subject['candidate_version']:08d}" / "candidate.json"
    candidate_path.parent.mkdir(parents=True)
    projection, r5, _prototype, _reconciliation, _attention, context = q2_inputs(subject)
    r6 = context.r6_composition
    decisions = {
        "accepted_decisions": [
            {
                "decision_item_id": item["ref_id"],
                "decision_semantic_hash": item["sha256"],
            }
            for item in subject["decisions"]
        ]
    }
    sources = {
        "candidate": candidate_path,
        "decisions": bundle / "accepted-decisions.json",
        "r5": bundle / "r5.json",
        "r6": bundle / "r6.json",
    }
    values = {
        "candidate": subject,
        "decisions": decisions,
        "r5": r5,
        "r6": r6,
    }
    for name, path in sources.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(values[name], ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    spec = _RuntimeEvidenceSourceSpec(
        execution_id=execution_id,
        candidate_repository_root=repository,
        sources=sources,
    )
    spec_path = bundle / "activation-spec.json"
    spec_path.write_text(
        json.dumps(
            {
                "execution_id": execution_id,
                "lifecycle": "ACTIVE",
                "candidate_repository_root": str(repository),
                "sources": {name: str(path) for name, path in sources.items()},
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        ) + "\n",
        encoding="utf-8",
    )
    return spec, spec_path
