import os
import unittest


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestM4aDirectAndMimeFallbacks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT_DIR, "js", "dom.js"), "r", encoding="utf-8") as f:
            cls.dom_js = f.read()
        with open(os.path.join(ROOT_DIR, "js", "playback.js"), "r", encoding="utf-8") as f:
            cls.playback_js = f.read()
        with open(os.path.join(ROOT_DIR, "sw.js"), "r", encoding="utf-8") as f:
            cls.sw_js = f.read()

    def test_dom_bypasses_webm_mse_for_m4a_tracks(self):
        self.assertIn(r"const isM4aDirectEarly = Boolean(url && /\.m4a(?:[?#]|$)/i.test(url));", self.dom_js)
        self.assertIn("|| isM4aDirectEarly", self.dom_js)
        self.assertIn(r"const isM4aDirect = Boolean(url && /\.m4a(?:[?#]|$)/i.test(url));", self.dom_js)
        self.assertIn("|| isM4aDirect;", self.dom_js)
        self.assertIn("if (isMseSupported && !isOpusDirect) {", self.dom_js)

    def test_m4a_mime_fallbacks_present_across_cache_writers(self):
        self.assertNotIn("url.includes('.opus') ? 'audio/ogg; codecs=opus' : 'audio/webm'", self.dom_js)
        self.assertNotIn("audioUrl.includes('.opus') ? 'audio/ogg; codecs=opus' : 'audio/webm'", self.playback_js)
        self.assertNotIn("cacheKeyUrl.href.includes('.opus') ? 'audio/ogg; codecs=opus' : 'audio/webm'", self.sw_js)
        self.assertGreaterEqual(self.dom_js.count("'audio/mp4'"), 2)
        self.assertGreaterEqual(self.playback_js.count("'audio/mp4'"), 3)
        self.assertGreaterEqual(self.sw_js.count("'audio/mp4'"), 2)


if __name__ == "__main__":
    unittest.main()
