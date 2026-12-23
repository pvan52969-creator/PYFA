"""Read-only structural hints for a single AIPE 5.6 HANDOFF.md, never an approval."""
import argparse
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

CATEGORIES = ("PRD", "业务模型", "Demo", "SRS", "业务验收", "本交接单")
HEADING = re.compile(r"^##[ \t]+(\d+)[.、．][ \t]*(\S.*)$", re.M)
VERSION = re.compile(r"^(?:[-*][ \t]+)?产品版本[ \t]*[：:][ \t]*(\S.*)$", re.M)
LINK = re.compile(r"\[[^\]\n]*\]\((<[^>\n]+>|[^)\n]+)\)")
STATUS = re.compile(r"^(满足|缺口|不适用)(?:[\s，,。:：；;、（(—-]+)(\S.*)$")
UNKNOWN = {"待核实", "未知", "待定", "未提供", "待确认", "TBD", "-", "?"}


def resolve_local(root, parent, target):
    """Return a local regular file inside the selected root or fail closed."""
    raw = target.strip().strip("<>")
    parsed = urlsplit(raw)
    if parsed.netloc or parsed.scheme or parsed.query:
        raise ValueError("外部链接或带查询参数的链接需单独复核")
    name = unquote(parsed.path, errors="strict")
    if Path(name).is_absolute() or "\\" in name or "\0" in name:
        raise ValueError("请使用项目内的相对路径")
    if not name and parsed.fragment:
        return None
    if not name:
        raise ValueError("空文件路径")
    path = (parent / name).resolve()
    if root not in path.parents:
        raise ValueError("文件超出指定根目录")
    if not path.is_file():
        raise ValueError("文件缺失或无法读取")
    return path


def inspect_handoff(file, root, expected=None):
    """Return findings and declared scope. Gaps may be correctly documented."""
    root = Path(root).resolve(strict=True)
    file = Path(file).resolve(strict=True)
    if not root.is_dir() or root not in file.parents or not file.is_file():
        raise ValueError("交接单须为指定根目录内的文件")
    source = file.read_text(encoding="utf-8-sig")
    body = re.sub(r"<!--.*?-->", "", source, flags=re.S)
    body = re.sub(r"^(```|~~~)[^\n]*\n.*?^\1[ \t]*$", "", body, flags=re.M | re.S)
    text = body.replace("**", "").replace("`", "")
    issues = []
    sections = {}
    headings = list(HEADING.finditer(text))
    if [m[1] for m in headings] != list("12345678"):
        issues.append("需依次保留 1 至 8 节，不可重复")
    for index, heading in enumerate(headings):
        end = headings[index+1].start() if index+1 < len(headings) else len(text)
        content = text[heading.end():end].strip()
        sections[heading[1]] = content
        if not content or re.search(r"【[^】\n]*】|\{\{.+?\}\}", content):
            issues.append(f"第 {heading[1]} 节为空或含疑似模板占位，请复核")
    versions = VERSION.findall(sections.get("1", ""))
    if len(versions) != 1 or versions[0].strip() in UNKNOWN:
        issues.append("第 1 节需注明唯一的有效产品版本")
    elif expected is not None and versions[0].strip() != expected:
        issues.append(f"产品版本与期望值 {expected} 不匹配")

    items = {}
    for line in sections.get("3", "").splitlines():
        if not line.strip().startswith("|"):
            continue
        parts = [s.strip() for s in re.split(r"(?<!\\)\|", line.strip()[1:].removesuffix("|"))]
        key = parts[0]
        if key not in CATEGORIES:
            continue
        if key in items:
            issues.append(f"{key} 重复")
        items[key] = "待核"
        if len(parts) != 4 or not all(parts):
            issues.append(f"{key} 需填写四列内容")
            continue
        status = STATUS.match(parts[3])
        if not status:
            issues.append(f"{key} 需给出满足、缺口或不适用，并附依据")
            continue
        items[key] = status[1]
        if status[1] == "满足" and not LINK.search(parts[1]) and "本页" not in parts[1]:
            issues.append(f"{key} 标为满足，请提供本页定位或原件链接")
    for key in CATEGORIES:
        if key not in items:
            issues.append(f"第 3 节缺少 {key} 行")
    for match in LINK.finditer(body):
        try:
            resolve_local(root, file.parent, match[1])
        except (OSError, RuntimeError, ValueError) as error:
            line_number = body.count("\n", 0, match.start()) + 1
            issues.append(f"第 {line_number} 行链接待核，{error}")
    if "]()" in body:
        issues.append("存在空链接")
    return issues, items


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handoff", type=Path)
    parser.add_argument("--root", type=Path, required=True, help="Authorized project root")
    parser.add_argument("--expected-version", help="Exact product version, e.g. B7")
    args = parser.parse_args(argv)
    try:
        issues, items = inspect_handoff(args.handoff, args.root, args.expected_version)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"无法检查交接单，{error}", file=sys.stderr)
        return 1
    print("声明范围　" + " / ".join(f"{name} {value}" for name, value in items.items()))
    for issue in issues:
        print("- " + issue)
    print(f"静态待核项 {len(issues)}。仅查本页字段、声明版本与相对文件。请另核锚点、正文、缺口、人的决定及执行证据。")
    return int(bool(issues))


if __name__ == "__main__":
    raise SystemExit(main())
