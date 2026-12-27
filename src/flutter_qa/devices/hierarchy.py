"""Parse ``uiautomator dump`` XML into :class:`UiNode` trees."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from flutter_qa.devices.base import Bounds, DeviceError, UiNode


class HierarchyParseError(DeviceError):
    pass


def _bool(elem: ET.Element, name: str) -> bool:
    return elem.get(name, "false").lower() == "true"


def _to_node(elem: ET.Element, node_id: str) -> UiNode:
    node = UiNode(
        id=node_id,
        text=elem.get("text", ""),
        label=elem.get("content-desc", ""),
        resource_id=elem.get("resource-id", ""),
        cls=elem.get("class", elem.tag),
        bounds=Bounds.parse(elem.get("bounds", "")),
        clickable=_bool(elem, "clickable"),
        scrollable=_bool(elem, "scrollable"),
        enabled=elem.get("enabled", "true").lower() == "true",
        focused=_bool(elem, "focused"),
        checked=_bool(elem, "checked"),
        package=elem.get("package", ""),
        long_clickable=_bool(elem, "long-clickable"),
    )
    node.children = [_to_node(child, f"{node_id}.{i}") for i, child in enumerate(c for c in elem if c.tag == "node")]
    return node


def parse_hierarchy(xml_text: str) -> UiNode:
    """Parse a uiautomator window dump. The returned root is the ``<hierarchy>`` element."""
    start = xml_text.find("<?xml")
    if start < 0:
        start = xml_text.find("<hierarchy")
    if start < 0:
        raise HierarchyParseError("no <hierarchy> element in uiautomator output")
    end = xml_text.rfind("</hierarchy>")
    body = xml_text[start : end + len("</hierarchy>")] if end >= 0 else xml_text[start:]
    try:
        root = ET.fromstring(body)  # noqa: S314
    except ET.ParseError as exc:
        raise HierarchyParseError(f"invalid uiautomator XML: {exc}") from exc
    if root.tag != "hierarchy":
        raise HierarchyParseError(f"unexpected root element <{root.tag}>")
    return _to_node(root, "0")


@dataclass(frozen=True)
class SemanticsCoverage:
    clickable: int
    labeled: int

    @property
    def ratio(self) -> float | None:
        if self.clickable == 0:
            return None
        return round(self.labeled / self.clickable, 3)


def _has_label(node: UiNode) -> bool:
    return any((n.text.strip() or n.label.strip()) for n in node.walk())


def semantics_coverage(root: UiNode) -> SemanticsCoverage:
    """Share of clickable nodes a screen reader / test can identify by text or label.

    A clickable node counts as labeled when it, or something inside it, has
    text or a content description.
    """
    clickable = [n for n in root.walk() if n.clickable or n.long_clickable]
    labeled = sum(1 for n in clickable if _has_label(n))
    return SemanticsCoverage(clickable=len(clickable), labeled=labeled)


def summarize(root: UiNode) -> dict[str, int]:
    nodes = list(root.walk())[1:]
    return {
        "nodes": len(nodes),
        "clickable": sum(1 for n in nodes if n.clickable),
        "scrollable": sum(1 for n in nodes if n.scrollable),
        "with_text_or_label": sum(1 for n in nodes if n.text or n.label),
        "with_resource_id": sum(1 for n in nodes if n.resource_id),
    }
