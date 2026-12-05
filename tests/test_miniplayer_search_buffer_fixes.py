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
        self.assertIn("if ((Math.abs(swipeDeltaY) > 6 || (touchStartedOnExpandedArt && Math.abs(swipeDeltaX) > 6)) && e.cancelable)", js)
        self.assertIn("window.innerWidth <= 750 && window.innerHeight > window.innerWidth", js)

    def test_expanded_album_art_and_hint_horizontal_swipe_scope(self):
        css = read_text("css/style.css")
        portrait_css = css[css.find("@media (max-width: 750px) and (orientation: portrait)"):]
        self.assertRegex(
            portrait_css,
            r"\.now-playing\.expanded\s+#album-art-container[\s\S]*?touch-action:\s*none;",
        )
        self.assertRegex(
            portrait_css,
            r"\.now-playing\.expanded\s+#thumb-toggle-hint\s*\{[^}]*touch-action:\s*none;",
        )
        self.assertRegex(
            portrait_css,
            r"\.now-playing\.expanded\s+#album-art-image\s*\{[^}]*-webkit-user-drag:\s*none;[^}]*touch-action:\s*none;",
        )

        js = read_text("js/main.js")
        self.assertIn("function triggerTrackNavigation(direction)", js)
        self.assertIn("function isExpandedArtSwipeTarget(target)", js)

        helper_match = re.search(
            r"function isExpandedArtSwipeTarget\(target\)\s*\{(.*?)\n    \}",
            js,
            re.DOTALL,
        )
        self.assertIsNotNone(helper_match, "Missing isExpandedArtSwipeTarget helper")
        helper_body = helper_match.group(1)
        self.assertIn('nowPlaying.classList.contains("expanded")', helper_body)
        self.assertIn("thumbsDisabled || albumArtContainer.classList.contains(\"no-art\")", helper_body)
        self.assertIn("return Boolean(target.closest('#thumb-toggle-hint'));", helper_body)
        self.assertIn("return Boolean(target.closest('#album-art-container'));", helper_body)

        self.assertIn("touchStartedOnExpandedArt = isExpandedArtSwipeTarget(e.target);", js)
        self.assertIn(
            "if (touchStartedOnExpandedArt && absX >= 40 && absX > Math.max(absY, clientAbsY) * 1.2 && elapsed < 1200)",
            js,
        )
        self.assertIn("triggerTrackNavigation(deltaX < 0 ? 'next' : 'prev');", js)
        self.assertIn("else if (!touchStartedOnControl && absY > absX &&", js)
        self.assertIn("if (Date.now() - lastArtSwipeHandledAt < 400) return;", js)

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

    def test_mobile_unlock_1hz_cadence_and_honest_stalegap(self):
        ms_js = read_text("js/mediaSession.js")
        ts_match = re.search(
            r"window\.getLastPositionTimestamp\s*=\s*function\(\)\s*\{(.*?)\};",
            ms_js,
            re.DOTALL,
        )
        self.assertIsNotNone(ts_match, "Missing getLastPositionTimestamp in mediaSession.js")
        ts_body = ts_match.group(1)
        self.assertIn("if (typeof isMobileDevice !== 'undefined' && isMobileDevice)", ts_body)
        self.assertIn("return _lastSentTimestamp;", ts_body)
        self.assertIn("return Math.max(_lastSentTimestamp, _lastPositionCheckTimestamp);", ts_body)

        drift_match = re.search(
            r"if\s*\(drift\s*<=\s*1\.5\)\s*\{(.*?)\}",
            ms_js,
            re.DOTALL,
        )
        self.assertIsNotNone(drift_match, "Missing drift <= 1.5 block in mediaSession.js")
        self.assertIn("if (!isMobile)", drift_match.group(1))
        self.assertIn("const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);", ms_js)

    def test_unlock_and_resume_zero_metadata_churn_and_clean_wake_cadence(self):
        dom_js = read_text("js/dom.js")
        self.assertNotIn("_wasPausedForRebind", dom_js)
        self.assertNotIn("_pendingUnlockMetadataRebind", dom_js)
        self.assertIn(
            "if (this._isBufferStalled && !this.active.paused && !this.active.seeking && !window.wasPausedByUser && ct > this.lastKnownTime && this.active.readyState >= 3)",
            dom_js,
        )

        main_js = read_text("js/main.js")
        self.assertNotIn("_pendingUnlockMetadataRebind", main_js)
        self.assertNotIn("_wasPausedForRebind", main_js)
        self.assertNotIn("dispatchHiddenMobilePosition", main_js)
        self.assertNotIn("wallGap >= 240", main_js)
        self.assertIn("window.resetForegroundResyncDebounce", main_js)
        self.assertIn("lastTimeupdateWall", main_js)
        self.assertIn("wallEventDelta >= 450", main_js)
        self.assertIn("wallGap >= 850", main_js)
        self.assertIn("wallGap >= 900", main_js)

        playback_js = read_text("js/playback.js")
        self.assertNotIn("_wasPausedForRebind", playback_js)
        self.assertNotIn("_pendingUnlockMetadataRebind", playback_js)
        self.assertNotIn("cancelPendingMetadataRebind", playback_js)

        ms_js = read_text("js/mediaSession.js")
        self.assertNotIn("_pendingUnlockMetadataRebind", ms_js)
        self.assertNotIn("_wasPausedForRebind", ms_js)
        self.assertNotIn("getProjectedMediaPosition", ms_js)
        self.assertNotIn("cancelPendingMetadataRebind", ms_js)
        self.assertNotIn("_metadataRebindTimer", ms_js)
        self.assertIn("window.resetForegroundResyncDebounce = function()", ms_js)
        self.assertIn("now - lastUnlockRepublishTime >= 5000", ms_js)

        repub_match = re.search(
            r"function republishMediaMetadata\(\)\s*\{([\s\S]*?)\n\s{4}\}\n\s{4}window\.republishMediaMetadata",
            ms_js,
        )
        self.assertIsNotNone(repub_match)
        self.assertNotIn("setTimeout", repub_match.group(1))
        self.assertIn("const isMetadataKeyMatch", repub_match.group(1))

        should_match = re.search(
            r"function shouldRepublishMetadata\(reason\)\s*\{([\s\S]*?)\n\s{4}\}\n\s{4}window\.shouldRepublishMetadata",
            ms_js,
        )
        self.assertIsNotNone(should_match)
        self.assertNotIn("_pendingUnlockMetadataRebind", should_match.group(1))

    def test_modified_files_have_unix_lf_and_zero_emojis(self):
        emoji_re = re.compile(
            "[\U0001F300-\U0001FAFF\u2600-\u27BF\U0001F000-\U0001F02F]"
        )
        for rel in (
            "css/style.css",
            "js/dom.js",
            "js/ui.js",
            "js/playback.js",
            "js/main.js",
            "js/mediaSession.js",
            "tests/test_miniplayer_search_buffer_fixes.py",
        ):
            raw = (YOUTUBE_DIR / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {rel}")
            text = raw.decode("utf-8")
            self.assertIsNone(emoji_re.search(text), f"Emoji found in {rel}")


if __name__ == "__main__":
    unittest.main()
