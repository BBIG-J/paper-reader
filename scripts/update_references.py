#!/usr/bin/env python3
"""Maintain Paper-Reader references, changelog, and version.

The reviewable source of truth for reference additions is
``references/updates.json``.  This script appends an entry to it, regenerates
``references/updates.md`` and the auto-maintained tail of the target reference,
then bumps the patch version and writes ``VERSION``, the SKILL frontmatter and
``CHANGELOG.md`` together.

Exit codes: 0 = success or duplicate no-op, 1 = validation/check failure.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
REFS = ROOT / "references"
LEDGER = REFS / "updates.json"
INDEX = REFS / "updates.md"
VERSION_FILE = ROOT / "VERSION"
CHANGELOG = ROOT / "CHANGELOG.md"
SKILL_MD = ROOT / "SKILL.md"

START = "<!-- PR-REFS:START -->"
END = "<!-- PR-REFS:END -->"
SECTION_TITLE = "补充更新（自动维护）"
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
ENTRY_FIELDS = ("id", "date", "target", "title", "symptom", "cause", "fix",
                "evidence", "tags", "version")
INPUT_FIELDS = ("target", "title", "symptom", "cause", "fix", "evidence",
                "tags", "date")
REQUIRED = ("title", "symptom", "cause", "fix", "evidence")


class MaintError(Exception):
    pass


def read_lf(path: Path) -> str:
    """Read UTF-8 text and normalize CRLF to LF for editing."""
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def write_lf(path: Path, text: str) -> None:
    """Write LF text atomically, preserving CRLF if the existing file uses it."""
    old = path.read_bytes() if path.exists() else b""
    newline = "\r\n" if b"\r\n" in old else "\n"
    data = text.replace("\r\n", "\n")
    if newline == "\r\n":
        data = data.replace("\n", "\r\n")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data.encode("utf-8"))
    os.replace(tmp, path)


def one_line(value: object) -> str:
    return " ".join(str(value).replace("\r", " ").replace("\n", " ").split())


def parse_date(value: str) -> str:
    try:
        return date.fromisoformat(str(value)).isoformat()
    except (TypeError, ValueError) as exc:
        raise MaintError(f"日期必须是 YYYY-MM-DD：{value!r}") from exc


def normalize_tags(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = value.split(",")
    elif isinstance(value, (list, tuple)):
        parts = value
    else:
        raise MaintError("tags 必须是逗号分隔字符串或字符串数组")
    tags: list[str] = []
    for item in parts:
        tag = one_line(item)
        if tag and tag not in tags:
            tags.append(tag)
    return tags


def normalize_entry(raw: dict, *, existing: bool = False) -> dict:
    if not isinstance(raw, dict):
        raise MaintError("条目必须是 JSON 对象")
    unknown = sorted(set(raw) - set(ENTRY_FIELDS if existing else INPUT_FIELDS))
    if unknown:
        raise MaintError("未知字段：" + ", ".join(unknown))
    out = {k: raw.get(k) for k in (ENTRY_FIELDS if existing else INPUT_FIELDS)}
    for key in ("target", "title", "symptom", "cause", "fix", "evidence"):
        if out.get(key) is None or not one_line(out[key]):
            raise MaintError(f"缺少必填字段：{key}")
        out[key] = one_line(out[key])
    for key in ("title", "symptom", "cause", "fix", "evidence"):
        if "<!-- PR-REFS:" in out[key]:
            raise MaintError(f"{key} 不能包含自动维护标记")
    target = out["target"]
    if not target.endswith(".md"):
        target += ".md"
    if "/" in target or "\\" in target or target in (".md", "updates.md"):
        raise MaintError("target 必须是 references/ 下的 .md 文件（不能是 updates.md）")
    path = REFS / target
    if not path.is_file():
        raise MaintError(f"目标文档不存在：references/{target}")
    out["target"] = target
    out["date"] = parse_date(out.get("date") or date.today().isoformat())
    out["tags"] = normalize_tags(out.get("tags"))
    if existing:
        if not re.fullmatch(r"ref-[0-9a-f]{12}", str(out.get("id", ""))):
            raise MaintError(f"非法条目 id：{out.get('id')!r}")
        if not SEMVER.fullmatch(str(out.get("version", ""))):
            raise MaintError(f"非法条目版本：{out.get('version')!r}")
    return out


def entry_id(entry: dict) -> str:
    material = "\n".join(one_line(entry[k]) for k in
                         ("title", "symptom", "cause", "fix"))
    return "ref-" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]


def load_ledger() -> dict:
    if not LEDGER.exists():
        raise MaintError(f"缺少 {LEDGER}")
    try:
        data = json.loads(read_lf(LEDGER))
    except json.JSONDecodeError as exc:
        raise MaintError(f"updates.json 不是合法 JSON：{exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise MaintError("updates.json 必须是 schema=1 的对象")
    if not isinstance(data.get("entries"), list):
        raise MaintError("updates.json 的 entries 必须是数组")
    seen: set[str] = set()
    for item in data["entries"]:
        entry = normalize_entry(item, existing=True)
        expected = entry_id(entry)
        if entry["id"] != expected:
            raise MaintError(f"条目 id 与内容不符：{entry['id']} != {expected}")
        if entry["id"] in seen:
            raise MaintError(f"重复条目 id：{entry['id']}")
        seen.add(entry["id"])
    return data


def render_entry(entry: dict) -> str:
    tags = " ".join(f"`{tag}`" for tag in entry.get("tags", []))
    return "\n".join([
        f'<a id="{entry["id"]}"></a>',
        "",
        f'### {entry["date"]} · {entry["title"]}',
        "",
        f'- **现象**：{entry["symptom"]}',
        f'- **原因**：{entry["cause"]}',
        f'- **处置**：{entry["fix"]}',
        f'- **证据**：{entry["evidence"]}',
        f'- **标签**：{tags or "—"}',
    ])


def entries_for(entries: list[dict], target: str) -> list[dict]:
    return [entry for entry in entries if entry["target"] == target]


def render_body(entries: list[dict]) -> str:
    intro = (
        f"## {SECTION_TITLE}\n\n"
        "> 本段由 `scripts/update_references.py` 从 `references/updates.json` "
        "生成；请用脚本追加，不要手改本段。\n"
    )
    if not entries:
        return intro
    return intro + "\n" + "\n\n".join(render_entry(e) for e in entries) + "\n"


def markers(text: str) -> tuple[int, int]:
    """Return (start_count, end_count)."""
    return text.count(START), text.count(END)


def extract_body(text: str) -> str:
    counts = markers(text)
    if counts != (1, 1):
        raise MaintError(f"自动维护标记不成对：START={counts[0]} END={counts[1]}")
    start = text.index(START) + len(START)
    end = text.index(END, start)
    return text[start:end].strip("\n")


def apply_target(text: str, entries: list[dict]) -> str:
    """Upsert or remove the auto-maintained section; preserve everything else."""
    counts = markers(text)
    if counts not in ((0, 0), (1, 1)):
        raise MaintError(f"自动维护标记不成对：START={counts[0]} END={counts[1]}")
    has_section = counts == (1, 1)
    if not entries:
        if not has_section:
            return text
        start = text.index(START)
        end = text.index(END, start) + len(END)
        before = text[:start].rstrip("\n")
        after = text[end:].lstrip("\n")
        return (before + ("\n\n" + after if after else "")).rstrip() + "\n"
    body = render_body(entries).strip("\n")
    if has_section:
        start = text.index(START)
        end = text.index(END, start) + len(END)
        return text[:start] + START + "\n" + body + "\n" + END + text[end:]
    base = text.rstrip("\n")
    return base + "\n\n---\n\n" + START + "\n" + body + "\n" + END + "\n"


def cell(value: object) -> str:
    return one_line(value).replace("|", "\\|")


def render_index(entries: list[dict]) -> str:
    lines = [
        "# References 更新索引",
        "",
        "> 本文件由 `scripts/update_references.py` 从 `references/updates.json` 自动生成，"
        "请勿手改。完整条目见各目标文档的「补充更新（自动维护）」区。",
        "",
        "| 日期 | 目标 | 标题 | 标签 | 证据 |",
        "|---|---|---|---|---|",
    ]
    if not entries:
        lines.append("| — | — | 暂无自动追加条目 | — | — |")
    for entry in reversed(entries):
        target = entry["target"]
        tags = " ".join(f"`{tag}`" for tag in entry.get("tags", [])) or "—"
        link = f"[{target}]({target}#{entry['id']})"
        lines.append(
            f'| {entry["date"]} | {link} | {cell(entry["title"])} | {tags} | '
            f'{cell(entry["evidence"])} |'
        )
    return "\n".join(lines) + "\n"


def write_generated(entries: list[dict]) -> list[str]:
    changed: list[str] = []
    targets = sorted({e["target"] for e in entries})
    for path in sorted(REFS.glob("*.md")):
        if path.name == INDEX.name:
            continue
        text = read_lf(path)
        entries_here = entries_for(entries, path.name)
        if entries_here or markers(text) == (1, 1):
            new = apply_target(text, entries_here)
            if new != text:
                write_lf(path, new)
                changed.append(f"references/{path.name}")
    new_index = render_index(entries)
    if not INDEX.exists() or read_lf(INDEX) != new_index:
        write_lf(INDEX, new_index)
        changed.append("references/updates.md")
    return changed


def current_version() -> str:
    if not VERSION_FILE.is_file():
        raise MaintError("缺少 VERSION")
    version = read_lf(VERSION_FILE).strip()
    if not SEMVER.fullmatch(version):
        raise MaintError(f"VERSION 不是语义化版本：{version!r}")
    return version


def bump_version(version: str, kind: str) -> str:
    major, minor, patch = (int(x) for x in version.split("."))
    if kind == "major":
        major, minor, patch = major + 1, 0, 0
    elif kind == "minor":
        minor, patch = minor + 1, 0
    elif kind == "patch":
        patch += 1
    else:
        raise MaintError(f"未知版本级别：{kind!r}")
    return f"{major}.{minor}.{patch}"


def skill_frontmatter(text: str) -> str:
    if not text.startswith("---\n"):
        raise MaintError("SKILL.md 缺少 frontmatter")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise MaintError("SKILL.md frontmatter 未闭合")
    return text[:end]


def read_skill_version() -> str:
    front = skill_frontmatter(read_lf(SKILL_MD))
    m = re.search(r"^metadata:\s*\n((?:[ \t]+.*\n?)*)", front, re.M)
    if m:
        v = re.search(r"^\s+version:\s*(\S+)\s*$", m.group(1), re.M)
        if v:
            return v.group(1).strip()
    v = re.search(r"^version:\s*(\S+)\s*$", front, re.M)
    if v:
        return v.group(1).strip()
    return ""


def update_skill_version(text: str, version: str) -> str:
    front = skill_frontmatter(text)
    lines = front.split("\n")
    out: list[str] = []
    i = 0
    metadata_seen = False
    while i < len(lines):
        line = lines[i]
        if re.match(r"^metadata:\s*$", line):
            metadata_seen = True
            out.append("metadata:")
            i += 1
            inserted = False
            while i < len(lines) and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
                if re.match(r"^[ \t]+version:\s*", lines[i]):
                    out.append("  version: " + version)
                    inserted = True
                else:
                    out.append(lines[i])
                i += 1
            if not inserted:
                out.append("  version: " + version)
            continue
        out.append(line)
        i += 1
    if not metadata_seen:
        out.extend(["metadata:", "  version: " + version])
    new_front = "\n".join(out)
    return new_front + text[len(front):]


def update_changelog(text: str, version: str, entry_date: str, entry: dict) -> str:
    header = "# Changelog\n\n"
    if not text.strip():
        text = header
    block = (
        f"## [{version}] - {entry_date}\n\n"
        "### Added\n\n"
        f"- `references/{entry['target']}`：{entry['title']}"
        f"（标签：{', '.join(entry.get('tags', [])) or '—'}；"
        f"条目 `{entry['id']}`）\n\n"
    )
    match = re.search(r"^## \[", text, re.M)
    if match:
        return text[:match.start()] + block + text[match.start():]
    return text.rstrip() + "\n\n" + block.rstrip() + "\n"


def changelog_versions(text: str) -> list[str]:
    return re.findall(r"^## \[([^\]]+)\]", text, re.M)


def do_add(args: argparse.Namespace) -> int:
    data: dict = {}
    if args.from_json:
        try:
            data = json.loads(Path(args.from_json).read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MaintError(f"无法读取 --from-json：{exc}") from exc
        if not isinstance(data, dict):
            raise MaintError("--from-json 必须是 JSON 对象")
    for key in INPUT_FIELDS:
        value = getattr(args, key, None)
        if value is not None:
            data[key] = value
    if "target" not in data:
        data["target"] = "case-library"
    entry = normalize_entry(data)
    entry["id"] = entry_id(entry)
    version = current_version()
    if read_skill_version() != version:
        raise MaintError(
            f"SKILL.md 版本（{read_skill_version() or '未设置'}）与 VERSION（{version}）不一致"
        )
    ledger = load_ledger()
    entries = ledger["entries"]
    existing = next((e for e in entries if e["id"] == entry["id"]), None)
    if existing:
        print(f"已存在相同条目 {entry['id']}，未做修改。")
        return 0
    new_version = bump_version(version, args.bump)
    entry["version"] = new_version
    entry_for_check = normalize_entry(dict(entry), existing=True)
    if entry_for_check["id"] != entry["id"]:
        raise MaintError("条目规范化后 id 发生变化")
    if args.dry_run:
        print(f"[dry-run] version {version} -> {new_version}")
        print(f"[dry-run] id={entry['id']} target=references/{entry['target']}")
        print(f"[dry-run] title={entry['title']}")
        return 0
    entries.append(entry)
    ledger_text = json.dumps(ledger, ensure_ascii=False, indent=2) + "\n"
    write_lf(LEDGER, ledger_text)
    changed = write_generated(entries)
    write_lf(VERSION_FILE, new_version + "\n")
    write_lf(SKILL_MD, update_skill_version(read_lf(SKILL_MD), new_version))
    write_lf(
        CHANGELOG,
        update_changelog(read_lf(CHANGELOG) if CHANGELOG.exists() else "", new_version,
                         entry["date"], entry),
    )
    print(f"已追加 {entry['id']} → references/{entry['target']}")
    print(f"版本：{version} → {new_version}")
    print("已更新：references/updates.json, references/updates.md, "
          "references/" + entry["target"] + ", CHANGELOG.md, VERSION, SKILL.md")
    print("请运行 scripts/update_references.py check 复核。")
    if changed:
        print("内容变更：" + ", ".join(changed))
    return 0


def do_rebuild(_args: argparse.Namespace) -> int:
    ledger = load_ledger()
    changed = write_generated(ledger["entries"])
    print("rebuilt: " + (", ".join(changed) if changed else "no changes"))
    return 0


def do_check(_args: argparse.Namespace) -> int:
    errors: list[str] = []
    version = current_version()
    skill_version = read_skill_version()
    if skill_version != version:
        errors.append(f"VERSION/SKILL.md 版本不一致：{version} / {skill_version or '未设置'}")
    if not CHANGELOG.exists():
        errors.append("缺少 CHANGELOG.md")
    else:
        versions = changelog_versions(read_lf(CHANGELOG))
        if version not in versions:
            errors.append(f"CHANGELOG.md 缺少当前版本 [{version}]")
        elif versions[0] != version:
            errors.append(f"CHANGELOG.md 最新版本是 [{versions[0]}]，不是 [{version}]")
    ledger = load_ledger()
    entries = ledger["entries"]
    for path in sorted(REFS.glob("*.md")):
        text = read_lf(path)
        if path.name != INDEX.name:
            if markers(text) not in ((0, 0), (1, 1)):
                errors.append(f"{path.name} 的自动维护标记不成对")
            elif markers(text) == (1, 1) and not entries_for(entries, path.name):
                errors.append(
                    f"{path.name} 有自动维护区，但 updates.json 中没有对应条目；"
                    "请运行 rebuild 清理"
                )
    for target in sorted({e["target"] for e in entries}):
        path = REFS / target
        try:
            body = extract_body(read_lf(path))
        except MaintError as exc:
            errors.append(f"{target}：{exc}")
            continue
        wanted = render_body(entries_for(entries, target)).strip("\n")
        if body != wanted:
            errors.append(f"references/{target} 的自动维护区与 updates.json 不一致")
    if not INDEX.exists():
        errors.append("缺少 references/updates.md")
    elif read_lf(INDEX) != render_index(entries):
        errors.append("references/updates.md 与 updates.json 不一致")
    if errors:
        print("CHECK FAIL", file=sys.stderr)
        for error in errors:
            print(" - " + error, file=sys.stderr)
        return 1
    print(f"CHECK PASS  version={version}  entries={len(entries)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="维护 Paper-Reader references 更新、changelog 和版本号")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", help="追加一条已验证的通用经验")
    add.add_argument("--from-json", help="一次传入 JSON 对象；字段名见维护文档")
    add.add_argument("--target", help="references 下的目标文档，默认 case-library")
    add.add_argument("--title", help="条目标题")
    add.add_argument("--symptom", help="问题/现象")
    add.add_argument("--cause", help="根因")
    add.add_argument("--fix", help="处置方法")
    add.add_argument("--evidence", help="原文/实测/任务日期等证据")
    add.add_argument("--tags", help="逗号分隔标签")
    add.add_argument("--date", help="YYYY-MM-DD，默认今天")
    add.add_argument("--bump", choices=("patch", "minor", "major"), default="patch",
                     help="版本级别，默认 patch")
    add.add_argument("--dry-run", action="store_true", help="只预览，不写文件")
    add.set_defaults(func=do_add)
    rebuild = sub.add_parser("rebuild", help="从 updates.json 重建索引与各目标自动维护区")
    rebuild.set_defaults(func=do_rebuild)
    check = sub.add_parser("check", help="校验版本、changelog、索引和生成区一致性")
    check.set_defaults(func=do_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        return args.func(args)
    except MaintError as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
