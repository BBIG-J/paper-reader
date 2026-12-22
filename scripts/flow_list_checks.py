"""Inspect list boundaries around the method diagram."""

import re

from check_evidence import Node, classes, norm_text, text_content

LIST_TAGS = {"ol", "ul", "dl", "menu"}
EXPLANATION_CLASSES = {"contrib", "contrib-box", "limit", "limit-box", "limitations",
                       "why", "why-grid", "method-rationale", "fig-explain", "conclusion"}
PROCEDURE_CLASSES = {"steps", "flow-steps", "flow-list", "workflow-steps", "method-steps",
                     "process-steps", "procedure", "method-sequence", "workflow-list"}
METHOD_SECTION = re.compile(r"^\s*3[.．]3(?:\D|$)|创新(?:方法)?框架|method(?:ology)? framework", re.I)
EXPLANATION = re.compile(r"^\s*3[.．][45](?:\D|$)|贡献|局限|结论|为什么|取舍|结果|选型理由|设计理由|启示|对比|可带走|"
                         r"contributions?|limitations?|results?|rationale|why\b|trade.?offs?|findings?", re.I)
PROCEDURE = re.compile(r"流程步骤|方法步骤|后续步骤|剩余步骤|操作步骤|处理流程|执行顺序|"
                       r"(?:workflow|procedure|method) steps|(?:remaining|next) steps|step.by.step", re.I)
STEP_ITEM = re.compile(r"^\s*(?:第\s*[\d一二三四五六七八九十]+\s*[步阶段]|"
                       r"(?:步骤|阶段|Step|Stage)\s*[\d①-⑳一二三四五六七八九十]+(?=\b|\D|$)|"
                       r"(?:S\d+|[①-⑳])\s*[：:、.．]|\d+[.)、](?=\s|[^\d]))", re.I)
ACTION_ITEM = re.compile(r"^(?:采集|收集|获取|制备|清洗|过滤|提取|构建|计算|训练|拟合|校准|测量|评估|"
                         r"(?:collect|prepare|clean|filter|extract|construct|compute|train|fit|calibrate|measure|evaluate)\b)", re.I)
EXPLANATORY_ITEM = re.compile(r"[。！？.!?；;]|因为|因此|用于|有助于|表明|优于|所致|"
                              r"\b(?:because|which|allows|shows|reduces|supports)\b", re.I)


def list_element(node):
    return node.tag in LIST_TAGS or node.attrs.get("role") == "list"


def list_item(node):
    return node.tag in {"li", "dt", "dd"} or node.attrs.get("role") == "listitem"


def procedure_items(node):
    items = [node] if list_item(node) else [
        child for child in node.children if isinstance(child, Node) and list_item(child)
    ]
    labels = [" ".join(text_content(item).split()) for item in items]
    action_labels = sum(bool(ACTION_ITEM.match(label) and not EXPLANATORY_ITEM.search(label))
                        for label in labels)
    return any(STEP_ITEM.match(label) for label in labels) or (len(labels) >= 2 and action_labels == len(labels))


def heading_text(node):
    # The evidence helper normally excludes outer heading tags from scans.
    return norm_text(" ".join(child if isinstance(child, str) else text_content(child)
                              for child in node.children))


def inspect_method_lists(tree):
    """Identify the diagram and classify each relevant list using its actual DOM context."""
    diagrams, diagram_sections, candidates = [], set(), []

    def walk(parent, path, section=None, local_heading="", lead=""):
        for child in parent.children:
            if not isinstance(child, Node):
                continue
            tag, tokens = child.tag, classes(child)
            if tag in {"nav", "footer", "head", "script", "style", "template"}:
                continue
            if tag in {"h1", "h2", "h3"}:
                section = child
                local_heading = ""
            elif tag in {"h4", "h5", "h6"}:
                local_heading = heading_text(child)
            if tag == "svg":
                if "svg-figure" in tokens:
                    diagrams.append(child)
                    diagram_sections.add(section)
                lead = ""
                continue
            orphan = list_item(child) and not any(list_element(node) for node in path)
            if list_element(child) or orphan:
                context = set().union(*(classes(node) for node in (*path, child)))
                candidates.append((child, section, bool(diagrams), local_heading, lead, context))
            walk(child, (*path, child), section, local_heading, lead)
            lead = text_content(child) if tag == "p" else ""

    walk(tree, ())
    problems = []
    checked = 0
    for node, heading, after_diagram, local, lead, context in candidates:
        title = heading_text(heading) if heading else ""
        if not (after_diagram or heading in diagram_sections or METHOD_SECTION.search(title)):
            continue
        checked += 1
        step_list = (bool(context & PROCEDURE_CLASSES) or PROCEDURE.search(local)
                     or PROCEDURE.search(lead) or procedure_items(node))
        explanation = (bool(context & EXPLANATION_CLASSES) or EXPLANATION.search(local)
                       or EXPLANATION.search(title))
        if step_list or not explanation:
            reason = "流程步骤列表" if step_list else "无法确认是解释或结果列表"
            problems.append(f"列表 #{checked} <{node.tag}>（{local or title or '方法框架'}）：{reason}")
    return diagrams, checked, problems
