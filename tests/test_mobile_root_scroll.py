import os
import re
import unittest


class TestMobileRootScroll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(base_dir, "css", "style.css"), "r", encoding="utf-8") as f:
            cls.css_content = f.read()
        with open(os.path.join(base_dir, "js", "ui.js"), "r", encoding="utf-8") as f:
            cls.ui_content = f.read()
        with open(os.path.join(base_dir, "js", "main.js"), "r", encoding="utf-8") as f:
            cls.main_content = f.read()
        with open(os.path.join(base_dir, "js", "playback.js"), "r", encoding="utf-8") as f:
            cls.playback_content = f.read()
        with open(os.path.join(base_dir, "GEMINI.md"), "r", encoding="utf-8") as f:
            cls.yt_gemini = f.read()
        root_gemini_path = os.path.join(os.path.dirname(base_dir), "GEMINI.md")
        cls.root_gemini = None
        if os.path.isfile(root_gemini_path):
            with open(root_gemini_path, "r", encoding="utf-8") as f:
                cls.root_gemini = f.read()

    def _extract_mobile_portrait_block(self) -> str:
        marker = "@media (max-width: 750px) and (orientation: portrait) {"
        start = self.css_content.find(marker)
        self.assertNotEqual(start, -1, "Mobile portrait media query missing from style.css")
        return self.css_content[start:]

    def test_zero_emojis_in_test_and_modified_files(self):
        emoji_pattern = re.compile(
            r"[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]",
            flags=re.UNICODE,
        )
        with open(__file__, "r", encoding="utf-8") as f:
            self_src = f.read()
        for name, content in [
            ("test_mobile_root_scroll.py", self_src),
            ("css/style.css", self.css_content),
            ("js/ui.js", self.ui_content),
            ("js/main.js", self.main_content),
            ("js/playback.js", self.playback_content),
            ("youtube/GEMINI.md", self.yt_gemini),
        ] + ([("root GEMINI.md", self.root_gemini)] if self.root_gemini is not None else []):
            self.assertEqual(emoji_pattern.findall(content), [], f"Found emojis in {name}")

    def test_unix_lf_line_endings(self):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        for path in [
            __file__,
            os.path.join(base_dir, "css", "style.css"),
            os.path.join(base_dir, "js", "ui.js"),
            os.path.join(base_dir, "js", "main.js"),
            os.path.join(base_dir, "js", "playback.js"),
            os.path.join(base_dir, "GEMINI.md"),
        ] + ([os.path.join(os.path.dirname(base_dir), "GEMINI.md")] if os.path.isfile(os.path.join(os.path.dirname(base_dir), "GEMINI.md")) else []):
            with open(path, "rb") as f:
                self.assertEqual(f.read().count(b"\r\n"), 0, f"Found CRLF in {path}")

    def test_mobile_portrait_enables_real_root_scroll_and_sticky_header(self):
        mobile_block = self._extract_mobile_portrait_block()

        html_body = re.search(r"html,\s*body\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(html_body)
        self.assertIn("height: auto;", html_body.group(1))
        self.assertIn("overflow: visible;", html_body.group(1))
        self.assertIn("overscroll-behavior-y: contain;", html_body.group(1))
        self.assertIn("overflow-anchor: none;", html_body.group(1))
        self.assertIn("scrollbar-width: none;", html_body.group(1))
        self.assertIn("-ms-overflow-style: none;", html_body.group(1))

        root_webkit_sb = re.search(r"html::-webkit-scrollbar,\s*body::-webkit-scrollbar\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(root_webkit_sb)
        self.assertIn("display: none;", root_webkit_sb.group(1))
        self.assertIn("width: 0;", root_webkit_sb.group(1))
        self.assertIn("height: 0;", root_webkit_sb.group(1))

        html_only = re.search(r"\n\s*html\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(html_only)
        self.assertIn("overflow-x: clip;", html_only.group(1))

        layout_m = re.search(r"\.main-layout\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(layout_m)
        self.assertIn("height: auto;", layout_m.group(1))
        self.assertIn("overflow: visible;", layout_m.group(1))

        panel_m = re.search(r"\.playlist-panel\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(panel_m)
        self.assertIn("height: auto;", panel_m.group(1))
        self.assertIn("overflow: visible;", panel_m.group(1))
        self.assertIn("contain: none;", panel_m.group(1))

        hdr_m = re.search(r"\.header\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(hdr_m)
        self.assertIn("position: sticky;", hdr_m.group(1))
        self.assertIn("top: 0;", hdr_m.group(1))

        cont_m = re.search(r"\.playlist-container\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(cont_m)
        self.assertIn("height: auto;", cont_m.group(1))
        self.assertIn("overflow: visible;", cont_m.group(1))
        self.assertIn("overflow-x: clip;", cont_m.group(1))
        self.assertIn("contain: none;", cont_m.group(1))

    def test_mobile_portrait_fixes_overlays_and_scroll_isolation(self):
        mobile_block = self._extract_mobile_portrait_block()

        lyrics_m = re.search(r"#lyrics-container\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(lyrics_m)
        self.assertIn("position: fixed;", lyrics_m.group(1))
        self.assertIn("overscroll-behavior: contain;", lyrics_m.group(1))

        fast_m = re.search(r"\.fast-scroller\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(fast_m)
        self.assertIn("position: fixed;", fast_m.group(1))

        bubble_m = re.search(r"\.fast-scroll-bubble\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(bubble_m)
        self.assertIn("position: fixed;", bubble_m.group(1))

        arrow_m = re.search(r"\.playlist-scroll-arrow\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(arrow_m)
        self.assertIn("position: fixed;", arrow_m.group(1))

        exp_m = re.search(r"#now-playing\.expanded,\s*\.now-playing\.expanded\s*\{([^}]+)\}", mobile_block)
        self.assertIsNotNone(exp_m)
        self.assertIn("overscroll-behavior: none;", exp_m.group(1))
        self.assertIn("touch-action: pinch-zoom;", exp_m.group(1))

    def test_desktop_root_and_playlist_scroll_untouched(self):
        base_css = self.css_content[: self.css_content.find("@media (max-width: 750px) and (orientation: portrait) {")]
        html_body = re.search(r"html,\s*body\s*\{([^}]+)\}", base_css)
        self.assertIsNotNone(html_body)
        self.assertIn("height: 100%;", html_body.group(1))
        self.assertIn("overflow: hidden;", html_body.group(1))

        cont = re.search(r"\.playlist-container\s*\{([^}]+)\}", base_css)
        self.assertIsNotNone(cont)
        self.assertIn("overflow-y: auto;", cont.group(1))
        self.assertIn("contain: strict;", cont.group(1))

    def test_js_helpers_and_window_scroll_integration(self):
        for sym in [
            "function isRootScrollMode()",
            "function getPlaylistScrollTop()",
            "function getPlaylistViewportHeight()",
            "function getPlaylistMaxScroll()",
            "function scrollPlaylistTo(top)",
            "window.isRootScrollMode = isRootScrollMode;",
            "window.scrollPlaylistTo = scrollPlaylistTo;",
        ]:
            self.assertIn(sym, self.ui_content)

        self.assertIn("const scrollTop = getPlaylistScrollTop();", self.ui_content)
        self.assertIn("const containerHeight = getPlaylistViewportHeight();", self.ui_content)
        self.assertIn('window.addEventListener("scroll"', self.main_content)
        self.assertIn("getFastScrollBounds()", self.main_content)
        self.assertIn("scrollPlaylistTo(", self.main_content)
        self.assertIn("scrollPlaylistTo(0);", self.playback_content)

    def test_gemini_docs_record_mobile_root_scroll_invariant(self):
        self.assertIn("## 56. Mobile Portrait Root Document Scrolling Invariant", self.yt_gemini)
        if self.root_gemini is not None:
            self.assertIn("## 23. Mobile Portrait Root Document Scrolling Invariant", self.root_gemini)


if __name__ == "__main__":
    unittest.main()
