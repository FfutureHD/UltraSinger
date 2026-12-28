"""The links between the README and the pages of ``docs/`` lead somewhere."""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PAGES = [REPO / "README.md", *sorted((REPO / "docs").glob("*.md"))]
LINK = re.compile(r"\]\(([^)\s#]*)(?:#([^)\s]*))?\)")


def _anchor(heading):
    """GitHub's anchor of a heading: lower case, no marks, spaces as dashes."""
    text = re.sub(r"[`*]", "", re.sub(r"^#+\s*", "", heading).strip().lower())
    return "".join(c for c in text if c.isalnum() or c in " -_️").replace(" ", "-")


def _anchors(page):
    found, in_fence = set(), False
    for line in page.read_text(encoding="utf-8").split("\n"):
        if line.startswith("```"):
            in_fence = not in_fence
        elif not in_fence and re.match(r"#{1,6} ", line):
            found.add(_anchor(line))
        elif not in_fence:
            # (an anchor of its own: <a id="..."></a>)
            found.update(re.findall(r'<a id="([^"]+)">', line))
    return found


class TestDocsLinks(unittest.TestCase):
    def test_relative_links_and_anchors_resolve(self):
        anchors = {}
        for page in PAGES:
            text = page.read_text(encoding="utf-8")
            for target, anchor in LINK.findall(text):
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                dest = (page.parent / target).resolve() if target else page
                with self.subTest(page=page.name, target=target, anchor=anchor):
                    self.assertTrue(dest.exists(), f"{page.name} links to {target}")
                    if anchor and dest.suffix == ".md":
                        if dest not in anchors:
                            anchors[dest] = _anchors(dest)
                        self.assertIn(anchor, anchors[dest], f"{page.name} links to {target}#{anchor}")

    def test_readme_points_to_every_page(self):
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        for name in ("cli-reference", "options", "lyrics", "experimental-features",
                     "score", "gpu", "remote-conversion", "container", "gui"):
            self.assertTrue((REPO / "docs" / f"{name}.md").exists())
            self.assertIn(f"docs/{name}.md", readme)
