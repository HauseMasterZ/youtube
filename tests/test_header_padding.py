import os
import re
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STYLE_CSS = os.path.join(REPO_ROOT, "css", "style.css")


class TestHeaderPadding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(STYLE_CSS, "r", encoding="utf-8") as f:
            cls.css = f.read()

    def _rule_body(self, selector_pattern):
        m = re.search(selector_pattern + r"\s*\{([^}]*)\}", self.css)
        self.assertIsNotNone(m, f"Missing CSS rule matching {selector_pattern}")
        return m.group(1)

    def test_header_and_descendant_padding_reduced_90_percent(self):
        self.assertIn("padding: 1.4px 2px;", self._rule_body(r"(?m)^\s*\.header"))
        self.assertIn("padding: 1.1px;", self._rule_body(r"\.header\s+select"))
        self.assertIn("padding: 0 0.2px 0.1px 0.2px;", self._rule_body(r"\.header\s+option"))
        self.assertIn("padding: 0.1px 0.6px;", self._rule_body(r"\.header\s+\.sync-btn"))
        self.assertIn("padding: 1.1px 6.8px 1.1px 1.1px;", self._rule_body(r"#search-input"))

    def test_non_header_select_padding_preserved(self):
        self.assertIn("padding: 11px;", self._rule_body(r"(?m)^\s*select"))


if __name__ == "__main__":
    unittest.main()
