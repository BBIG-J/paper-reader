# -*- coding: utf-8 -*-
"""自绘 SVG 专项验收，共用 L2 的结构、坐标和文字列表判据。"""

import argparse
import os
from pathlib import Path

from flow_svg_checks import inspect_flow


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", nargs="?", type=Path,
                        help="HTML 路径，也可由 PAPER_READER_HTML 指定")
    parser.add_argument("--steps", type=int, help="与原文逐项核对后的序列节点数")
    args = parser.parse_args(argv)
    default_html = os.environ.get("PAPER_READER_HTML")
    html = args.html or (Path(default_html) if default_html else None)
    if html is None:
        parser.error("须提供 HTML 路径或设置 PAPER_READER_HTML")
    try:
        report = inspect_flow(html.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))

    ok = not report.forbidden_tags
    print(f"SVG 禁用标签：{report.forbidden_tags}")
    for number, (label, passed, detail) in report.checks.items():
        print(f"{number:2} {'PASS' if passed else 'FAIL'} {label}：{detail}")
        ok = ok and passed

    print("\n图形节点清单（逐项核对原文）")
    for index, (kind, title) in enumerate(report.inventory, 1):
        print(f"     {index:2}. [{kind}] {title}")
    print(f"序列长度 {report.sequence}（每组分支卡计 1）")
    if args.steps is not None:
        if report.sequence != args.steps:
            print(f"     ! --steps {args.steps} 与序列长度 {report.sequence} 不符")
            ok = False
        else:
            print(f"     OK 序列长度 == --steps {args.steps}")
    else:
        print("未给 --steps，请人工确认原文序列节点数。")
    print("按原文逐项核对节点、分支、反馈回路及解释列表，确认全部方法步骤已画入 SVG。")
    print(f"\n=== SVG 总判定: {'PASS' if ok else 'NEED FIX'} ===")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
