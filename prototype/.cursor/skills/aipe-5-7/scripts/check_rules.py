"""Read only the listed sources. Report literal evidence, never decide policy."""
import argparse
from bisect import bisect_right
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import unicodedata


def compact(value):
    return "".join(unicodedata.normalize("NFKC", value).split()).casefold()


def require(ok, message):
    if not ok:
        raise ValueError(message)


@dataclass
class Source:
    text: str
    offsets: list
    labels: list

    def matches(self, phrase):
        needle = compact(phrase)
        pos = self.text.find(needle)
        while pos >= 0:
            start = self.labels[bisect_right(self.offsets, pos) - 1]
            end = self.labels[bisect_right(self.offsets, pos + len(needle) - 1) - 1]
            yield start if start == end else f"{start}-{end}"
            pos = self.text.find(needle, pos + len(needle))


def cell_text(path):
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ValueError("XLSX requires openpyxl in the selected Python environment") from exc
    book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        for sheet in book.worksheets:
            sheet.reset_dimensions()
            for row in sheet.iter_rows():
                for cell in row:
                    if cell.value is not None:
                        yield f"{sheet.title}!{cell.coordinate}", str(cell.value)
    finally:
        book.close()


def read_source(root, name):
    require(isinstance(name, str) and name.strip() and not Path(name).is_absolute(),
            "Expected relative file path")
    path = (root / name).resolve()
    require(root in path.parents and path.is_file(), f"Missing or out-of-root file: {name}")
    require(path.stat().st_size <= 32_000_000, f"Review large file separately: {name}")
    excel = path.suffix.lower() == ".xlsx"
    require(excel or path.suffix.lower() in {".md", ".txt", ".csv", ".tsv"},
            f"Unsupported type: {name}")
    if excel:
        parts = cell_text(path)
    else:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        parts = ((f"L{n}", line) for n, line in enumerate(lines, 1))
    texts, offsets, labels = [], [], []
    size = 0
    for label, part in parts:
        part = compact(part)
        if not part:
            continue
        # Do not allow a match to straddle two unrelated spreadsheet cells.
        if excel:
            part += "\0"
        texts.append(part)
        labels.append(label)
        offsets.append(size)
        size += len(part)
    require(size > 0, f"Empty source: {name}")
    return Source("".join(texts), offsets, labels)


def valid_text(value):
    return isinstance(value, str) and "\0" not in value and bool(compact(value))


def check(root, plan):
    root = Path(root).resolve()
    require(root.is_dir(), "Missing project directory")
    require(isinstance(plan, dict) and set(plan) == {"files", "rules"},
            "Plan requires files and rules")
    files, rules = plan["files"], plan["rules"]
    require(isinstance(files, list) and files and all(valid_text(s) for s in files)
            and len(set(files)) == len(files), "List distinct files")
    require(isinstance(rules, list) and rules, "No rules supplied")
    sources = {name: read_source(root, name) for name in files}
    rows, seen = [], set()
    for rule in rules:
        require(isinstance(rule, dict) and set(rule) == {"id", "current", "old"},
                "Each rule requires id, current and old")
        rid, expected, old = rule["id"], rule["current"], rule["old"]
        require(valid_text(rid) and rid not in seen, "Invalid or duplicate rule ID")
        seen.add(rid)
        require(isinstance(expected, list) and expected, f"{rid}: no current expectations")
        require(isinstance(old, list) and old and all(valid_text(x) for x in old),
                f"{rid}: list at least one old wording to check")
        for idx, item in enumerate(expected, 1):
            require(isinstance(item, dict) and {"file", "text"} <= set(item)
                    <= {"file", "text", "at"} and valid_text(item["file"])
                    and item["file"] in sources and valid_text(item["text"])
                    and ("at" not in item or valid_text(item["at"])),
                    f"{rid}: invalid current item {idx}")
            path = item["file"]
            hits = [loc for loc in sources[path].matches(item["text"])
                    if "at" not in item or loc == item["at"]]
            rows.append(dict(id=rid, kind="current_found" if hits else "current_missing",
                             index=idx, file=path, locations=hits))
        for idx, phrase in enumerate(old, 1):
            for path, source in sources.items():
                hits = list(dict.fromkeys(source.matches(phrase)))
                if hits:
                    rows.append(dict(id=rid, kind="review_old", index=idx,
                                     file=path, locations=hits))
    needs_review = any(row["kind"] != "current_found" for row in rows)
    return {"status": "review" if needs_review else "no_literal_gap",
            "files_scanned": files, "rules_checked": len(seen), "evidence": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", help="JSON check plan or - for stdin")
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    try:
        raw = sys.stdin.read() if args.plan == "-" else Path(args.plan).read_text(encoding="utf-8-sig")
        result = check(args.root, json.loads(raw))
    except Exception as exc:
        print(f"Check incomplete: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["status"] == "review" else 0


if __name__ == "__main__":
    sys.exit(main())
