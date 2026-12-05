import os
import re
import unittest


YOUTUBE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestMediaCardArtwork(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def _read(rel_path):
            with open(os.path.join(YOUTUBE_DIR, rel_path), "r", encoding="utf-8") as f:
                return f.read()

        cls.ui_js = _read("js/ui.js")
        cls.utils_js = _read("js/utils.js")
        cls.playback_js = _read("js/playback.js")
        cls.main_js = _read("js/main.js")

    def test_purple_note_artwork_uses_static_png_asset_and_offline_fallback(self):
        note_asset = os.path.join(YOUTUBE_DIR, "assets", "purple-note.png")
        self.assertTrue(os.path.isfile(note_asset), "Missing assets/purple-note.png")
        with open(os.path.join(YOUTUBE_DIR, "sw.js"), "r", encoding="utf-8") as f:
            sw_src = f.read()
        self.assertIn("'./assets/purple-note.png'", sw_src)

        match = re.search(
            r"function\s+getPurpleNoteArtwork\s*\(\s*\)\s*\{[\s\S]*?\n    \}",
            self.ui_js,
        )
        self.assertIsNotNone(match)
        self.assertIn("PURPLE_NOTE_PNG_DATA_URI", self.ui_js)
        self.assertIn("assets/purple-note.png", self.ui_js)
        self.assertIn("function getPurpleNoteArtworkList()", self.ui_js)
        self.assertIn("type: 'image/png'", self.ui_js)
        self.assertNotIn("canvas.toDataURL(", self.ui_js[self.ui_js.find("PURPLE_NOTE_PNG_DATA_URI"):])
        self.assertNotIn("{ src: sqCached, sizes: '512x512'", self.playback_js)
        self.assertNotIn("{ src: currentSq, sizes: '512x512'", self.playback_js)
        self.assertNotIn("sizes: '512x512'", self.main_js)

    def test_cached_square_artwork_ignores_search_and_skips_opaque(self):
        match = re.search(
            r"async\s+function\s+getCachedSquareArtwork\s*\([\s\S]*?\n    \}",
            self.utils_js,
        )
        self.assertIsNotNone(match)
        body = match.group(0)
        self.assertIn("{ ignoreSearch: true }", body)
        self.assertIn("cachedResp.type === 'opaque'", body)
        self.assertNotIn("fetch(", body)
        self.assertNotIn("new Image", body)

    def test_mobile_online_thumbs_disabled_skips_uncached_artwork_downloads(self):
        match = re.search(
            r"window\.publishTrackMetadata\s*=\s*function[\s\S]*?\n        \};",
            self.playback_js,
        )
        self.assertIsNotNone(match)
        body = match.group(0)
        self.assertIn("const canIncludeRemoteArtwork = Boolean(!thumbsDisabled &&", body)
        self.assertIn("!thumbsDisabled && thumbUrl", body)
        self.assertIn("else if (thumbsDisabled && thumbUrl)", body)
        self.assertIn("getCachedSquareArtwork(track.id, thumbUrl", body)
        self.assertNotIn("else if (!sqUrl && canIncludeRemoteArtwork", body)
        self.assertIn("buildArtworkPayload", body)

        single_match = re.search(
            r"async function downloadSingleTrack\([\s\S]*?\n    \}",
            self.playback_js,
        )
        self.assertIsNotNone(single_match)
        single_body = single_match.group(0)
        self.assertIn("!thumbsDisabled && thumbsCache && thumbUrl", single_body)
        self.assertIn("if (!thumbsDisabled && track.file_path && track.id)", single_body)

    def test_download_caches_reject_opaque_thumbnail_responses(self):
        thumb_puts = [
            idx
            for idx, line in enumerate(self.playback_js.splitlines())
            if "thumbsCache.put(" in line
        ]
        self.assertGreaterEqual(len(thumb_puts), 3)
        lines = self.playback_js.splitlines()
        for idx in thumb_puts:
            guard_line = lines[idx - 1]
            self.assertIn("type !== 'opaque'", guard_line)
            self.assertNotIn("type === 'opaque'", guard_line)
