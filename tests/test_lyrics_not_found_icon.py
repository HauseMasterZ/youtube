import os
import re
import unittest


class TestLyricsNotFoundIcon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(base_dir, "js", "lyrics.js"), "r", encoding="utf-8") as f:
            cls.lyrics_src = f.read()
        with open(__file__, "r", encoding="utf-8") as f:
            cls.test_src = f.read()

    def test_zero_emojis(self):
        emoji_re = re.compile(
            r"[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]",
            flags=re.UNICODE,
        )
        for name, src in [("lyrics.js", self.lyrics_src), ("test_lyrics_not_found_icon.py", self.test_src)]:
            self.assertEqual(emoji_re.findall(src), [], f"Found emoji in {name}")

    def test_lyrics_not_found_svg_inner_circle_symmetric_and_decorative(self):
        block = re.search(r"function renderLyricsNotFound\(\) \{[\s\S]*?\n    \}", self.lyrics_src)
        self.assertIsNotNone(block)
        body = block.group(0)
        self.assertIn('aria-hidden="true"', body)
        self.assertNotIn("8 8-8 3.59-8 8z", body)
        self.assertIn("8 8-3.59 8-8 8z", body)


if __name__ == "__main__":
    unittest.main()
