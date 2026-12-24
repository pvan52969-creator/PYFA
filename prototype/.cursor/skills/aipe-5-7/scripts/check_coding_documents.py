"""Read-only, scoped Markdown body checks; no product or execution authority.

Checks are caller-supplied review expectations, not a new requirements store.
Only ATX sections and visible prose/tables are inspected; code and comments do
not establish a rendered requirement. No AIPE package or Runtime is imported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Mapping, Sequence


class DocumentCheckError(ValueError):
    """Invalid check input, without echoing document content."""


def _normal(text: str) -> str:
    return " ".join(text.split())


def _visible_lines(text: str) -> list[str]:
    lines = []
    fence = None
    comment = False
    for line in text.splitlines():
        match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence is not None:
            if (match and match[1][0] == fence[0] and
                    len(match[1]) >= fence[1] and not match[2].strip()):
                fence = None
            continue
        if not comment and line.startswith(("    ", "\t")):
            continue
        # Code is skipped before parsing comments: literal HTML in a fence
        # must not consume prose after the closing fence.
        visible = []
        while line:
            marker = "-->" if comment else "<!--"
            position = line.find(marker)
            if position < 0:
                if not comment:
                    visible.append(line)
                break
            if not comment:
                visible.append(line[:position])
            visible.append(" ")
            line = line[position + len(marker):]
            comment = not comment
        line = "".join(visible)
        match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if match:
            fence = (match[1][0], len(match[1]))
            continue
        if line.startswith(("    ", "\t")):
            continue
        lines.append(line)
    return lines


def _sections(text: str) -> list[tuple[str, str]]:
    lines = _visible_lines(text)
    headings = []
    for index, line in enumerate(lines):
        match = re.match(r"^ {0,3}(#{1,6})\s+(.+?)\s*$", line)
        if match:
            title = re.sub(r"\s+#+\s*$", "", match[2])
            headings.append((index, len(match[1]), _normal(title)))
    sections = []
    heading_lines = {index for index, _, _ in headings}
    for position, (start, level, title) in enumerate(headings):
        end = next((index for index, depth, _ in headings[position + 1:]
                    if depth <= level), len(lines))
        body = "\n".join(lines[index] for index in range(start + 1, end)
                         if index not in heading_lines)
        sections.append((title, _normal(body)))
    return sections


def check_documents(prd: str, srs: str,
                    checks: Sequence[Mapping[str, str]]) -> dict[str, Any]:
    """Check exact supplied excerpts inside explicitly named body sections.

    Whitespace is normalized; meaning, source authenticity, contradictory extra
    prose and document-wide completeness still require review by the caller.
    An unresolved check only preserves its supplied wording, never resolves it.
    """
    if not all(isinstance(text, str) for text in (prd, srs)):
        raise DocumentCheckError("DOCUMENT_TEXT_REQUIRED")
    if any(len(text) > 2_000_000 for text in (prd, srs)):
        raise DocumentCheckError("DOCUMENT_TOO_LARGE")
    if not isinstance(checks, (list, tuple)) or len(checks) > 256:
        raise DocumentCheckError("BOUNDED_CHECK_LIST_REQUIRED")
    documents = {"prd": prd, "srs": srs}
    sections = {name: _sections(text) for name, text in documents.items()}
    findings = []
    unresolved = []
    seen = set()
    for check in checks:
        if (not isinstance(check, Mapping) or
                set(check) - {"id", "document", "heading", "text", "kind"} or
                not {"id", "document", "heading", "text"} <= set(check)):
            raise DocumentCheckError("CHECK_FIELDS_INVALID")
        if not all(isinstance(value, str) for value in check.values()):
            raise DocumentCheckError("CHECK_VALUES_MUST_BE_TEXT")
        identity = check["id"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}", identity):
            raise DocumentCheckError("CHECK_ID_INVALID")
        if identity in seen:
            raise DocumentCheckError("CHECK_ID_DUPLICATE")
        seen.add(identity)
        document = check["document"]
        kind = check.get("kind", "content")
        if document not in documents or kind not in {"content", "unresolved"}:
            raise DocumentCheckError("CHECK_TARGET_OR_KIND_INVALID")
        heading, expected = _normal(check["heading"]), _normal(check["text"])
        if not heading or not expected:
            raise DocumentCheckError("CHECK_BODY_EXPECTATION_REQUIRED")
        matches = [body for title, body in sections[document] if title == heading]
        code = None
        if not matches:
            code = "BODY_SECTION_MISSING"
        elif len(matches) != 1:
            code = "BODY_SECTION_AMBIGUOUS"
        elif expected not in matches[0]:
            code = "BODY_TEXT_MISSING_OR_CHANGED"
        if code:
            findings.append({"id": identity, "document": document, "code": code})
        if kind == "unresolved":
            unresolved.append({"id": identity, "preserved": code is None})
    if not checks:
        findings.append({"code": "NO_BODY_EXPECTATIONS"})
    for name, text in documents.items():
        if not _normal(text):
            findings.append({"document": name, "code": "DOCUMENT_EMPTY"})
    return {
        "status": ("NOT_CHECKED" if not checks else
                   "GAPS" if findings else "NO_MECHANICAL_GAPS"),
        "checked_items": len(checks),
        "findings": findings,
        "unresolved_items": unresolved,
        "document_sha256": {name: hashlib.sha256(text.encode("utf-8")).hexdigest()
                            for name, text in documents.items()},
        "limitations": ["CALLER_EXPECTATIONS_NOT_SOURCE_AUTHENTICATION",
                        "EXCERPT_PRESERVATION_NOT_SEMANTIC_COMPLETENESS",
                        "WHITESPACE_NORMALIZED_NOT_LITERAL_OR_BYTE_EQUALITY",
                        "NO_ATTACHMENT_ACCESS_OR_OBJECT_DIGEST_VERIFICATION",
                        "NO_HUMAN_ACCEPTANCE_OR_BUILD_AUTHORIZATION",
                        "ATX_MARKDOWN_PROSE_AND_TABLES_ONLY"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prd", type=Path, required=True)
    parser.add_argument("--srs", type=Path, required=True)
    parser.add_argument("--expectations", type=Path, required=True,
                        help="Temporary JSON list of scoped body checks")
    args = parser.parse_args()
    try:
        checks = json.loads(args.expectations.read_text(encoding="utf-8"))
        result = check_documents(args.prd.read_text(encoding="utf-8"),
                                 args.srs.read_text(encoding="utf-8"), checks)
    except (OSError, UnicodeError, json.JSONDecodeError, DocumentCheckError) as exc:
        code = str(exc) if isinstance(exc, DocumentCheckError) else type(exc).__name__
        print(json.dumps({"status": "INPUT_ERROR", "code": code}))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return {"NO_MECHANICAL_GAPS": 0, "GAPS": 1, "NOT_CHECKED": 2}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
