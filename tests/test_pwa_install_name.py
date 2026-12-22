import json
import os
import re
import unittest


class TestPwaInstallName(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(base_dir, "manifest.json"), "r", encoding="utf-8") as f:
            cls.manifest = json.load(f)
        with open(os.path.join(base_dir, "index.html"), "r", encoding="utf-8") as f:
            cls.index_html = f.read()
        with open(os.path.join(base_dir, "sw.js"), "r", encoding="utf-8") as f:
            cls.sw_js = f.read()

    def test_manifest_install_name_is_hausetape(self):
        self.assertEqual(self.manifest.get("name"), "Hausetape")
        self.assertEqual(self.manifest.get("short_name"), "Hausetape")
        self.assertEqual(self.manifest.get("id"), "./")
        self.assertEqual(self.manifest.get("scope"), "./")
        self.assertEqual(self.manifest.get("start_url"), "./")

    def test_ios_home_screen_title_is_hausetape(self):
        match = re.search(
            r'<meta\s+name="apple-mobile-web-app-title"\s+content="([^"]*)"\s*>',
            self.index_html,
            re.IGNORECASE,
        )
        self.assertIsNotNone(match, "apple-mobile-web-app-title meta tag missing")
        self.assertEqual(match.group(1), "Hausetape")

    def test_document_and_sw_fallback_titles_are_hausetape(self):
        self.assertIn("<title>Hausetape</title>", self.index_html)
        self.assertIn("<title>Hausetape</title>", self.sw_js)
        self.assertNotIn("<title>Music</title>", self.index_html)
        self.assertNotIn("<title>Music</title>", self.sw_js)


if __name__ == "__main__":
    unittest.main()
