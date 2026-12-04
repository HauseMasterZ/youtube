import os
import re
import unittest


class TestMobileMiniplayerVisibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(base_dir, "css", "style.css"), "r", encoding="utf-8") as f:
            cls.css_content = f.read()

    def _extract_mobile_portrait_block(self) -> str:
        marker = "@media (max-width: 750px) and (orientation: portrait) {"
        start = self.css_content.find(marker)
        self.assertNotEqual(start, -1, "Mobile portrait media query missing from style.css")
        return self.css_content[start:]

    def test_player_container_releases_fixed_containing_block_on_mobile_portrait(self):
        """Mobile portrait must reset .player-container contain: none so position: fixed miniplayer anchors to viewport."""
        mobile_block = self._extract_mobile_portrait_block()
        pc_match = re.search(r"\.player-container\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(pc_match, ".player-container override missing in mobile portrait media query")
        self.assertIn("contain: none;", pc_match.group(1))

    def test_mobile_miniplayer_matches_id_specificity_for_pill_geometry_and_bg(self):
        """Mobile portrait miniplayer and expanded rules must match #now-playing ID specificity and pill transparency."""
        mobile_block = self._extract_mobile_portrait_block()

        mini_match = re.search(r"#now-playing,\s*\.now-playing\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(mini_match, "#now-playing, .now-playing rule missing in mobile portrait media query")
        mini_css = mini_match.group(1)
        self.assertIn("position: fixed;", mini_css)
        self.assertIn("width: auto;", mini_css)
        self.assertIn("max-width: none;", mini_css)
        self.assertIn("background-color: #1a1a1e;", mini_css)

        exp_match = re.search(r"#now-playing\.expanded,\s*\.now-playing\.expanded\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(exp_match, "#now-playing.expanded rule missing in mobile portrait media query")
        exp_css = exp_match.group(1)
        self.assertIn("bottom: 0;", exp_css)
        self.assertIn("height: 100%;", exp_css)
        self.assertNotIn("top: 0;", exp_css, "top: 0 breaks bottom-up expand/collapse height transition")
        self.assertNotIn("height: auto;", exp_css, "height: auto disables 0.28s CSS height interpolation")
        self.assertIn("background-color: #000000;", exp_css)

        self.assertRegex(
            mobile_block,
            r"\.now-playing\s+\.title-channel-wrapper[\s\S]*?background-color:\s*transparent;",
        )


if __name__ == "__main__":
    unittest.main()
