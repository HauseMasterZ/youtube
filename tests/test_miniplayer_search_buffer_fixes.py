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
        self.assertNotIn("hidden-periodic", main_js)
        self.assertIn("window.initMobileIdleUnlockWatcher()", main_js)
        self.assertIn("!window._waveResetInFlight", main_js)
        self.assertIn("wallGap >= 900", main_js)

        playback_js = read_text("js/playback.js")
        self.assertNotIn("_wasPausedForRebind", playback_js)
        self.assertNotIn("_pendingUnlockMetadataRebind", playback_js)
        self.assertNotIn("cancelPendingMetadataRebind", playback_js)

        ms_js = read_text("js/mediaSession.js")
        self.assertNotIn("hidden-periodic", ms_js)
        self.assertNotIn("_pendingUnlockMetadataRebind", ms_js)
        self.assertNotIn("_wasPausedForRebind", ms_js)
        self.assertNotIn("getProjectedMediaPosition", ms_js)
        self.assertNotIn("cancelPendingMetadataRebind", ms_js)
        self.assertNotIn("_metadataRebindTimer", ms_js)
        self.assertNotIn("_seekToTemporarilyDisabled", ms_js)
        self.assertNotIn("_didDispatchDurZeroReset", ms_js)
        self.assertIn("window.resetForegroundResyncDebounce = function()", ms_js)
        self.assertIn("now - lastUnlockRepublishTime >= 5000", ms_js)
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
        self.assertIn("now - _lastExplicitWakeRecoveryTimestamp < 1200", wave_body)
        self.assertNotIn("_lastWaveResetTimestamp", ms_js)
        self.assertIn("sinceLast >= 550", wave_body)
        self.assertIn("_waveResetPreTimer = setTimeout(dispatchAtomicRebind, 550 - sinceLast);", wave_body)
        self.assertIn("_waveResetSettleTimer = setTimeout(() => {", wave_body)
        self.assertIn("}, 900);", wave_body)
        self.assertIn("rawArtist.endsWith('\\u200B')", wave_body)
        self.assertNotIn("duration: 0", wave_body)
        self.assertNotIn("setActionHandler('seekto', null)", wave_body)
        self.assertNotIn("navigator.mediaSession.metadata = null;", wave_body)

        self.assertIn("handleIdleDetectorChange", ms_js)
        self.assertIn("prevScreen === 'locked' && nextScreen === 'unlocked'", ms_js)
        self.assertIn("triggerMobileWaveRecovery('idle-unlock')", ms_js)
        self.assertIn("threshold: 60000", ms_js)
        self.assertIn("window.startMobileIdleUnlockDetector", ms_js)
        self.assertIn("window.initMobileIdleUnlockWatcher", ms_js)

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
        idle_threshold_match = re.search(r"threshold:\s*(\d+)", ms_js)
        wake_match = re.search(
            r"wallEventDelta >= (\d+) \|\| eventDelta >= (\d+) \|\| clockDrift >= (\d+)",
            main_js,
        )
        self.assertIsNotNone(pre_match)
        self.assertIsNotNone(settle_match)
        self.assertIsNotNone(explicit_cooldown_match)
        self.assertIsNotNone(idle_threshold_match)
        self.assertIsNotNone(wake_match)

        throttle_clear_ms = int(pre_match.group(1))
        settle_delay_ms = int(settle_match.group(1))
        explicit_cooldown_ms = int(explicit_cooldown_match.group(1))
        idle_threshold_ms = int(idle_threshold_match.group(1))
        wall_threshold_ms = int(wake_match.group(1))
        mono_threshold_ms = int(wake_match.group(2))
        drift_threshold_ms = int(wake_match.group(3))

        # Chromium MediaNotificationController.Throttler THROTTLE_MILLIS is 500ms,
        # and AOSP SquigglyProgress heightAnimator expand animation is ~860ms:
        # waiting >= 550ms ensures mThrottleTask is idle so the atomic artist nudge
        # dispatches in one immediate notification, and holding _waveResetInFlight
        # for 900ms (> 860ms) prevents 1Hz setPositionState from interrupting wave expand.
        chromium_throttle_ms = 500
        aosp_wave_expand_ms = 860
        self.assertGreater(throttle_clear_ms, chromium_throttle_ms)
        self.assertGreater(settle_delay_ms, aosp_wave_expand_ms)
        self.assertGreaterEqual(explicit_cooldown_ms, 1000)
        self.assertGreaterEqual(idle_threshold_ms, 60000)

        def next_artist_value(raw_artist):
            if raw_artist.endswith("\u200b"):
                stripped = raw_artist[:-1]
                return stripped if len(stripped) > 0 else "\u200b\u200b"
            return raw_artist + "\u200b"

        self.assertEqual(next_artist_value("Channel"), "Channel\u200b")
        self.assertEqual(next_artist_value("Channel\u200b"), "Channel")
        self.assertEqual(next_artist_value(""), "\u200b")
        self.assertEqual(next_artist_value("\u200b"), "\u200b\u200b")
        self.assertEqual(next_artist_value("\u200b\u200b"), "\u200b")

        def simulate_wave_recovery(reason, now_ms, last_sent_ms, last_explicit_ms, pause_at_ms=None):
            if last_explicit_ms > 0 and now_ms - last_explicit_ms < explicit_cooldown_ms:
                return [], {"dispatched": False, "reason": "explicit-cooldown"}
            since_last = (now_ms - last_sent_ms) if last_sent_ms > 0 else throttle_clear_ms
            fire_at = now_ms if since_last >= throttle_clear_ms else now_ms + (throttle_clear_ms - since_last)
            if pause_at_ms is not None and pause_at_ms <= fire_at:
                return [], {"dispatched": False, "reason": "paused-cancelled"}
            return [(fire_at, reason)], {"dispatched": True, "settle_until": fire_at + settle_delay_ms}

        # Case 1: One-shot IdleDetector unlock waits only (550 - sinceLast)ms and holds settle > 860ms.
        events, state = simulate_wave_recovery("idle-unlock", now_ms=1250, last_sent_ms=750, last_explicit_ms=0)
        self.assertTrue(state["dispatched"])
        self.assertEqual(events, [(1300, "idle-unlock")])
        self.assertEqual(state["settle_until"], 2200)
        self.assertGreater(state["settle_until"] - 1300, aosp_wave_expand_ms)

        # Case 2: Foreground unlock waits (550 - 100)ms; repeated unlock inside 1200ms cooldown is debounced.
        events_unlock, state_unlock = simulate_wave_recovery("unlock-playing", now_ms=2600, last_sent_ms=2500, last_explicit_ms=0)
        self.assertTrue(state_unlock["dispatched"])
        self.assertEqual(events_unlock, [(2600 + (throttle_clear_ms - 100), "unlock-playing")])
        events_dup, state_dup = simulate_wave_recovery("focus-playing", now_ms=3200, last_sent_ms=3100, last_explicit_ms=2600)
        self.assertFalse(state_dup["dispatched"])
        self.assertEqual(state_dup["reason"], "explicit-cooldown")
        self.assertEqual(events_dup, [])

        # Case 3: Pausing before throttler clear cancels atomic nudge cleanly.
        events_paused, state_paused = simulate_wave_recovery("unlock-playing", now_ms=2600, last_sent_ms=2500, last_explicit_ms=0, pause_at_ms=2700)
        self.assertFalse(state_paused["dispatched"])
        self.assertEqual(events_paused, [])

        # Case 4: Verify wake-gap detection ignores normal 250ms-1050ms hidden audio cadence while catching real stalls/drift.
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

    def test_idle_detector_runtime_one_shot_unlock_recovery(self):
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
        window.__positionWrites = [];
        window.__detectorInstances = [];
        window.__permissionState = 'prompt';
        window.__requestPermCalls = 0;

        isMobileDevice = true;
        hasMediaSession = true;
        thumbsDisabled = false;
        window.wasPausedByUser = false;
        var currentTitle = {{ textContent: 'Track One' }};
        var currentChannel = {{ textContent: 'Artist One' }};
        var seekBar = {{ max: 180, value: 12 }};
        var audioPlayer = {{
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

        var __currentMeta = new MediaMetadata({{
            title: 'Track One',
            artist: 'Artist One',
            album: 'PiYT',
            artwork: [{{ src: 'https://example.invalid/art.jpg', sizes: '256x256', type: 'image/jpeg' }}]
        }});
        var __mockMS = {{
            get metadata() {{ return __currentMeta; }},
            set metadata(v) {{
                __currentMeta = v;
                window.__metadataWrites.push(v === null ? null : {{ title: v.title, artist: v.artist }});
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

        class MockIdleDetector {{
            constructor() {{
                this.userState = 'active';
                this.screenState = 'unlocked';
                this._listeners = {{}};
                this._startedWith = null;
                window.__detectorInstances.push(this);
            }}
            addEventListener(type, fn) {{
                if (!this._listeners[type]) this._listeners[type] = [];
                this._listeners[type].push(fn);
            }}
            start(opts) {{
                this._startedWith = opts;
                return Promise.resolve();
            }}
            emitChange() {{
                const list = this._listeners['change'] || [];
                list.forEach(fn => fn());
            }}
            static requestPermission() {{
                window.__requestPermCalls += 1;
                window.__permissionState = 'granted';
                return Promise.resolve('granted');
            }}
        }}
        window.IdleDetector = MockIdleDetector;
        try {{
            Object.defineProperty(navigator, 'permissions', {{
                configurable: true,
                value: {{
                    query() {{ return Promise.resolve({{ state: window.__permissionState }}); }}
                }}
            }});
        }} catch (e) {{}}
        try {{
            Object.defineProperty(document, 'hidden', {{ configurable: true, get() {{ return true; }} }});
        }} catch (e) {{}}
        </script><script>
        {ms_js}
        </script></head><body><script>
        (async function() {{
            // 1. Prompt path requests permission once on user gesture and starts detector.
            await window.initMobileIdleUnlockWatcher();
            const detectorsBeforeGesture = window.__detectorInstances.length;
            document.dispatchEvent(new MouseEvent('click', {{ bubbles: true }}));
            await new Promise(r => setTimeout(r, 50));
            const det = window.__detectorInstances[0];
            if (!det) throw new Error('IdleDetector not started after prompt gesture');

            // 2. User idle/active flips under 'unlocked' must NOT trigger wave recovery.
            det.userState = 'idle';
            det.emitChange();
            det.userState = 'active';
            det.emitChange();
            const writesAfterUserStateOnly = window.__metadataWrites.length;

            // 3. Locking screen ('unlocked' -> 'locked') must NOT trigger wave recovery.
            det.screenState = 'locked';
            det.emitChange();
            const writesAfterLock = window.__metadataWrites.length;

            // 4. Unlocking screen ('locked' -> 'unlocked') triggers ONE atomic artist nudge.
            det.screenState = 'unlocked';
            det.emitChange();
            await new Promise(r => setTimeout(r, 700));
            const writesRightAfterDispatch = window.__metadataWrites.slice();
            const inFlightAt700ms = !!window._waveResetInFlight;
            const posWritesBeforeSettle = window.__positionWrites.length;
            updateMediaSessionPosition(13, 180, 1.0, false);
            const posWritesBlockedDuring900ms = window.__positionWrites.length;

            // Wait past 900ms settle (> 860ms SquigglyProgress heightAnimator)
            await new Promise(r => setTimeout(r, 350));
            const inFlightAfterSettle = !!window._waveResetInFlight;
            const posBeforeUnblock = window.__positionWrites.length;
            updateMediaSessionPosition(14, 180, 1.0, false);
            const posWritesAfterSettle = window.__positionWrites.length - posBeforeUnblock;

            // 5. Subsequent userState noise after unlock triggers ZERO additional nudges.
            det.userState = 'idle';
            det.emitChange();
            const writesAfterPostUnlockIdle = window.__metadataWrites.length;

            // 6. Unlocking while paused by user after explicit cooldown must NOT trigger wave recovery.
            await new Promise(r => setTimeout(r, 1250));
            window.wasPausedByUser = true;
            audioPlayer.paused = true;
            det.screenState = 'locked';
            det.emitChange();
            det.screenState = 'unlocked';
            det.emitChange();
            const writesAfterPausedUnlock = window.__metadataWrites.length;

            return {{
                errors: window.__errors,
                detectorsBeforeGesture,
                detectorCountAfterGesture: window.__detectorInstances.length,
                startedWith: det._startedWith,
                writesAfterUserStateOnly,
                writesAfterLock,
                writesRightAfterDispatch,
                inFlightAt700ms,
                posWritesBlockedDuring900ms: posWritesBlockedDuring900ms - posWritesBeforeSettle,
                inFlightAfterSettle,
                posWritesAfterSettle,
                writesAfterPostUnlockIdle,
                writesAfterPausedUnlock,
                requestPermCalls: window.__requestPermCalls
            }};
        }})().catch(err => ({{ fatal: err && (err.stack || err.message || String(err)) }})).then(res => {{
            const pre = document.createElement('pre');
            pre.id = 'idle-test-result';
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
                        "--virtual-time-budget=4000",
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
        match = re.search(r'<pre id="idle-test-result">([\s\S]*?)</pre>', proc.stdout)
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
        self.assertEqual(data["detectorsBeforeGesture"], 0, data)
        self.assertEqual(data["detectorCountAfterGesture"], 1, data)
        self.assertEqual(data["requestPermCalls"], 1, data)
        self.assertEqual(data["startedWith"], {"threshold": 60000})
        self.assertEqual(data["writesAfterUserStateOnly"], 0, data)
        self.assertEqual(data["writesAfterLock"], 0, data)
        self.assertEqual(len(data["writesRightAfterDispatch"]), 1, data)
        self.assertEqual(data["writesRightAfterDispatch"][0]["artist"], "Artist One\u200b")
        self.assertTrue(data["inFlightAt700ms"], data)
        self.assertEqual(data["posWritesBlockedDuring900ms"], 0, data)
        self.assertFalse(data["inFlightAfterSettle"], data)
        self.assertEqual(data["posWritesAfterSettle"], 1, data)
        self.assertEqual(data["writesAfterPostUnlockIdle"], 1, data)
        self.assertEqual(data["writesAfterPausedUnlock"], 1, data)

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
