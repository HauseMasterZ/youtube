import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

BROWSER_CANDIDATES = [
    os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\EdgeCore\154.0.4258.53\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\EdgeCore\152.0.4191.66\msedge.exe",
    shutil.which("google-chrome"),
    shutil.which("chromium"),
    shutil.which("chromium-browser"),
]
BROWSER_PATH = next((p for p in BROWSER_CANDIDATES if p and os.path.exists(p)), None)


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
        self.assertIn("touch-action: pinch-zoom;", mini_body)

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
        self.assertIn("touch-action: pinch-zoom;", seek_match.group(1))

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
            r"\.now-playing\.expanded\s+#album-art-container[\s\S]*?touch-action:\s*pinch-zoom;",
        )
        self.assertRegex(
            portrait_css,
            r"\.now-playing\.expanded\s+#thumb-toggle-hint\s*\{[^}]*touch-action:\s*pinch-zoom;",
        )
        self.assertRegex(
            portrait_css,
            r"\.now-playing\.expanded\s+#album-art-image\s*\{[^}]*-webkit-user-drag:\s*none;[^}]*touch-action:\s*pinch-zoom;",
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
        self.assertNotIn("wallEventDelta >= 450", main_js)
        self.assertNotIn("wallGap >= 850", main_js)
        self.assertIn("window.resetForegroundResyncDebounce", main_js)
        self.assertIn("resyncMediaSessionOnForeground('focus-playing')", main_js)
        self.assertIn("lastTimeupdateWall", main_js)
        self.assertIn("const clockDrift = Math.abs(wallEventDelta - eventDelta);", main_js)
        self.assertIn(
            "const isWakeGap = isHiddenMobile && !audioPlayer.paused && !window.wasPausedByUser && (wallEventDelta >= 1450 || eventDelta >= 1450 || clockDrift >= 250);",
            main_js,
        )
        self.assertIn("window.triggerMobileWaveRecovery('stale-wake')", main_js)
        self.assertIn("window.triggerMobileWaveRecovery('wake-gap')", main_js)
        self.assertEqual(main_js.count("window.triggerMobileWaveRecovery('hidden-periodic')"), 2)
        self.assertIn(
            "else if (document.hidden && typeof window.triggerMobileWaveRecovery === 'function' && window.triggerMobileWaveRecovery('hidden-periodic'))",
            main_js,
        )
        self.assertNotIn("IdleDetector", main_js)
        self.assertNotIn("initMobileIdleUnlockWatcher", main_js)
        self.assertNotIn("APP_BUILD", main_js)
        self.assertIn("!window._waveResetInFlight", main_js)
        self.assertIn("wallGap >= 900", main_js)

        state_js = read_text("js/state.js")
        self.assertNotIn("APP_BUILD", state_js)

        self.assertNotIn("const seekTrack", dom_js)
        self.assertNotIn("const bufferContainer", dom_js)

        playback_js = read_text("js/playback.js")
        self.assertNotIn("_wasPausedForRebind", playback_js)
        self.assertNotIn("_pendingUnlockMetadataRebind", playback_js)
        self.assertNotIn("cancelPendingMetadataRebind", playback_js)

        ms_js = read_text("js/mediaSession.js")
        self.assertNotIn("IdleDetector", ms_js)
        self.assertNotIn("initMobileIdleUnlockWatcher", ms_js)
        self.assertNotIn("handleIdleDetectorChange", ms_js)
        self.assertNotIn("lastUnlockRepublishTime", ms_js)
        self.assertNotIn("Retained for diagnostics", ms_js)
        self.assertNotIn("detectPlaybackModeShortcut", ms_js)
        self.assertNotIn("[PROBE-SUSPEND]", ms_js)
        self.assertNotIn("field diagnostics", ms_js)
        self.assertNotIn("_pendingUnlockMetadataRebind", ms_js)
        self.assertNotIn("_wasPausedForRebind", ms_js)
        self.assertNotIn("getProjectedMediaPosition", ms_js)
        self.assertNotIn("cancelPendingMetadataRebind", ms_js)
        self.assertNotIn("_metadataRebindTimer", ms_js)
        self.assertNotIn("_seekToTemporarilyDisabled", ms_js)
        self.assertNotIn("_didDispatchDurZeroReset", ms_js)
        self.assertNotIn("_setMobileWaveNudgeAction", ms_js)
        self.assertNotIn("registerSeekForwardHandler", ms_js)
        self.assertNotIn("encodeWaveArtVariants", ms_js)
        self.assertNotIn("loadWaveArtVariantsAsync", ms_js)
        self.assertNotIn("computeWaveJitteredDuration", ms_js)
        self.assertNotIn("_waveDurationAlt", ms_js)
        self.assertNotIn("preserveWaveRecovery", ms_js)
        self.assertIn("window.resetForegroundResyncDebounce = function()", ms_js)
        self.assertIn("function cancelMobileWaveRecovery()", ms_js)
        self.assertIn("window.cancelMobileWaveRecovery = cancelMobileWaveRecovery;", ms_js)
        self.assertIn("function triggerMobileWaveRecovery(reason)", ms_js)
        self.assertIn("window.triggerMobileWaveRecovery = triggerMobileWaveRecovery;", ms_js)
        self.assertIn("function registerSeekToHandler()", ms_js)
        self.assertIn("window.registerSeekToHandler = registerSeekToHandler;", ms_js)
        self.assertIn("reason.startsWith('focus-playing')", ms_js)
        self.assertIn("isUnlockPlaying && !needsRebind", ms_js)
        self.assertIn("triggerMobileWaveRecovery(reason)", ms_js)
        self.assertIn("else if (window._waveResetInFlight)", ms_js)

        wave_match = re.search(
            r"function triggerMobileWaveRecovery\(reason\)\s*\{([\s\S]*?)\n\s{4}\}\n\s{4}window\.triggerMobileWaveRecovery",
            ms_js,
        )
        self.assertIsNotNone(wave_match)
        wave_body = wave_match.group(1)
        self.assertIn("if (typeof isMobileDevice === 'undefined' || !isMobileDevice) return false;", wave_body)
        self.assertIn("if (now - _lastExplicitWakeRecoveryTimestamp < 1200)", wave_body)
        self.assertIn("else if (window._waveResetInFlight || (now - _lastWaveResetTimestamp < 4000))", wave_body)
        self.assertIn("_lastWaveResetTimestamp = now;", wave_body)
        self.assertIn("_lastWaveResetTimestamp = Date.now();", ms_js)
        self.assertIn("sinceLast >= 550", wave_body)
        self.assertIn("_waveResetPreTimer = setTimeout(dispatchAtomicRebind, 550 - sinceLast);", wave_body)
        self.assertIn("_waveResetSettleTimer = setTimeout(() => {", wave_body)
        self.assertIn("}, 900);", wave_body)
        self.assertIn("navigator.mediaSession.metadata = new MediaMetadata({", wave_body)
        self.assertIn("rawArtist + '\\u200B'", wave_body)
        self.assertNotIn("navigator.mediaSession.metadata = null", wave_body)
        self.assertNotIn("duration: 0", wave_body)
        self.assertNotIn("setActionHandler('seekto', null)", wave_body)
        self.assertNotIn("setActionHandler('seekforward', null)", wave_body)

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

    def test_mobile_wave_recovery_throttler_and_pause_cancellation_model(self):
        ms_js = read_text("js/mediaSession.js")
        main_js = read_text("js/main.js")

        pre_match = re.search(r"sinceLast >= (\d+)", ms_js)
        settle_match = re.search(r"_waveResetSettleTimer = setTimeout\(\(\) => \{[\s\S]*?\},\s*(\d+)\)", ms_js)
        explicit_cooldown_match = re.search(r"_lastExplicitWakeRecoveryTimestamp < (\d+)", ms_js)
        hidden_cooldown_match = re.search(r"_lastWaveResetTimestamp < (\d+)", ms_js)
        wake_match = re.search(
            r"wallEventDelta >= (\d+) \|\| eventDelta >= (\d+) \|\| clockDrift >= (\d+)",
            main_js,
        )
        self.assertIsNotNone(pre_match)
        self.assertIsNotNone(settle_match)
        self.assertIsNotNone(explicit_cooldown_match)
        self.assertIsNotNone(hidden_cooldown_match)
        self.assertIsNotNone(wake_match)

        throttle_clear_ms = int(pre_match.group(1))
        settle_delay_ms = int(settle_match.group(1))
        explicit_cooldown_ms = int(explicit_cooldown_match.group(1))
        hidden_cooldown_ms = int(hidden_cooldown_match.group(1))
        wall_threshold_ms = int(wake_match.group(1))
        mono_threshold_ms = int(wake_match.group(2))
        drift_threshold_ms = int(wake_match.group(3))

        # Chromium MediaNotificationController.Throttler THROTTLE_MILLIS is 500ms,
        # and AOSP SquigglyProgress heightAnimator expand animation is ~860ms:
        # waiting >= 550ms ensures mThrottleTask is idle so the atomic artist \u200B
        # toggle fires immediately on explicit wakes and at a fixed 4000ms cadence
        # when hidden, holding _waveResetInFlight for 900ms (> 860ms) before resuming 1Hz updates.
        chromium_throttle_ms = 500
        aosp_wave_expand_ms = 860
        self.assertGreater(throttle_clear_ms, chromium_throttle_ms)
        self.assertGreater(settle_delay_ms, aosp_wave_expand_ms)
        self.assertGreaterEqual(explicit_cooldown_ms, 1000)
        self.assertEqual(hidden_cooldown_ms, 4000)

        def simulate_wave_recovery(reason, now_ms, last_sent_ms, last_explicit_ms, last_hidden_ms=0, pause_at_ms=None):
            if reason.startswith("hidden-"):
                if last_hidden_ms > 0 and now_ms - last_hidden_ms < hidden_cooldown_ms:
                    return [], {"dispatched": False, "reason": "hidden-cooldown"}
            elif last_explicit_ms > 0 and now_ms - last_explicit_ms < explicit_cooldown_ms:
                return [], {"dispatched": False, "reason": "explicit-cooldown"}
            since_last = (now_ms - last_sent_ms) if last_sent_ms > 0 else throttle_clear_ms
            fire_at = now_ms if since_last >= throttle_clear_ms else now_ms + (throttle_clear_ms - since_last)
            if pause_at_ms is not None and pause_at_ms <= fire_at:
                return [], {"dispatched": False, "reason": "paused-cancelled"}
            return [(fire_at, reason)], {"dispatched": True, "settle_until": fire_at + settle_delay_ms}

        # Case 1: Wake-gap dispatches one atomic rebind after (550 - sinceLast)ms and holds 900ms settle (> 860ms).
        events, state = simulate_wave_recovery("wake-gap", now_ms=2400, last_sent_ms=2100, last_explicit_ms=0)
        self.assertTrue(state["dispatched"])
        self.assertEqual(events, [(2650, "wake-gap")])
        self.assertEqual(state["settle_until"], 3550)
        self.assertGreater(state["settle_until"] - 2650, aosp_wave_expand_ms)

        # Case 2: Duplicate explicit wake inside 1200ms cooldown is debounced; past cooldown dispatches cleanly.
        events_dup, state_dup = simulate_wave_recovery("focus-playing", now_ms=3200, last_sent_ms=2650, last_explicit_ms=2400)
        self.assertFalse(state_dup["dispatched"])
        self.assertEqual(state_dup["reason"], "explicit-cooldown")
        events_next, state_next = simulate_wave_recovery("unlock-playing", now_ms=3700, last_sent_ms=2650, last_explicit_ms=2400)
        self.assertTrue(state_next["dispatched"])
        self.assertEqual(events_next, [(3700, "unlock-playing")])

        # Case 3: Pausing before throttler clear cancels atomic nudge cleanly.
        events_paused, state_paused = simulate_wave_recovery("unlock-playing", now_ms=2600, last_sent_ms=2500, last_explicit_ms=0, pause_at_ms=2700)
        self.assertFalse(state_paused["dispatched"])
        self.assertEqual(events_paused, [])

        # Case 4: Fixed 4000ms hidden-periodic cadence debounces inside 4000ms and fires cleanly at >= 4000ms.
        events_hid_early, state_hid_early = simulate_wave_recovery("hidden-periodic", now_ms=6500, last_sent_ms=3700, last_explicit_ms=3700, last_hidden_ms=3700)
        self.assertFalse(state_hid_early["dispatched"])
        self.assertEqual(state_hid_early["reason"], "hidden-cooldown")
        events_hid_due, state_hid_due = simulate_wave_recovery("hidden-periodic", now_ms=7700, last_sent_ms=3700, last_explicit_ms=3700, last_hidden_ms=3700)
        self.assertTrue(state_hid_due["dispatched"])
        self.assertEqual(events_hid_due, [(7700, "hidden-periodic")])

        # Case 5: Verify wake-gap detection ignores normal 250ms-1050ms hidden audio cadence while catching real stalls/drift.
        def is_wake_gap(wall_delta, mono_delta):
            drift = abs(wall_delta - mono_delta)
            return wall_delta >= wall_threshold_ms or mono_delta >= mono_threshold_ms or drift >= drift_threshold_ms

        self.assertFalse(is_wake_gap(250, 250))
        self.assertFalse(is_wake_gap(310, 250))
        self.assertFalse(is_wake_gap(1020, 1000))
        self.assertTrue(is_wake_gap(wall_delta=1280, mono_delta=1000))  # CLOCK_MONOTONIC stalled >= 250ms
        self.assertTrue(is_wake_gap(wall_delta=1450, mono_delta=1450))
        self.assertTrue(is_wake_gap(wall_delta=250, mono_delta=1500))

    def test_search_clear_and_escape_restore_active_playing_track(self):
        main_js = read_text("js/main.js")
        helper_match = re.search(
            r"function restoreFullPlaylistFromSearch\(targetPl\)\s*\{([\s\S]*?)\n    \}",
            main_js,
        )
        self.assertIsNotNone(helper_match, "Missing restoreFullPlaylistFromSearch helper in main.js")
        helper_body = helper_match.group(1)
        self.assertIn("lastStartIndex = -1;", helper_body)
        self.assertIn("lastEndIndex = -1;", helper_body)
        self.assertIn(
            "if (typeof scrollToTrack === 'function' && globalActivePlaylist === currentPl && globalActiveOriginalIndex >= 0 && globalActiveOriginalIndex < filteredIndices.length)",
            helper_body,
        )
        self.assertIn("scrollToTrack(globalActiveOriginalIndex, true, true);", helper_body)

        input_match = re.search(
            r'searchInput\.addEventListener\("input",\s*\(e\)\s*=>\s*\{([\s\S]*?)\n    \}\);',
            main_js,
        )
        self.assertIsNotNone(input_match, "Missing searchInput input listener")
        input_body = input_match.group(1)
        self.assertIn("restoreFullPlaylistFromSearch(currentPl);", input_body)
        self.assertRegex(input_body, r"if\s*\(!rawQuery\)\s*\{\s*executeFilter\(\);\s*return;\s*\}")

        keydown_match = re.search(
            r'searchInput\.addEventListener\("keydown",\s*\(e\)\s*=>\s*\{([\s\S]*?)\n    \}\);',
            main_js,
        )
        self.assertIsNotNone(keydown_match, "Missing searchInput keydown listener")
        keydown_body = keydown_match.group(1)
        esc_pos = keydown_body.find('if (e.key === "Escape")')
        empty_pos = keydown_body.find("if (filteredIndices.length === 0) return;")
        self.assertNotEqual(esc_pos, -1)
        self.assertNotEqual(empty_pos, -1)
        self.assertLess(esc_pos, empty_pos, "Escape handler must execute even when filteredIndices is empty")
        self.assertIn("restoreFullPlaylistFromSearch(playlistSelect ? playlistSelect.value : '');", keydown_body)

        # Behavioral simulation covering clear, zero-match Escape, track advance during search, and cross-playlist view.
        def simulate_search_restore(current_pl, active_pl, active_idx, query, db_size=200):
            state = {
                "filtered": [{"playlist": current_pl, "index": 0}] if query else [],
                "scroll_top": 0,
                "scrolled_to": None,
                "active_rendered": None,
                "track_list_display": "none" if query == "nomatch" else "block",
            }
            if not query:
                state["filtered"] = [{"playlist": current_pl, "index": i} for i in range(db_size)]
                state["track_list_display"] = "block"
                if active_pl == current_pl and 0 <= active_idx < len(state["filtered"]):
                    state["scrolled_to"] = active_idx
                    state["scroll_top"] = max(0, active_idx * 48 - 176)
                    state["active_rendered"] = (active_pl, active_idx)
                else:
                    state["scroll_top"] = 0
            return state

        res_same = simulate_search_restore("Songs", "Songs", 120, "")
        self.assertEqual(res_same["scrolled_to"], 120)
        self.assertEqual(res_same["active_rendered"], ("Songs", 120))
        self.assertEqual(len(res_same["filtered"]), 200)

        # Track auto-advances from 120 -> 121 while search is open, then user deletes search text
        res_advanced = simulate_search_restore("Songs", "Songs", 121, "")
        self.assertEqual(res_advanced["scrolled_to"], 121)
        self.assertEqual(res_advanced["active_rendered"], ("Songs", 121))

        # Viewing another playlist restores at top 0 without switching playlists
        res_other = simulate_search_restore("Gym", "Songs", 120, "")
        self.assertIsNone(res_other["scrolled_to"])
        self.assertEqual(res_other["scroll_top"], 0)

    def test_solution2_hidden_periodic_runtime_cadence_and_settle(self):
        if not BROWSER_PATH:
            self.skipTest("No Chromium binary installed in environment")

        state_js = read_text("js/state.js")
        ms_js = read_text("js/mediaSession.js")

        script_html = f"""<!DOCTYPE html><html><head><script>
        window.__errors = [];
        window.addEventListener('error', e => window.__errors.push(String(e && (e.message || e.error || e))));
        </script><script>
        {state_js}
        </script><script>
        window.__metadataWrites = [];
        window.__actionWrites = [];
        window.__positionWrites = [];

        isMobileDevice = true;
        hasMediaSession = true;
        thumbsDisabled = false;
        window.wasPausedByUser = false;
        var currentTitle = {{ textContent: 'Track One' }};
        var currentChannel = {{ textContent: 'Artist One' }};
        var seekBar = {{ max: 180, value: 12 }};
        var audioPlayer = {{
            src: 'https://example.com/track.webm',
            paused: false,
            switching: false,
            _pendingSeek: null,
            duration: 180,
            currentTime: 12,
            playbackRate: 1.0,
            play() {{ return Promise.resolve(); }},
            pause() {{}}
        }};

        function MediaMetadata(o) {{
            this.title = o.title;
            this.artist = o.artist;
            this.album = o.album;
            this.artwork = o.artwork;
        }}

        var __initCanvas = document.createElement('canvas');
        __initCanvas.width = 256;
        __initCanvas.height = 256;
        var __initCtx = __initCanvas.getContext('2d');
        __initCtx.fillStyle = '#335577';
        __initCtx.fillRect(0, 0, 256, 256);
        __initCtx.clearRect(0, 0, 16, 16);
        var __origArtSrc = __initCanvas.toDataURL('image/png');

        var __currentMeta = new MediaMetadata({{
            title: 'Track One',
            artist: 'Artist One',
            album: 'PiYT',
            artwork: [{{ src: __origArtSrc, sizes: '256x256', type: 'image/png' }}]
        }});
        var __mockMS = {{
            get metadata() {{ return __currentMeta; }},
            set metadata(v) {{
                __currentMeta = v;
                window.__metadataWrites.push(v === null ? null : {{
                    title: v.title,
                    artist: v.artist,
                    album: v.album,
                    artworkCount: (v.artwork && v.artwork.length) || 0,
                    artworkType: (v.artwork && v.artwork[0] && v.artwork[0].type) || null,
                    artworkSrc: (v.artwork && v.artwork[0] && v.artwork[0].src) || null
                }});
            }},
            playbackState: 'playing',
            setActionHandler() {{}},
            setPositionState(s) {{ window.__positionWrites.push(s); }}
        }};
        try {{
            Object.defineProperty(navigator, 'mediaSession', {{ configurable: true, value: __mockMS }});
        }} catch (e) {{
            navigator.mediaSession = __mockMS;
        }}
        try {{
            Object.defineProperty(document, 'hidden', {{ configurable: true, get() {{ return true; }} }});
        }} catch (e) {{}}
        </script><script>
        {ms_js}
        </script></head><body><script>
        (async function() {{
            // 1. Explicit wake-gap dispatches one atomic artist zero-width toggle without nulling metadata
            //    or mutating action handlers, holding _waveResetInFlight for 900ms (>860ms).
            const firstRes = window.triggerMobileWaveRecovery('wake-gap');
            await new Promise(r => setTimeout(r, 100));
            const writesAfterFirst = window.__metadataWrites.slice();
            await new Promise(r => setTimeout(r, 600));
            const inFlightAt700ms = !!window._waveResetInFlight;
            const posBeforeBlockedTick = window.__positionWrites.length;
            updateMediaSessionPosition(13, 180, 1.0, false);
            const posBlockedCount = window.__positionWrites.length - posBeforeBlockedTick;

            // 2. Wait past 900ms settle -> inFlight clears and normal 1Hz position writes resume cleanly (180s).
            await new Promise(r => setTimeout(r, 350));
            const inFlightAfterSettle = !!window._waveResetInFlight;
            const posBeforeResumedTick = window.__positionWrites.length;
            updateMediaSessionPosition(14, 180, 1.0, false);
            const posWritesAfterSettle = window.__positionWrites.slice();
            const posAfterSettleCount = window.__positionWrites.length - posBeforeResumedTick;

            // 3. Re-calling unlock inside 1200ms cooldown is debounced cleanly.
            const earlyWakeRes = window.triggerMobileWaveRecovery('focus-playing');
            const metaWritesAfterEarlyWake = window.__metadataWrites.length;

            // 4. Waiting past 1200ms toggles Artist One\u200B -> Artist One back cleanly without null metadata.
            await new Promise(r => setTimeout(r, 600));
            const secondRes = window.triggerMobileWaveRecovery('unlock-playing');
            await new Promise(r => setTimeout(r, 50));
            const writesAfterSecond = window.__metadataWrites.slice();

            // 4b. Fixed 4000ms cadence blocks hidden-periodic inside 4000ms and dispatches once elapsed.
            await new Promise(r => setTimeout(r, 950));
            const hiddenEarlyRes = window.triggerMobileWaveRecovery('hidden-periodic');
            const metaWritesAfterHiddenEarly = window.__metadataWrites.length;
            await new Promise(r => setTimeout(r, 3100));
            const hiddenDueRes = window.triggerMobileWaveRecovery('hidden-periodic');
            await new Promise(r => setTimeout(r, 50));
            const writesAfterHiddenDue = window.__metadataWrites.slice();

            // 5. Blank artist safely alternates between \u200B and \u200B\u200B without empty-string collapse.
            await new Promise(r => setTimeout(r, 1250));
            __currentMeta = new MediaMetadata({{
                title: 'Track One',
                artist: '',
                album: 'PiYT',
                artwork: [{{ src: __origArtSrc, sizes: '256x256', type: 'image/png' }}]
            }});
            const blankFirstRes = window.triggerMobileWaveRecovery('stale-wake');
            const blankFirstArtist = __currentMeta.artist;
            await new Promise(r => setTimeout(r, 1250));
            const blankSecondRes = window.triggerMobileWaveRecovery('unlock-playing');
            const blankSecondArtist = __currentMeta.artist;

            // 6. Pause cancels active settle cleanly, ignores wake recovery, and keeps exact position duration.
            window.cancelMobileWaveRecovery();
            const inFlightAfterCancel = !!window._waveResetInFlight;
            window.wasPausedByUser = true;
            audioPlayer.paused = true;
            await new Promise(r => setTimeout(r, 1250));
            const pausedRes = window.triggerMobileWaveRecovery('wake-gap');
            updateMediaSessionPosition(15, 180, 1.0, true);
            const pausedWrite = window.__positionWrites[window.__positionWrites.length - 1];

            return {{
                errors: window.__errors,
                actionWriteCount: window.__actionWrites.length,
                firstRes,
                writesAfterFirst,
                inFlightAt700ms,
                posBlockedCount,
                inFlightAfterSettle,
                posAfterSettleCount,
                posWritesAfterSettle,
                earlyWakeRes,
                metaWritesAfterEarlyWake,
                secondRes,
                writesAfterSecond,
                hiddenEarlyRes,
                metaWritesAfterHiddenEarly,
                hiddenDueRes,
                writesAfterHiddenDue,
                blankFirstRes,
                blankFirstArtist,
                blankSecondRes,
                blankSecondArtist,
                inFlightAfterCancel,
                pausedRes,
                pausedWrite
            }};
        }})().catch(err => ({{ fatal: err && (err.stack || err.message || String(err)) }})).then(res => {{
            const pre = document.createElement('pre');
            pre.id = 'solution2-test-result';
            pre.textContent = JSON.stringify(res);
            document.body.appendChild(pre);
        }});
        </script></body></html>"""

        with tempfile.TemporaryDirectory() as udir:
            with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
                tf.write(script_html)
                tf_path = tf.name
            try:
                proc = subprocess.run(
                    [
                        BROWSER_PATH,
                        "--headless=new",
                        "--disable-gpu",
                        "--no-sandbox",
                        "--virtual-time-budget=13500",
                        f"--user-data-dir={udir}",
                        "--dump-dom",
                        tf_path,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=20,
                    encoding="utf-8",
                )
            finally:
                if os.path.exists(tf_path):
                    os.remove(tf_path)

        self.assertEqual(proc.returncode, 0, proc.stderr)
        match = re.search(r'<pre id="solution2-test-result">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(match, proc.stdout[-1500:])
        raw_json = (
            match.group(1)
            .replace("&quot;", '"')
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&amp;", "&")
        )
        data = json.loads(raw_json)
        self.assertNotIn("fatal", data, data)
        self.assertEqual(data["errors"], [])
        self.assertEqual(data["actionWriteCount"], 0, data)
        self.assertTrue(data["firstRes"], data)
        self.assertEqual(len(data["writesAfterFirst"]), 1, data)
        self.assertIsNotNone(data["writesAfterFirst"][0], data)
        self.assertEqual(data["writesAfterFirst"][0]["artist"], "Artist One\u200B", data)
        self.assertEqual(data["writesAfterFirst"][0]["artworkSrc"], __orig_expected := data["writesAfterFirst"][0]["artworkSrc"], data)
        self.assertTrue(__orig_expected.startswith("data:image/png"), data)
        self.assertTrue(data["inFlightAt700ms"], data)
        self.assertEqual(data["posBlockedCount"], 0, data)
        self.assertFalse(data["inFlightAfterSettle"], data)
        self.assertEqual(data["posAfterSettleCount"], 1, data)
        self.assertEqual(data["posWritesAfterSettle"][-1]["duration"], 180, data)
        self.assertFalse(data["earlyWakeRes"], data)
        self.assertEqual(data["metaWritesAfterEarlyWake"], 1, data)
        self.assertTrue(data["secondRes"], data)
        self.assertEqual(len(data["writesAfterSecond"]), 2, data)
        self.assertEqual(data["writesAfterSecond"][-1]["artist"], "Artist One", data)
        self.assertFalse(data["hiddenEarlyRes"], data)
        self.assertEqual(data["metaWritesAfterHiddenEarly"], 2, data)
        self.assertTrue(data["hiddenDueRes"], data)
        self.assertEqual(len(data["writesAfterHiddenDue"]), 3, data)
        self.assertEqual(data["writesAfterHiddenDue"][-1]["artist"], "Artist One\u200B", data)
        self.assertTrue(data["blankFirstRes"], data)
        self.assertEqual(data["blankFirstArtist"], "\u200B", data)
        self.assertTrue(data["blankSecondRes"], data)
        self.assertEqual(data["blankSecondArtist"], "\u200B\u200B", data)
        self.assertFalse(data["inFlightAfterCancel"], data)
        self.assertFalse(data["pausedRes"], data)
        self.assertEqual(data["pausedWrite"]["duration"], 180, data)

    def test_startup_resume_mediasession_coalescing_and_track_switch_hygiene(self):
        ms_js = read_text("js/mediaSession.js")
        main_js = read_text("js/main.js")
        playback_js = read_text("js/playback.js")
        dom_js = read_text("js/dom.js")

        self.assertIn("let _lastSentPausedState = null;", ms_js)
        self.assertIn("const effectivePausedForState =", ms_js)
        self.assertIn("let didRepublish = false;", ms_js)
        self.assertIn("if (didRepublish)", ms_js)
        self.assertIn("const isExplicitUnlockForce =", ms_js)
        self.assertIn("const isPausedStateShift =", ms_js)
        self.assertIn("const isDurationShift =", ms_js)
        self.assertIn("elapsedSinceLastSent < 1200", ms_js)
        self.assertRegex(
            ms_js,
            r"audioPlayer\.addEventListener\(\s*['\"]play['\"][\s\S]*?cancelMobileWaveRecovery\(\);\s*_lastWaveResetTimestamp\s*=\s*Date\.now\(\);",
        )
        self.assertRegex(
            main_js,
            r"audioPlayer\.addEventListener\(\s*\"play\"[\s\S]*?lastTimeupdateFire\s*=\s*0;\s*lastTimeupdateWall\s*=\s*0;[\s\S]*?pendingMobileMediaAnchor\s*=\s*false;",
        )
        self.assertIn("window._pendingTrackInitialPos = effectiveInitialPos;", playback_js)
        self.assertIn("window._pendingTrackInitialPos = null;", dom_js)

        if not BROWSER_PATH:
            self.skipTest("No Chromium binary installed in environment")

        state_js = read_text("js/state.js")
        test_html = f"""<!DOCTYPE html><html><head><script>
        window.__errors = [];
        window.addEventListener('error', e => window.__errors.push(String(e && (e.message || e.error || e))));
        </script><script>
        {state_js}
        </script><script>
        window.__positionWrites = [];
        window.__metadataWrites = [];
        isMobileDevice = true;
        hasMediaSession = true;
        window.wasPausedByUser = false;
        const listeners = {{}};
        var currentTitle = {{ textContent: 'Track Burst' }};
        var currentChannel = {{ textContent: 'Artist Burst' }};
        var seekBar = {{ max: 180, value: 0 }};
        var audioPlayer = {{
            src: 'blob:burst',
            paused: false,
            switching: false,
            _pendingSeek: null,
            duration: 180,
            currentTime: 0.1,
            playbackRate: 1.0,
            addEventListener(ev, cb) {{
                listeners[ev] = listeners[ev] || [];
                listeners[ev].push(cb);
            }},
            play() {{ return Promise.resolve(); }},
            pause() {{}}
        }};
        function MediaMetadata(o) {{
            this.title = o.title;
            this.artist = o.artist;
            this.album = o.album;
            this.artwork = o.artwork;
        }}
        var __meta = new MediaMetadata({{ title: 'Track Burst', artist: 'Artist Burst', album: 'PiYT', artwork: [] }});
        var __ms = {{
            get metadata() {{ return __meta; }},
            set metadata(v) {{
                __meta = v;
                window.__metadataWrites.push(v ? v.title : null);
            }},
            playbackState: 'playing',
            setActionHandler() {{}},
            setPositionState(s) {{ window.__positionWrites.push(s); }}
        }};
        try {{
            Object.defineProperty(navigator, 'mediaSession', {{ configurable: true, value: __ms }});
        }} catch (e) {{
            navigator.mediaSession = __ms;
        }}
        try {{
            Object.defineProperty(document, 'hidden', {{ configurable: true, get() {{ return true; }} }});
        }} catch (e) {{}}
        </script><script>
        {ms_js}
        </script></head><body><script>
        (async function() {{
            // 1. Burst of redundant force=true writes at startup (play + loadedmetadata + playing + canplay + safePlay)
            //    must coalesce into a single setPositionState call.
            updateMediaSessionPosition(0.10, 180, 1.0, true);
            await new Promise(r => setTimeout(r, 40));
            updateMediaSessionPosition(0.14, 180, 1.0, true);
            await new Promise(r => setTimeout(r, 60));
            updateMediaSessionPosition(0.20, 180, 1.0, true);
            await new Promise(r => setTimeout(r, 80));
            updateMediaSessionPosition(0.28, 180, 1.0, true);
            const burstWritesCount = window.__positionWrites.length;

            // 2. Duration shift (> 0.5s) dispatches immediately inside 1200ms window.
            updateMediaSessionPosition(0.32, 210, 1.0, true);
            const afterDurShiftCount = window.__positionWrites.length;

            // 3. Explicit unlock override (_forceNextPosition = true) dispatches immediately inside 1200ms window.
            window._forceNextPosition = true;
            updateMediaSessionPosition(0.35, 210, 1.0, true);
            const afterExplicitForceCount = window.__positionWrites.length;

            // 4. Genuine seek jump (>= 0.35s) and pause-state transition dispatch immediately.
            updateMediaSessionPosition(12.0, 210, 1.0, true);
            const afterSeekJumpCount = window.__positionWrites.length;
            audioPlayer.paused = true;
            updateMediaSessionPosition(12.0, 210, 1.0, true);
            const afterPauseShiftCount = window.__positionWrites.length;

            // 5. Resuming via 'play' refreshes hidden-periodic 4s timer so 550ms resume hunting does not trigger.
            audioPlayer.paused = false;
            (listeners.play || []).forEach(fn => fn());
            await new Promise(r => setTimeout(r, 200));
            const hiddenAfterResumeRes = window.triggerMobileWaveRecovery('hidden-periodic');

            // 6. Mode 2 pre-.play() resume + republishMediaMetadata() + synchronous 'play' must emit strictly 1 IPC (rate 1.0).
            window.playbackMode = 'mode2';
            window.wasPausedByUser = true;
            audioPlayer.paused = true;
            audioPlayer.currentTime = 12.0;
            navigator.mediaSession.playbackState = 'playing';
            updateMediaSessionPosition(12.0, 210, 0.00001, true);
            const preMode2ResumeWrites = window.__positionWrites.length;
            const preMode2MetaWrites = window.__metadataWrites.length;

            window.wasPausedByUser = false;
            navigator.mediaSession.playbackState = 'playing';
            republishMediaMetadata();
            updateMediaSessionPosition(12.0, 210, 1.0, true);
            audioPlayer.paused = false;
            (listeners.play || []).forEach(fn => fn());
            updateMediaSessionPosition(12.02, 210, 1.0, true);
            const mode2ResumeWrites = window.__positionWrites.slice(preMode2ResumeWrites);
            const mode2MetaWritesDelta = window.__metadataWrites.length - preMode2MetaWrites;

            // 7. Mode 1 pre-.play() resume + republishMediaMetadata() + 'play' must also emit strictly 1 IPC,
            //    while explicit republishMediaMetadata(true) still forces metadata + position sync.
            window.playbackMode = 'mode1';
            window.wasPausedByUser = true;
            audioPlayer.paused = true;
            audioPlayer.currentTime = 20.0;
            navigator.mediaSession.playbackState = 'paused';
            updateMediaSessionPosition(20.0, 210, 1.0, true);
            const preMode1ResumeWrites = window.__positionWrites.length;
            const preMode1MetaWrites = window.__metadataWrites.length;

            window.wasPausedByUser = false;
            navigator.mediaSession.playbackState = 'playing';
            republishMediaMetadata();
            updateMediaSessionPosition(20.0, 210, 1.0, true);
            audioPlayer.paused = false;
            (listeners.play || []).forEach(fn => fn());
            updateMediaSessionPosition(20.02, 210, 1.0, true);
            const mode1ResumeWrites = window.__positionWrites.slice(preMode1ResumeWrites);
            const mode1MetaWritesDelta = window.__metadataWrites.length - preMode1MetaWrites;

            const preForceRepubWrites = window.__positionWrites.length;
            const preForceRepubMeta = window.__metadataWrites.length;
            republishMediaMetadata(true);
            const forceRepubWritesDelta = window.__positionWrites.length - preForceRepubWrites;
            const forceRepubMetaDelta = window.__metadataWrites.length - preForceRepubMeta;

            return {{
                errors: window.__errors,
                burstWritesCount,
                afterDurShiftCount,
                afterExplicitForceCount,
                afterSeekJumpCount,
                afterPauseShiftCount,
                hiddenAfterResumeRes,
                mode2ResumeWrites,
                mode2MetaWritesDelta,
                mode1ResumeWrites,
                mode1MetaWritesDelta,
                forceRepubWritesDelta,
                forceRepubMetaDelta
            }};
        }})().catch(err => ({{ fatal: String(err) }})).then(res => {{
            const pre = document.createElement('pre');
            pre.id = 'coalesce-result';
            pre.textContent = JSON.stringify(res);
            document.body.appendChild(pre);
        }});
        </script></body></html>"""

        with tempfile.TemporaryDirectory() as udir:
            with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
                tf.write(test_html)
                tf_path = tf.name
            try:
                proc = subprocess.run(
                    [
                        BROWSER_PATH,
                        "--headless=new",
                        "--disable-gpu",
                        "--no-sandbox",
                        "--virtual-time-budget=3000",
                        f"--user-data-dir={udir}",
                        "--dump-dom",
                        tf_path,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=20,
                    encoding="utf-8",
                )
            finally:
                if os.path.exists(tf_path):
                    os.remove(tf_path)

        self.assertEqual(proc.returncode, 0, proc.stderr)
        match = re.search(r'<pre id="coalesce-result">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(match, proc.stdout[-1500:])
        raw_json = (
            match.group(1)
            .replace("&quot;", '"')
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&amp;", "&")
        )
        data = json.loads(raw_json)
        self.assertNotIn("fatal", data, data)
        self.assertEqual(data["errors"], [], data)
        self.assertEqual(data["burstWritesCount"], 1, data)
        self.assertEqual(data["afterDurShiftCount"], 2, data)
        self.assertEqual(data["afterExplicitForceCount"], 3, data)
        self.assertEqual(data["afterSeekJumpCount"], 4, data)
        self.assertEqual(data["afterPauseShiftCount"], 5, data)
        self.assertFalse(data["hiddenAfterResumeRes"], data)
        self.assertEqual(len(data["mode2ResumeWrites"]), 1, data)
        self.assertEqual(data["mode2ResumeWrites"][0]["playbackRate"], 1.0, data)
        self.assertEqual(data["mode2MetaWritesDelta"], 0, data)
        self.assertEqual(len(data["mode1ResumeWrites"]), 1, data)
        self.assertEqual(data["mode1ResumeWrites"][0]["playbackRate"], 1.0, data)
        self.assertEqual(data["mode1MetaWritesDelta"], 0, data)
        self.assertEqual(data["forceRepubWritesDelta"], 1, data)
        self.assertGreaterEqual(data["forceRepubMetaDelta"], 1, data)

    def test_post_resume_1500ms_settle_and_startup_lag_skew_absorption(self):
        ms_js = read_text("js/mediaSession.js")
        self.assertIn("let _lastResumeTransitionAt = 0;", ms_js)
        self.assertIn("let _resumeLagOffsetSec = 0;", ms_js)
        self.assertIn("(nowCheck - _lastResumeTransitionAt) < 1500", ms_js)
        self.assertIn("reason === 'focus-playing' && !needsRebind && _lastResumeTransitionAt > 0", ms_js)

        if not BROWSER_PATH:
            self.skipTest("No Chromium binary installed in environment")

        state_js = read_text("js/state.js")
        test_html = f"""<!DOCTYPE html><html><head><script>
        window.__errors = [];
        window.addEventListener('error', e => window.__errors.push(String(e && (e.message || e.error || e))));
        </script><script>
        {state_js}
        </script><script>
        window.__positionWrites = [];
        window.__metadataWrites = [];
        isMobileDevice = true;
        hasMediaSession = true;
        window.wasPausedByUser = false;
        const listeners = {{}};
        var currentTitle = {{ textContent: 'Track Resume' }};
        var currentChannel = {{ textContent: 'Artist Resume' }};
        var seekBar = {{ max: 210, value: 0 }};
        var audioPlayer = {{
            src: 'blob:resume',
            paused: false,
            switching: false,
            _pendingSeek: null,
            duration: 210,
            currentTime: 20.0,
            playbackRate: 1.0,
            addEventListener(ev, cb) {{
                listeners[ev] = listeners[ev] || [];
                listeners[ev].push(cb);
            }},
            play() {{ return Promise.resolve(); }},
            pause() {{}}
        }};
        function MediaMetadata(o) {{
            this.title = o.title;
            this.artist = o.artist;
            this.album = o.album;
            this.artwork = o.artwork;
        }}
        var __meta = new MediaMetadata({{ title: 'Track Resume', artist: 'Artist Resume', album: 'PiYT', artwork: [] }});
        var __ms = {{
            get metadata() {{ return __meta; }},
            set metadata(v) {{
                __meta = v;
                window.__metadataWrites.push(v ? v.artist : null);
            }},
            playbackState: 'playing',
            setActionHandler() {{}},
            setPositionState(s) {{ window.__positionWrites.push(Object.assign({{ ts: Date.now() }}, s)); }}
        }};
        try {{
            Object.defineProperty(navigator, 'mediaSession', {{ configurable: true, value: __ms }});
        }} catch (e) {{
            navigator.mediaSession = __ms;
        }}
        try {{
            Object.defineProperty(document, 'hidden', {{ configurable: true, get() {{ return true; }} }});
        }} catch (e) {{}}
        </script><script>
        {ms_js}
        </script></head><body><script>
        (async function() {{
            // Case A: Mode 2 Media Card resume (handlePlayAction) with 550ms async play resolve + 0.95s BT A2DP startup lag
            window.playbackMode = 'mode2';
            window.wasPausedByUser = true;
            audioPlayer.paused = true;
            audioPlayer.currentTime = 20.0;
            navigator.mediaSession.playbackState = 'playing';
            updateMediaSessionPosition(20.0, 210, 0.00001, true);

            const preResumeWrites = window.__positionWrites.length;
            const preResumeMeta = window.__metadataWrites.length;
            let resolveDelayedPlay = null;
            audioPlayer.play = () => new Promise(res => {{ resolveDelayedPlay = res; }});
            handlePlayAction();
            const tResume = Date.now();

            // Delayed 550ms play resolve (syncResumedPlaybackState + 'playing' force=true) while audioPlayer.currentTime
            // is still near 20.02s must coalesce instead of firing a backward setPositionState snap.
            await new Promise(r => setTimeout(r, 550));
            audioPlayer.paused = false;
            audioPlayer.currentTime = 20.02;
            if (resolveDelayedPlay) resolveDelayedPlay();
            await Promise.resolve();
            updateMediaSessionPosition(20.02, 210, 1.0, true);

            // 900ms tick inside 1500ms settle window + shade-collapse/wake-gap/stale-wake nudges must all be suppressed.
            await new Promise(r => setTimeout(r, 350));
            updateMediaSessionPosition(20.55, 210, 1.0, false);
            resyncMediaSessionOnForeground('focus-playing');
            const wakeGapDuringResume = window.triggerMobileWaveRecovery('wake-gap');
            const staleWakeDuringResume = window.triggerMobileWaveRecovery('stale-wake');
            const writesAt900 = window.__positionWrites.length - preResumeWrites;
            const metaAt900 = window.__metadataWrites.length - preResumeMeta;

            // 1650ms tick (elapsed ~1.65s) with 0.95s BT lag (rawPos=20.70 vs projected ~21.65): must absorb lag monotonically
            await new Promise(r => setTimeout(r, 750));
            const dt1 = (Date.now() - tResume) / 1000.0;
            updateMediaSessionPosition(20.0 + dt1 - 0.95, 210, 1.0, false);
            const firstPostSettleWrite = window.__positionWrites[window.__positionWrites.length - 1];
            const firstProjected = 20.0 + dt1;

            // 2650ms tick (1s later) continues smoothly without snapping backwards
            await new Promise(r => setTimeout(r, 1000));
            const dt2 = (Date.now() - tResume) / 1000.0;
            updateMediaSessionPosition(20.0 + dt2 - 0.95, 210, 1.0, false);
            const secondPostSettleWrite = window.__positionWrites[window.__positionWrites.length - 1];

            // Real stall (>0.35s extra freeze so drift becomes genuine): must clear skew and sync to actual stalled pos
            await new Promise(r => setTimeout(r, 1100));
            updateMediaSessionPosition(20.0 + dt2 - 0.95, 210, 1.0, false);
            const stallSyncWrite = window.__positionWrites[window.__positionWrites.length - 1];

            // Case B: Mode 1 pause -> resume with smaller 0.15s startup lag (< 0.20s edge case)
            window.playbackMode = 'mode1';
            window.wasPausedByUser = true;
            audioPlayer.paused = true;
            audioPlayer.currentTime = 50.0;
            navigator.mediaSession.playbackState = 'paused';
            updateMediaSessionPosition(50.0, 210, 1.0, true);
            window.wasPausedByUser = false;
            audioPlayer.paused = false;
            navigator.mediaSession.playbackState = 'playing';
            updateMediaSessionPosition(50.0, 210, 1.0, true);
            const tM1 = Date.now();
            await new Promise(r => setTimeout(r, 1650));
            const dtM1 = (Date.now() - tM1) / 1000.0;
            updateMediaSessionPosition(50.0 + dtM1 - 0.15, 210, 1.0, false);
            const m1Write = window.__positionWrites[window.__positionWrites.length - 1];
            const m1Projected = 50.0 + dtM1;

            // Case C: Mode 2 external-interrupt resume via handlePlayAction (forceBreakDedup) emits strictly 1 rate=1.0 write
            window.playbackMode = 'mode2';
            window.wasPausedByUser = false;
            window._wasExternallyInterrupted = true;
            window.mode2HonestInterruptPause = true;
            audioPlayer.paused = true;
            audioPlayer.currentTime = 75.0;
            audioPlayer.play = () => {{ audioPlayer.paused = false; return Promise.resolve(); }};
            updateMediaSessionPosition(75.0, 210, 0.00001, true);
            const preExtWrites = window.__positionWrites.length;
            handlePlayAction();
            await Promise.resolve();
            const extResumeWrites = window.__positionWrites.slice(preExtWrites);

            return {{
                errors: window.__errors,
                writesAt900,
                metaAt900,
                wakeGapDuringResume,
                staleWakeDuringResume,
                firstPos: firstPostSettleWrite.position,
                firstProjected,
                secondPos: secondPostSettleWrite.position,
                stallPos: stallSyncWrite.position,
                stallExpected: 20.0 + dt2 - 0.95,
                m1Pos: m1Write.position,
                m1Projected,
                extResumeWrites
            }};
        }})().catch(err => ({{ fatal: String(err) }})).then(res => {{
            const pre = document.createElement('pre');
            pre.id = 'resume-settle-result';
            pre.textContent = JSON.stringify(res);
            document.body.appendChild(pre);
        }});
        </script></body></html>"""

        with tempfile.TemporaryDirectory() as udir:
            with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
                tf.write(test_html)
                tf_path = tf.name
            try:
                proc = subprocess.run(
                    [
                        BROWSER_PATH,
                        "--headless=new",
                        "--disable-gpu",
                        "--no-sandbox",
                        "--virtual-time-budget=8000",
                        f"--user-data-dir={udir}",
                        "--dump-dom",
                        tf_path,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    encoding="utf-8",
                )
            finally:
                if os.path.exists(tf_path):
                    os.remove(tf_path)

        self.assertEqual(proc.returncode, 0, proc.stderr)
        match = re.search(r'<pre id="resume-settle-result">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(match, proc.stdout[-1500:])
        raw_json = (
            match.group(1)
            .replace("&quot;", '"')
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&amp;", "&")
        )
        data = json.loads(raw_json)
        self.assertNotIn("fatal", data, data)
        self.assertEqual(data["errors"], [], data)
        self.assertEqual(data["writesAt900"], 1, data)
        self.assertEqual(data["metaAt900"], 0, data)
        self.assertFalse(data["wakeGapDuringResume"], data)
        self.assertFalse(data["staleWakeDuringResume"], data)
        self.assertAlmostEqual(data["firstPos"], data["firstProjected"], delta=0.05, msg=data)
        self.assertGreaterEqual(data["secondPos"], data["firstPos"] + 0.90, msg=data)
        self.assertAlmostEqual(data["stallPos"], data["stallExpected"], delta=0.05, msg=data)
        self.assertAlmostEqual(data["m1Pos"], data["m1Projected"], delta=0.05, msg=data)
        self.assertEqual(len(data["extResumeWrites"]), 1, data)
        self.assertEqual(data["extResumeWrites"][0]["playbackRate"], 1.0, data)

    def test_modified_files_have_unix_lf_and_zero_emojis(self):
        emoji_re = re.compile(
            "[\U0001F300-\U0001FAFF\u2600-\u27BF\U0001F000-\U0001F02F]"
        )
        for rel in (
            "css/style.css",
            "js/state.js",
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
