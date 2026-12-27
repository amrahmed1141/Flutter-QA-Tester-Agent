from pathlib import Path

import pytest

from flutter_qa.devices.base import Bounds
from flutter_qa.devices.hierarchy import HierarchyParseError, parse_hierarchy, semantics_coverage, summarize


def load(fixtures: Path, name: str) -> str:
    return (fixtures / "uiautomator" / name).read_text(encoding="utf-8")


def test_parse_real_qa_small_home(fixtures: Path) -> None:
    """Captured with uiautomator dump on qa_small (720x1280) running the fixture app."""
    root = parse_hierarchy(load(fixtures, "qa_small_home.xml"))
    assert root.cls == "hierarchy"
    nodes = list(root.walk())
    assert nodes[1].bounds == Bounds(0, 0, 720, 1280)
    title = root.find("appbar_title")
    assert title is not None
    assert title.label == "Flutter QA Fixture" and title.long_clickable and not title.clickable
    assert title.bounds is not None and title.bounds.center == (202, 192)
    item = root.find("open_overflow")
    assert item is not None and item.clickable and item.cls == "android.widget.Button"
    assert item.label.startswith("Overflow demo")
    assert root.find("Flutter QA Fixture") is title  # by content-desc
    assert root.find("missing") is None and root.find("") is None
    assert all(n.package == "dev.flutterqa.fixture" for n in nodes[1:])


def test_semantics_coverage_real(fixtures: Path) -> None:
    root = parse_hierarchy(load(fixtures, "qa_small_home.xml"))
    cov = semantics_coverage(root)
    assert cov.clickable == 9 and cov.labeled == 9 and cov.ratio == 1.0
    info = summarize(root)
    assert info["nodes"] == 30 and info["clickable"] == 8 and info["with_resource_id"] == 11


def test_overflow_screen(fixtures: Path) -> None:
    root = parse_hierarchy(load(fixtures, "qa_small_overflow_screen.xml"))
    row = root.find("overflow_row")
    assert row is not None and row.bounds is not None
    assert row.label == "Fixed A\nFixed B\nFixed C"
    # Semantics bounds are clipped to the screen: the overflow is NOT visible in the hierarchy,
    # which is why the overflow check relies on logcat.
    assert row.bounds.right <= 720


def test_unlabeled_clickable_lowers_coverage() -> None:
    xml = (
        '<?xml version="1.0"?><hierarchy rotation="0">'
        '<node class="a" clickable="true" bounds="[0,0][10,10]" content-desc="Pay"/>'
        '<node class="b" clickable="true" bounds="[0,10][10,20]"><node class="c" text="Inner"/></node>'
        '<node class="d" clickable="true" checked="true" focused="true" scrollable="true" enabled="false"'
        ' bounds="bad"/></hierarchy>'
    )
    root = parse_hierarchy("noise before " + xml)
    cov = semantics_coverage(root)
    assert (cov.clickable, cov.labeled) == (3, 2) and cov.ratio == pytest.approx(0.667)
    d = root.children[2]
    assert d.checked and d.focused and d.scrollable and not d.enabled and d.bounds is None
    assert semantics_coverage(parse_hierarchy("<hierarchy/>")).ratio is None


def test_parse_errors() -> None:
    with pytest.raises(HierarchyParseError, match="no <hierarchy>"):
        parse_hierarchy("ERROR: could not get idle state.")
    with pytest.raises(HierarchyParseError, match="invalid"):
        parse_hierarchy("<hierarchy><node></hierarchy>")
    with pytest.raises(HierarchyParseError, match="unexpected root"):
        parse_hierarchy('<?xml version="1.0"?><other/>')


def test_bounds() -> None:
    b = Bounds.parse("[10,20][110,220]")
    assert b is not None and (b.width, b.height, b.center) == (100, 200, (60, 120))
    assert Bounds.parse("nope") is None
