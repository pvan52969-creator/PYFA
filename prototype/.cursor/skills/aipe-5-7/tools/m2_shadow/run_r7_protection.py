#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from aipe_vnext_m2.packaging.identity import protected_baseline_identity


AIPE_ROOT = Path(__file__).resolve().parents[6]
R7_ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = R7_ROOT / "evidence"

ROOTS = {
    "accepted_r6_workspace": AIPE_ROOT / "vnext-m2/implementation/M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1",
    "accepted_r6_executable": AIPE_ROOT / "vnext-m2/implementation/M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1/skill-tree",
    "accepted_r5": AIPE_ROOT / "vnext-m2/implementation/M2-R5-HUMAN-REVIEW-PROJECTION-v0.1",
    "accepted_r4": AIPE_ROOT / "vnext-m2/implementation/M2-R4-HOLISTIC-PRODUCT-CRITIC-v0.1",
    "accepted_r3": AIPE_ROOT / "vnext-m2/implementation/M2-R3-AUTHORITY-VIEW-INTEGRATION-v0.1",
    "r2_extension": AIPE_ROOT / "vnext-m2/implementation/M2-R2-AUTHORITY-VIEW-EXT-v0.1",
    "r2_guardrail": AIPE_ROOT / "vnext-m2/implementation/M2-R2-GUARDRAIL-v0.1",
    "r1": AIPE_ROOT / "vnext-m2/implementation/M2-R1-CANDIDATE-v0.1",
    "r0": AIPE_ROOT / "vnext-m2/implementation/M2-R0-FOUNDATION-v0.1",
    "r4_1_deferred": AIPE_ROOT / "vnext-m2/implementation/M2-R4.1-CRITIC-GUIDED-REVISION-v0.1",
    "source_current": Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext"),
    "real_canary": Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试"),
}

ACCEPTED = {
    "accepted_r6_workspace": (705, "721b80e4276c5753fabb97e43567f0293665ac08ae3a02c5a8396a1cd189e218"),
    "accepted_r6_executable": (500, "e0f2ba54167640e1ac498961aafd811d9e0470ae0fd2eaea9aebac689f022fb4"),
    "accepted_r5": (499, "4653093f9612f02242dd27375c314231693253be917efc8b8bf025d752f8175b"),
    "accepted_r4": (612, "14a19d40774dbb7426e3735abde7bb40ce0714d411aa39165e0f2a8c49559a40"),
    "accepted_r3": (1225, "3d615c6c73fe8b9cc272d3b55d495b1c865bb7bcf146e164b4dd1f990e14cb12"),
    "r2_extension": (436, "5b6e58e721d36bbbc1085f7cf70abae2d160ba9cdb44c266412734c76be7a9d1"),
    "r2_guardrail": (463, "f0df464fb5fedd0b164d4b41259805419175825d9b37b486f0325157af4e2ee1"),
    "r1": (424, "0d234fad2212567e2b45703e4a81424438e19d78e071fd1b736d3bd55f284a42"),
    "r0": (371, "76c3fc3fc4d3b98bc3a2844ec0398773edaebd76094b1090b59dcf0a6fa6f9cd"),
    "r4_1_deferred": (511, "a4e74e569027685f8688d32ee78551a0115dcd8b97a2938573d0e25679415659"),
    "source_current": (333, "0b88b758d424bfe4e49b2ddbde4b28639eef62386223447c9e0c7c9c6646cd9d"),
    "real_canary": (55045, "c092d8f67aa3ef66064c8c485bfacf33203e1fcb602fedda89f3a6e6205e0918"),
}


def observe() -> dict:
    identities = {}
    for name, root in ROOTS.items():
        identity = protected_baseline_identity(root)
        identities[name] = {
            "path": str(root), "file_count": identity.file_count, "tree_hash": identity.tree_hash,
            "covers_historical_evidence": name in {"accepted_r3", "accepted_r4", "accepted_r5", "accepted_r6_workspace"},
        }
    return identities


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("pre", "post"))
    args = parser.parse_args()
    observed = observe()
    mismatches = []
    for name, (count, digest) in ACCEPTED.items():
        actual = observed[name]
        if (actual["file_count"], actual["tree_hash"]) != (count, digest):
            mismatches.append(name)
    if args.phase == "post":
        pre = json.loads((EVIDENCE / "protection-pre.json").read_text(encoding="utf-8"))
        for name, actual in observed.items():
            before = pre["identities"][name]
            if (actual["file_count"], actual["tree_hash"]) != (before["file_count"], before["tree_hash"]):
                mismatches.append(name)
    payload = {
        "schema_version": "AIPE_M2_R7_PROTECTED_IDENTITY_RESULT_V1",
        "phase": args.phase.upper(),
        "profile": "AIPE_PROTECTED_IDENTITY_PROFILE_V1",
        "status": "PASS" if not mismatches else "INVALIDATED_BY_PROTECTED_ROOT_MUTATION",
        "mismatches": sorted(set(mismatches)),
        "identities": observed,
    }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / f"protection-{args.phase}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({"status": payload["status"], "mismatches": payload["mismatches"]}))
    return 0 if not mismatches else 1


if __name__ == "__main__":
    raise SystemExit(main())
