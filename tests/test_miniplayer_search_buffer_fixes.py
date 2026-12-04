import re
import unittest
from pathlib import Path


YOUTUBE_DIR = Path(__file__).resolve().parent.parent


def read_text(rel_path):
    return (YOUTUBE_DIR / rel_path).read_text(encoding="utf-8")


class TestMiniplayerSearchBufferFixes(unittest.TestCase):
    def test_collapsed_miniplayer_isolates_touch_and_keeps_bottom_up_morph_transition(self):
        css = read_text("css/style.css")
        portrait_start = css.find("@media (max-width: 750px) and (orientation: portrait)")
        self.assertNotEqual(portrait_start, -1, "Missing mobile portrait media query")
        portrait_css = css[portrait_start:]

        mini_match = re.search(
            r"#now-playing,\s*\.now-playing\s*\{(.*?)\}",
            portrait_css,
            re.DOTALL,
        )
        self.assertIsNotNone(mini_match, "Missing #now-playing, .now-playing block")
        mini_body = mini_match.group(1)
        self.assertIn("contain: layout style paint;", mini_body)
        self.assertIn("transform: translateZ(0);", mini_body)
        self.assertIn("height 0.28s cubic-bezier(0.2, 0, 0, 1)", mini_body)
        self.assertIn("bottom 0.28s cubic-bezier(0.2, 0, 0, 1)", mini_body)
        self.assertIn("border-radius 0.28s cubic-bezier(0.2, 0, 0, 1)", mini_body)
        self.assertIn("background-color 0.28s ease", mini_body)
        self.assertIn("overscroll-behavior: none;", mini_body)
        self.assertIn("touch-action: none;", mini_body)

        exp_match = re.search(
            r"#now-playing\.expanded,\s*\.now-playing\.expanded\s*\{(.*?)\}",
            portrait_css,
            re.DOTALL,
        )
        self.assertIsNotNone(exp_match, "Missing #now-playing.expanded block")
        self.assertIn("box-shadow: none;", exp_match.group(1))

        seek_match = re.search(
            r"\.now-playing\.expanded\s+\.progress-container\s*\{(.*?)\}",
            portrait_css,
            re.DOTALL,
        )
        self.assertIsNotNone(seek_match, "Missing expanded progress-container block")
        self.assertIn("touch-action: none;", seek_match.group(1))

    def test_miniplayer_touchmove_prevents_scroll_without_translate_hijack(self):
        js = read_text("js/main.js")
        self.assertNotIn("runExpandSlideAnimation", js)
        self.assertNotIn("nowPlaying.style.transform =", js)
        self.assertIn('nowPlaying.addEventListener("touchmove"', js)
        self.assertIn("{passive: false}", js)
        self.assertIn("if (Math.abs(swipeDeltaY) > 6 && e.cancelable) e.preventDefault();", js)
        self.assertIn("window.innerWidth <= 750 && window.innerHeight > window.innerWidth", js)

    def test_search_keys_flush_pending_debounce_and_scroll_with_offset(self):
        main_js = read_text("js/main.js")
        self.assertIn("let pendingSearchFlush = null;", main_js)
        self.assertIn("pendingSearchFlush = executeFilter;", main_js)
        self.assertIn(
            'if ((e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Enter") && searchDebounceTimer && typeof pendingSearchFlush === \'function\')',
            main_js,
        )
        self.assertIn("pendingSearchFlush();", main_js)
        self.assertIn("function scrollSearchSelectionIntoView()", main_js)
        self.assertIn("window.isProgrammaticPlaylistScroll = true;", main_js)
        self.assertIn("getTrackListTopOffset", main_js)

    def test_search_result_click_upgrades_scroll_and_refreshes_virtual_tracks(self):
        playback_js = read_text("js/playback.js")
        self.assertIn('const wasSearchActive = !!(sInputPre && sInputPre.value.trim() !== "");', playback_js)
        self.assertIn(
            "if (wasSearchActive || (prevPlaylistView && prevPlaylistView !== targetPlaylist)) {",
            playback_js,
        )

        ui_js = read_text("js/ui.js")
        scroll_fn_match = re.search(
            r"function scrollToTrack\(.*?\n    \}\n",
            ui_js,
            re.DOTALL,
        )
        self.assertIsNotNone(scroll_fn_match, "Missing scrollToTrack in ui.js")
        scroll_body = scroll_fn_match.group(0)
        self.assertIn("requestAnimationFrame(() => {", scroll_body)
        raf_tail = scroll_body[scroll_body.find("requestAnimationFrame"):]
        self.assertIn("lastStartIndex = -1;", raf_tail)
        self.assertIn("renderVirtualTracks();", raf_tail)

    def test_stream_buffer_sync_updates_during_idle_and_on_stream_done(self):
        ui_js = read_text("js/ui.js")
        self.assertIn("function renderBufferBarsInternal()", ui_js)
        self.assertIn("function syncBufferProgressOnStream()", ui_js)
        self.assertIn("window.syncBufferProgressOnStream = syncBufferProgressOnStream;", ui_js)

        sync_match = re.search(
            r"function syncBufferProgressOnStream\(\)\s*\{(.*?)\n    \}",
            ui_js,
            re.DOTALL,
        )
        self.assertIsNotNone(sync_match, "Missing syncBufferProgressOnStream definition")
        sync_body = sync_match.group(1)
        self.assertIn("if (!isComplete && typeof window !== 'undefined' && window.isPlaybackUiIdle && (now - lastStreamBufferSyncTime) < 500)", sync_body)
        self.assertIn("renderBufferBarsInternal();", sync_body)

        upd_match = re.search(
            r"function updateBufferProgress\(\)\s*\{(.*?)\n    \}",
            ui_js,
            re.DOTALL,
        )
        self.assertIsNotNone(upd_match, "Missing updateBufferProgress definition")
        self.assertIn("if (typeof window !== 'undefined' && window.isPlaybackUiIdle) return;", upd_match.group(1))

        main_js = read_text("js/main.js")
        self.assertGreaterEqual(main_js.count("syncBufferProgressOnStream()"), 2)

    def test_modified_files_have_unix_lf_and_zero_emojis(self):
        emoji_re = re.compile(
            "[\U0001F300-\U0001FAFF\u2600-\u27BF\U0001F000-\U0001F02F]"
        )
        for rel in (
            "css/style.css",
            "js/ui.js",
            "js/playback.js",
            "js/main.js",
            "tests/test_miniplayer_search_buffer_fixes.py",
        ):
            raw = (YOUTUBE_DIR / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {rel}")
            text = raw.decode("utf-8")
            self.assertIsNone(emoji_re.search(text), f"Emoji found in {rel}")


if __name__ == "__main__":
    unittest.main()
