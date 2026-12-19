import os
import re
import unittest


class TestRapidSkipColdStartAndRetryBorder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.css_path = os.path.join(base_dir, 'css', 'style.css')
        cls.ms_path = os.path.join(base_dir, 'js', 'mediaSession.js')
        cls.pb_path = os.path.join(base_dir, 'js', 'playback.js')
        cls.dom_path = os.path.join(base_dir, 'js', 'dom.js')
        cls.root_gemini_path = os.path.join(os.path.dirname(base_dir), 'GEMINI.md')

        with open(cls.css_path, 'r', encoding='utf-8') as f:
            cls.css_content = f.read()
        with open(cls.ms_path, 'r', encoding='utf-8') as f:
            cls.ms_content = f.read()
        with open(cls.pb_path, 'r', encoding='utf-8') as f:
            cls.pb_content = f.read()
        with open(cls.dom_path, 'r', encoding='utf-8') as f:
            cls.dom_content = f.read()
        with open(cls.root_gemini_path, 'r', encoding='utf-8') as f:
            cls.gemini_content = f.read()

    def test_retry_playlist_btn_border_only_fix(self):
        """#retry-playlist-btn declares ONLY a uniform solid border without changing other layout or visual rules."""
        match = re.search(r'#retry-playlist-btn\s*\{([^}]+)\}', self.css_content)
        self.assertIsNotNone(match, "#retry-playlist-btn rule missing in css/style.css")
        body = match.group(1).strip()
        self.assertEqual(body, 'border: 1px solid rgba(255, 255, 255, 0.22);')

    def test_toggle_playback_mode_guards_mid_switch_pause_and_defers_teardown(self):
        """togglePlaybackMode ignores transient switchTrack pauses and defers anchor teardown on Mode 1 switch mid-skip."""
        self.assertIn(
            '!((audioPlayer.switching || audioPlayer._playPending) && !window.wasPausedByUser)',
            self.ms_content,
        )
        self.assertIn('const deferAnchorTeardown = Boolean(', self.ms_content)
        self.assertIn("audioPlayer.addEventListener('playing', finishMode1Teardown, { once: true });", self.ms_content)
        self.assertIn('const isMidSwitch = Boolean(typeof audioPlayer !== \'undefined\' && audioPlayer && audioPlayer.switching);', self.ms_content)

    def test_rapid_skip_coalescing_and_single_position_commit(self):
        """executePlayback coalesces rapid skip bursts, guards async artwork by sequenceId, and emits single position write."""
        self.assertIn('SKIP_BURST_WINDOW_MS = 280;', self.pb_content)
        self.assertIn('SKIP_COALESCE_DELAY_MS = 140;', self.pb_content)
        self.assertIn('const isRapidSkipBurst = Boolean(!uiOnly && fromNextPrevSkip && lastRapidSkipAt > 0 && (nowSkip - lastRapidSkipAt) < SKIP_BURST_WINDOW_MS);', self.pb_content)
        self.assertIn('window._suppressPublishPosSync = true;', self.pb_content)
        self.assertIn('currentPlaybackSequence === sequenceId', self.pb_content)
        self.assertNotIn('navigator.mediaSession.setPositionState({\n                        duration: parsedDuration,', self.pb_content)
        self.assertIn('audioPlayer.switchTrack(audioUrl, Boolean(preventAutoplay || uiOnly || (isRapidSkipBurst && window.wasPausedByUser)), parsedDuration, resumePosition, hasMediaSession && parsedDuration > 0);', self.pb_content)
        # Ensure redundant thumbsDisabled !sqUrl fallback metadata write was removed
        self.assertNotIn('else if (!sqUrl && hasMediaSession && window.lastPublishedTrackKey === publishedKey', self.pb_content)
        # awaitPreloadFlush bounded with timeout
        self.assertIn('new Promise(resolve => setTimeout(resolve, 1500))', self.pb_content)

    def test_dom_switch_track_serialization_and_cold_start_hydration(self):
        """DualAudioPingPong serializes switchTrack, rehydrates empty cold-start buffers on play(), and bounds MSE/fetch waits."""
        self.assertIn('this._isSwitchCoroutineRunning = true;', self.dom_content)
        self.assertIn('this._lastExecutedUrl = url || \'\';', self.dom_content)
        self.assertIn('const isDifferentUrl = (this._lastExecutedUrl !== (url || \'\'));', self.dom_content)
        self.assertIn('const needsColdStartHydration = Boolean(', self.dom_content)
        self.assertIn('this._resolveMseReady = finishMseReady;', self.dom_content)
        self.assertIn("this._mediaSource.addEventListener('sourceclose'", self.dom_content)
        self.assertIn("this._mediaSource.addEventListener('error'", self.dom_content)
        self.assertIn('_waitForUpdate(timeoutMs = 2000)', self.dom_content)
        self.assertIn('const tId = setTimeout(finish, 2500);', self.dom_content)
        self.assertIn('const raceWithTimeout = (promise, ms, onTimeout) => {', self.dom_content)
        self.assertIn('(this._initialRecoveryAutoCount || 0) < 2', self.dom_content)
        self.assertIn('this._activeInitialFetch = true;', self.dom_content)

    def test_rule_58_documented_and_clean_formatting(self):
        """Rule 58 is documented in root GEMINI.md with zero emojis and UNIX LF line endings."""
        self.assertIn('## 58. Rapid-Skip Media Card Persistence, Cold-Start Buffer Hydration & Offline Retry Border Invariant', self.gemini_content)
        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE,
        )
        for path in [self.css_path, self.ms_path, self.pb_path, self.dom_path, self.root_gemini_path, __file__]:
            with open(path, 'rb') as f:
                raw = f.read()
            self.assertNotIn(b'\r\n', raw, f"CRLF detected in {path}")
            self.assertEqual(emoji_pattern.findall(raw.decode('utf-8')), [], f"Emoji found in {path}")


if __name__ == '__main__':
    unittest.main()
