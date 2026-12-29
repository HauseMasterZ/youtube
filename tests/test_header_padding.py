import os
import re
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STYLE_CSS = os.path.join(REPO_ROOT, "css", "style.css")
INDEX_HTML = os.path.join(REPO_ROOT, "index.html")


class TestHeaderPadding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(STYLE_CSS, "r", encoding="utf-8") as f:
            cls.css = f.read()
        with open(INDEX_HTML, "r", encoding="utf-8") as f:
            cls.html = f.read()

    def _rule_body(self, selector_pattern):
        m = re.search(selector_pattern + r"\s*\{([^}]*)\}", self.css)
        self.assertIsNotNone(m, f"Missing CSS rule matching {selector_pattern}")
        return m.group(1)

    def test_header_collinear_with_track_items_and_vertical_padding_reduced(self):
        self.assertIn("padding: 1.4px 10px 1.4px 20px;", self._rule_body(r"(?m)^\s*\.header"))
        self.assertIn("padding: 0 10px 0 20px;", self._rule_body(r"#track-list li"))
        self.assertIn("padding-left: 17px;", self._rule_body(r"#track-list li\.active"))
        self.assertIn("right: 0;", self._rule_body(r"\.search-actions-wrap"))
        self.assertIn('class="search-actions-wrap" style="position:absolute;right:0;', self.html)
        self.assertIn('style="position:relative;margin-top:10px;margin-bottom:10px;"', self.html)
        self.assertIn("width: 24px;", self._rule_body(r"\.header\s+\.sync-btn"))
        self.assertIn("position: static;", self._rule_body(r"\.yt-link-icon"))
        self.assertIn("flex-shrink: 0;", self._rule_body(r"\.yt-link-icon"))
        self.assertIn("min-width: 0;", self._rule_body(r"#track-list li > span"))

    def test_header_descendant_padding_reduced_90_percent(self):
        self.assertIn("padding: 1.1px;", self._rule_body(r"\.header\s+select"))
        self.assertIn("padding: 0 0.2px 0.1px 0.2px;", self._rule_body(r"\.header\s+option"))
        self.assertIn("padding: 0.1px 0.6px;", self._rule_body(r"\.header\s+\.sync-btn"))
        self.assertIn("padding: 1.1px 6.8px 1.1px 1.1px;", self._rule_body(r"#search-input"))

    def test_non_header_select_padding_preserved(self):
        self.assertIn("padding: 11px;", self._rule_body(r"(?m)^\s*select"))


if __name__ == "__main__":
    unittest.main()
