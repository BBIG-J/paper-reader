"""Locate one flowchart legend, including legacy Paper-Reader SVGs."""

from check_evidence import Node


def svg_nodes(node):
    """Walk SVG elements, skipping marker definitions and other definition geometry."""
    yield node
    if node.tag != "defs":
        for child in node.children:
            if isinstance(child, Node):
                yield from svg_nodes(child)


def find_flow_legend(nodes):
    """Recognize generated legends, with the historical 46×20 swatch fallback."""
    groups = [node for node in nodes if node.tag == "g"]
    marked = next((node for node in groups if "data-flow-legend" in node.attrs), None)
    if marked is not None:
        return marked
    return next((group for group in groups if any(
        child.tag == "rect" and child.attrs.get("width") == "46" and child.attrs.get("height") == "20"
        for child in group.children if isinstance(child, Node)
    )), None)
