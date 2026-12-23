import os
import re
import unittest


def extract_hover_rules_outside_media_hover(css_text):
    """Return all CSS selectors containing :hover that are not enclosed in @media (hover: hover)."""
    # Strip CSS comments cleanly so comments don't pollute brace/selector scanning
    cleaned = re.sub(r'/\*[\s\S]*?\*/', '', css_text)
    ungated = []
    media_stack = []
    token_buf = []
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if ch == '{':
            header = ''.join(token_buf).strip()
            token_buf = []
            is_hover_media = bool(
                re.match(r'^@media\b', header)
                and re.search(r'\(\s*hover\s*:\s*(?:hover|none)\s*\)', header)
            )
            media_stack.append((header, is_hover_media))
            if ':hover' in header and not any(flag for _, flag in media_stack):
                ungated.append(header)
        elif ch == '}':
            token_buf = []
            if media_stack:
                media_stack.pop()
        elif ch == ';':
            token_buf = []
        else:
            token_buf.append(ch)
        i += 1
    return ungated


class TestMobileLinkHighlightClear(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.css_path = os.path.join(base_dir, 'css', 'style.css')
        cls.main_path = os.path.join(base_dir, 'js', 'main.js')
        cls.ui_path = os.path.join(base_dir, 'js', 'ui.js')
        cls.root_gemini_path = os.path.join(os.path.dirname(base_dir), 'GEMINI.md')

        with open(cls.css_path, 'r', encoding='utf-8') as f:
            cls.css_content = f.read()
        with open(cls.main_path, 'r', encoding='utf-8') as f:
            cls.main_content = f.read()
        with open(cls.ui_path, 'r', encoding='utf-8') as f:
            cls.ui_content = f.read()
        cls.gemini_content = None
        if os.path.isfile(cls.root_gemini_path):
            with open(cls.root_gemini_path, 'r', encoding='utf-8') as f:
                cls.gemini_content = f.read()

    def test_no_ungated_hover_rules_in_stylesheet(self):
        """Every :hover rule in css/style.css must be inside @media (hover: hover) to prevent mobile sticky hover."""
        ungated = extract_hover_rules_outside_media_hover(self.css_content)
        self.assertEqual(
            ungated,
            [],
            f"Found un-gated :hover CSS selectors outside @media (hover: hover): {ungated}",
        )

    def test_youtube_and_ephemeral_links_gated_under_media_hover(self):
        """yt-link-icon, ephemeral-track-item, ephemeral-action-btn, and ephemeral-close-btn :hover are inside @media (hover: hover)."""
        required_hover_blocks = [
            r'@media\s*\(hover:\s*hover\)\s*\{[^}]*\.yt-link-icon:hover\s*\{',
            r'@media\s*\(hover:\s*hover\)\s*\{[^}]*\.ephemeral-track-item:hover\s*\{',
            r'@media\s*\(hover:\s*hover\)\s*\{[^}]*\.ephemeral-action-btn:hover\s*\{',
            r'@media\s*\(hover:\s*hover\)\s*\{[^}]*\.ephemeral-close-btn:hover\s*\{',
        ]
        for pattern in required_hover_blocks:
            self.assertRegex(self.css_content, pattern)

    def test_mobile_hover_none_resets_link_and_row_overlays(self):
        """@media (hover: none) and :focus/:focus-visible explicitly clear highlights on yt-link-icon and ephemeral links."""
        self.assertRegex(
            self.css_content,
            r'\.yt-link-icon:focus,\s*\.yt-link-icon:focus-visible\s*\{[^}]*outline:\s*none\s*!important;[^}]*box-shadow:\s*none\s*!important;',
        )
        self.assertRegex(
            self.css_content,
            r'\.ephemeral-action-btn:focus,\s*\.ephemeral-action-btn:focus-visible[\s\S]*?outline:\s*none\s*!important;[^}]*box-shadow:\s*none\s*!important;',
        )
        hover_none_block = re.search(
            r'@media\s*\(hover:\s*none\)\s*\{([\s\S]*?)\n\s*\}(?=\s*\n\s*(?:/\*|\.|\#))',
            self.css_content,
        )
        self.assertIsNotNone(hover_none_block)
        # Ensure @media (hover: none) rules reset both ephemeral items and yt-link-icon
        self.assertRegex(
            self.css_content,
            r'@media\s*\(hover:\s*none\)[\s\S]*?\.ephemeral-action-btn:not\(\.queued\):active',
        )
        self.assertRegex(
            self.css_content,
            r'@media\s*\(hover:\s*none\)[\s\S]*?\.yt-link-icon:active\s*\{[^}]*color:\s*var\(--text-secondary\);[^}]*background-color:\s*transparent;',
        )

    def test_main_js_clears_link_focus_and_overlay_on_click_touch_and_return(self):
        """main.js blurs a.yt-link-icon and a.ephemeral-action-btn on pointer click, touchend, and tab resume."""
        self.assertIn('function clearActiveLinkHighlightOverlay()', self.main_content)
        self.assertIn("a.yt-link-icon, a.ephemeral-action-btn", self.main_content)

        # Window focus, document visibilitychange, and pageshow invoke clearActiveLinkHighlightOverlay
        self.assertRegex(
            self.main_content,
            r"window\.addEventListener\('focus',\s*\(\)\s*=>\s*\{\s*clearActiveLinkHighlightOverlay\(\);",
        )
        self.assertRegex(
            self.main_content,
            r'document\.addEventListener\("visibilitychange",\s*\(\)\s*=>\s*\{\s*if\s*\(!document\.hidden\)\s*\{\s*markUserActive\(\);\s*clearActiveLinkHighlightOverlay\(\);',
        )
        self.assertRegex(
            self.main_content,
            r'window\.addEventListener\("pageshow",\s*\(\)\s*=>\s*\{\s*clearActiveLinkHighlightOverlay\(\);',
        )

        # Capture-phase pointer/touch click blurs external links immediately and on next tick
        self.assertRegex(
            self.main_content,
            r'document\.addEventListener\("click"[\s\S]*?closest\(\s*[\'"]a\.yt-link-icon,\s*a\.ephemeral-action-btn[\'"]\s*\)',
        )
        # Touch release fallback blurs tapped external links
        self.assertRegex(
            self.main_content,
            r'if\s*\(hasTouch\)\s*\{\s*document\.addEventListener\("touchend"',
        )

    def test_ui_js_stops_propagation_on_yt_link_icon(self):
        """Track list YouTube link stops click propagation so track playback does not trigger alongside link navigation."""
        self.assertIn('li.lastElementChild.addEventListener("click", (e) => e.stopPropagation());', self.ui_content)

    def test_rule_57_persisted_and_clean_formatting(self):
        """Rule 57 is documented in root GEMINI.md with zero emojis and UNIX LF line endings."""
        if self.gemini_content is not None:
            self.assertIn('## 57. Mobile Link Highlight Overlay & Focus Clearing Invariant', self.gemini_content)

        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE,
        )
        paths = [self.css_path, self.main_path, self.ui_path, __file__]
        if os.path.isfile(self.root_gemini_path):
            paths.append(self.root_gemini_path)
        for path in paths:
            with open(path, 'rb') as f:
                raw = f.read()
            self.assertNotIn(b'\r\n', raw, f"CRLF detected in {path}")
            text = raw.decode('utf-8')
            self.assertEqual(emoji_pattern.findall(text), [], f"Emoji found in {path}")


if __name__ == '__main__':
    unittest.main()
