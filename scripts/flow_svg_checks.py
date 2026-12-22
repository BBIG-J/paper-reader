"""Shared structure and coordinate checks for the paper's method diagram."""

import math
import re
from dataclasses import dataclass, field

from check_evidence import DOM, Node, classes, text_content
from flow_svg_legend import find_flow_legend, svg_nodes
from flow_list_checks import inspect_method_lists

NUMBER = r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?"
PATH_TOKEN = re.compile(rf"{NUMBER}|[A-Za-z]")
PATH_SIZE = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}
MARKER_REF = re.compile(r"""\s*url\(\s*['"]?#([^\s'")]+)['"]?\s*\)\s*""")
HTML_IN_SVG = {"sub", "sup", "br", "div", "span", "ol", "ul", "li", "dl", "dt", "dd"}


def numbers(value):
    tokens = re.findall(NUMBER, value or "")
    if re.sub(NUMBER, "", value or "").strip(" ,\n\t\r"):
        raise ValueError("无效坐标")
    result = tuple(map(float, tokens))
    if not all(map(math.isfinite, result)):
        raise ValueError("非有限坐标")
    return result


def point(x, y):
    return f"{x:g},{y:g}"


def path_points(data):
    """Resolve path vertices, including relative commands and repeated coordinates."""
    if PATH_TOKEN.sub("", data).strip(" ,\n\t\r"):
        raise ValueError("无效路径坐标")
    tokens = PATH_TOKEN.findall(data)
    x = y = start_x = start_y = 0.0
    command = ""
    i = 0
    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
        kind = command.upper()
        if kind not in PATH_SIZE:
            raise ValueError("无效路径命令")
        size = PATH_SIZE[kind]
        if kind == "Z":
            x, y = start_x, start_y
            command = ""
            continue
        if i + size > len(tokens) or any(t.isalpha() for t in tokens[i:i + size]):
            raise ValueError("路径坐标不完整")
        values = tuple(map(float, tokens[i:i + size]))
        if not all(map(math.isfinite, values)):
            raise ValueError("非有限路径坐标")
        i += size
        base_x, base_y = (x, y) if command.islower() else (0., 0.)
        if kind == "H":
            x = base_x + values[0]
        elif kind == "V":
            y = base_y + values[0]
        else:
            x, y = base_x + values[-2], base_y + values[-1]
        if kind == "M":
            start_x, start_y = x, y
            command = "l" if command.islower() else "L"
        yield x, y


def coordinates(node):
    def value(name):
        return numbers(node.attrs.get(name, "0"))[0]

    tag, attrs = node.tag, node.attrs
    if tag == "path":
        yield from path_points(attrs.get("d") or "")
    elif tag in ("polygon", "polyline"):
        pairs = numbers(attrs.get("points"))
        if len(pairs) % 2:
            raise ValueError("坐标未成对")
        yield from zip(pairs[::2], pairs[1::2])
    elif tag in ("rect", "line", "circle", "ellipse", "text"):
        if tag == "rect":
            x, y = value("x"), value("y")
            yield x, y
            yield x + value("width"), y + value("height")
        elif tag == "line":
            yield value("x1"), value("y1")
            yield value("x2"), value("y2")
        elif tag in ("circle", "ellipse"):
            x, y = value("cx"), value("cy")
            rx = value("r" if tag == "circle" else "rx")
            ry = rx if tag == "circle" else value("ry")
            yield x - rx, y - ry
            yield x + rx, y + ry
        else:
            yield value("x"), value("y")


def outside_canvas(nodes, box):
    left, top, width, height = box
    right, bottom = left + width, top + height
    epsilon = 1e-8
    problems = []
    for node in nodes:
        try:
            bad = next(((x, y) for x, y in coordinates(node)
                        if not (left - epsilon <= x <= right + epsilon
                                and top - epsilon <= y <= bottom + epsilon)), None)
        except (ValueError, IndexError) as exc:
            problems.append(f"{node.tag}：{exc}")
            continue
        if bad is not None:
            problems.append(f"{node.tag}({point(*bad)})")
    return problems


def has_value(node, tag, key, expected):
    value = node.attrs.get(key)
    return node.tag == tag and bool(value and re.fullmatch(NUMBER, value)) and float(value) == expected


@dataclass
class FlowReport:
    checks: dict = field(default_factory=dict)
    nodes: list = field(default_factory=list)
    legend: Node | None = None
    inventory: list = field(default_factory=list)
    sequence: int = 0
    steps: int = 0
    extra_arrows: int = 0
    forbidden_tags: list = field(default_factory=list)


def inspect_flow(html):
    parser = DOM()
    parser.feed(html)
    parser.close()
    diagrams, lists_checked, list_problems = inspect_method_lists(parser.root)
    root = diagrams[0] if diagrams else None
    report = FlowReport()
    report.nodes = list(svg_nodes(root)) if root else []
    report.legend = find_flow_legend(report.nodes)
    legend_nodes = set(svg_nodes(report.legend)) if report.legend else set()
    nodes = [node for node in report.nodes if node not in legend_nodes]
    all_nodes = list(walk_all(root)) if root else []
    report.forbidden_tags = sorted({node.tag for node in all_nodes} & HTML_IN_SVG)
    rectangles = [node for node in nodes if has_value(node, "rect", "rx", 9)]
    circles = sum(has_value(node, "circle", "r", 14) for node in nodes)
    diamonds = [node for node in nodes if has_value(node, "polygon", "stroke-width", 1.4)]
    polygons = sum(node.tag == "polygon" for node in nodes)
    caps = [node for node in nodes if has_value(node, "rect", "rx", 23)]
    cards = [node for node in nodes if has_value(node, "rect", "rx", 8)]
    bodies = [node for node in cards if has_value(node, "rect", "height", 100)]
    headers = sum(has_value(node, "rect", "height", 22) for node in cards)
    groups = {float(node.attrs["y"]) for node in bodies
              if re.fullmatch(NUMBER, node.attrs.get("y") or "")}
    missing_y = any(not re.fullmatch(NUMBER, node.attrs.get("y") or "") for node in bodies)

    arrows = [node for node in report.nodes if node.attrs.get("marker-end", "none") != "none"]
    legend_arrows = sum(node in legend_nodes for node in arrows)
    references = [MARKER_REF.fullmatch(node.attrs["marker-end"]) for node in arrows]
    definitions = {node.attrs.get("id") for node in all_nodes if node.tag == "marker"}
    invalid_markers = [m[1] if m else "无效的 marker-end"
                       for m in references if not m or m[1] not in definitions]

    report.steps = len(rectangles)
    report.sequence = report.steps + len(diamonds) + len(caps) + len(groups)
    main_arrows = report.sequence - 1 - len(groups) + len(bodies)
    report.extra_arrows = len(arrows) - legend_arrows - main_arrows
    counts_match = report.steps == circles and report.steps > 0

    try:
        box = numbers(root.attrs.get("viewbox") if root else "")
    except ValueError:
        box = ()
    valid_box = len(box) == 4 and box[2] > 0 and box[3] > 0
    geometry = outside_canvas(report.nodes, box) if valid_box else ["缺少有效的根 viewBox"]
    geometry_detail = f"viewBox {' '.join(f'{v:g}' for v in box) or '无'}，坐标问题 {len(geometry)} {geometry[:3]}"

    arrow_detail = (f"marker {len(arrows)}，主干至少 {main_arrows}，实际流程箭头 {len(arrows) - legend_arrows}"
                    f"（不含图例 {legend_arrows}），序列长 {report.sequence}")
    if report.extra_arrows < 0:
        arrow_detail += "；箭头数少于主干所需"
    if invalid_markers:
        arrow_detail += f"；marker 引用无效 {invalid_markers[:3]}"
    report.checks = {
        1: ("步骤矩形与编号圆", counts_match, f"rx=9 {report.steps} / 编号圆 {circles}"),
        2: ("编号圆与步骤矩形", counts_match, f"r=14 {circles}"),
        3: ("判断菱形与图例图标", polygons == len(diamonds), f"图内 polygon {polygons}，判断 {len(diamonds)}"),
        4: ("分支卡主体、色头与分组", len(cards) == 2 * len(bodies) and headers == len(bodies) and not missing_y,
            f"卡 {len(bodies)} / 色头 {headers} / 组 {len(groups)}"),
        5: ("起止胶囊", len(caps) == 2, f"rx=23 {len(caps)}，应为 2"),
        6: ("流程箭头与 marker", report.extra_arrows >= 0 and not invalid_markers, arrow_detail),
        7: ("SVG 方法不得用文字列表替代", not list_problems,
            f"逐项检查 {lists_checked} 个列表" + (f"；{'；'.join(list_problems)}" if list_problems else "")),
        8: ("唯一方法框架与有效根 viewBox", len(diagrams) == 1 and valid_box,
            f"方法 SVG {len(diagrams)} 个，根 viewBox {'有效' if valid_box else '无效'}"),
        10: ("SVG 坐标越界", not geometry, geometry_detail),
    }
    kinds = {**dict.fromkeys(rectangles, "步骤"), **dict.fromkeys(diamonds, "判断"),
             **dict.fromkeys(caps, "起止"), **dict.fromkeys(bodies, "分支")}
    report.inventory = node_inventory(nodes, kinds)
    return report


def walk_all(node):
    yield node
    for child in node.children:
        if isinstance(child, Node):
            yield from walk_all(child)


def node_inventory(nodes, kinds):
    inventory = []
    kind = title = ""
    for node in nodes:
        if node in kinds:
            if kind:
                inventory.append((kind, title))
            kind, title = kinds[node], ""
        elif kind and node.tag == "text" and not title:
            label = text_content(node).strip()
            if not re.fullmatch(r"[\d①-⑳]+", label):
                title = label
    if kind:
        inventory.append((kind, title))
    return inventory
