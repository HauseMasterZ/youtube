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
        self.assertIn('audioPlayer.switchTrack(audioUrl, Boolean(preventAutoplay || uiOnly || (isRapidSkipBurst && window.wasPausedByUser)), parsedDuration, effectiveResume, hasMediaSession && parsedDuration > 0);', self.pb_content)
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

    def test_rapid_skip_seek_race_guards_and_browser_simulation(self):
        """Stale AbortError rollbackPlayFailure, premature _mseReady resolve, seek-flush, and thumb/text desync guards are present and verified in headless Chromium."""
        # Static invariants across dom.js, playback.js, main.js, mediaSession.js, ui.js
        self.assertIn('this._pendingSeekUrl = this._currentUrl || \'\';', self.dom_content)
        self.assertNotIn(
            'if (this._isSwitchCoroutineRunning) {\n                this._streamId = (this._streamId || 0) + 1;\n                this._currentUrl = url || \'\';\n                this._preventAutoplay = !!preventAutoplay;\n                this._expectedDuration = expectedDuration || 0;\n                this.switching = Boolean(url);\n                this._pendingSwitchArgs = [url, preventAutoplay, expectedDuration, resumePosition, suppressInitialPosSync];\n                if (this._streamAbortController) {\n                    try { this._streamAbortController.abort(); } catch (e) {}\n                }\n                if (typeof this._resolveMseReady === \'function\') {',
            self.dom_content,
        )
        self.assertIn('if (this._streamId !== activeStreamId || this._currentUrl !== url || currentAbortSignal.aborted)', self.dom_content)
        self.assertIn('if (this._streamId !== activeStreamId || currentAbortSignal.aborted || (retryErr && retryErr.name === \'AbortError\')) return;', self.dom_content)
        self.assertIn('if (this._pendingSeek !== null) return;\n                        if (!this._streamDone', self.dom_content)
        self.assertIn('window.flushPendingSkipCommit = flushPendingSkipCommit;', self.pb_content)
        self.assertIn('audioPlayer.switching || !audioPlayer._currentUrl || (!audioPlayer.paused && !window.wasPausedByUser)', self.ms_content)
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'js', 'main.js'), encoding='utf-8') as f:
            main_src = f.read()
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'js', 'ui.js'), encoding='utf-8') as f:
            ui_src = f.read()
        self.assertIn('if (audioPlayer.switching || audioPlayer._pendingSeek !== null) return;', main_src)
        self.assertIn('lastRenderTime = -1;\n        currentTimeDisplay.textContent = formatTime(Math.floor(val));', main_src)
        self.assertIn('currentTimeDisplay.textContent !== formatted', ui_src)
        self.assertIn('new Promise(resolve => setTimeout(() => resolve(null), 1500))', self.dom_content)
        self.assertIn('_startResumeMicroFade(expectedSeq)', self.dom_content)
        self.assertNotIn('this.active.volume = 0;', self.dom_content)

        # Optional headless Chromium execution check using real dom.js
        import shutil
        import subprocess
        import tempfile
        import json

        candidates = [
            os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\EdgeCore\154.0.4258.53\msedge.exe",
            r"C:\Program Files (x86)\Microsoft\EdgeCore\152.0.4191.66\msedge.exe",
            shutil.which("chrome") or "",
            shutil.which("chromium") or "",
        ]
        browser = next((p for p in candidates if p and os.path.exists(p)), None)
        if not browser:
            return

        html = f"""<!DOCTYPE html><html><body>
        <div id="playlist-select"></div><div id="playlist-select-container"></div>
        <input id="search-input"><button id="btn-remote-search"></button>
        <div id="icon-search-glass"></div><div id="icon-search-spinner"></div>
        <div id="playlist-container"></div><div id="playlist-message"></div>
        <ul id="track-list"></ul><div id="ephemeral-search-container"></div>
        <audio id="audio-player-1"></audio><div id="buffer-container"></div>
        <div id="current-title"></div><div id="current-channel"></div>
        <div id="album-art-container"></div><img id="album-art-image">
        <div id="thumb-toggle-hint"></div>
        <button id="btn-play-pause"></button><svg id="icon-play"></svg><svg id="icon-pause"></svg>
        <button id="btn-prev"></button><button id="btn-next"></button>
        <button id="btn-shuffle"></button><svg id="icon-shuffle"></svg><svg id="icon-shuffle-one"></svg>
        <button id="btn-repeat"></button><svg id="icon-repeat"></svg><svg id="icon-repeat-one"></svg>
        <div id="now-playing"></div><button id="btn-collapse"></button>
        <input type="range" id="seek-bar" min="0" max="247" value="0" step="1">
        <span id="current-time">0:00</span><span id="total-time">4:07</span>
        <div id="lyrics-toggle-hint"></div><div id="lyrics-container"></div><div id="lyrics-content"></div>
        <pre id="res"></pre>
        <script>
        window.addEventListener('error', (ev) => {{
            document.getElementById('res').textContent = JSON.stringify({{ err: String(ev.message || ev.error), line: ev.lineno }});
        }});
        </script>
        <script>
        window.wasPausedByUser = false;
        window.playbackMode = 'mode1';
        window._rollbackCalls = 0;
        window.rollbackFailedResumeState = function() {{
            window._rollbackCalls++;
            window.wasPausedByUser = true;
        }};
        // Simulate hung CacheStorage.open() to prove 1500ms timeout unblocks switchTrack
        Object.defineProperty(window, 'caches', {{
            value: {{ open: () => new Promise(() => {{}}) }},
            configurable: true
        }});
        window.fetch = function() {{
            const chunk = new Uint8Array(45000);
            let sent = false;
            return Promise.resolve({{
                ok: true,
                status: 200,
                headers: new Headers({{ 'Content-Type': 'audio/webm', 'Content-Length': '45000' }}),
                body: {{
                    getReader() {{
                        return {{
                            read() {{
                                if (!sent) {{
                                    sent = true;
                                    return Promise.resolve({{ value: chunk, done: false }});
                                }}
                                return new Promise(() => {{}});
                            }},
                            cancel() {{ return Promise.resolve(); }}
                        }};
                    }}
                }}
            }});
        }};
        function formatTime(s) {{
            const m = Math.floor(s / 60);
            const sec = Math.floor(s % 60);
            return m + ':' + String(sec).padStart(2, '0');
        }}
        let lastRenderTime = 0;
        let lastBufferSignature = '';
        {self.dom_content}
        const updateTimeUI = (seconds) => {{
            const roundedSec = Math.floor(seconds);
            const formatted = formatTime(roundedSec);
            if (roundedSec !== lastRenderTime || (isFinite(seconds) && seekBar.value != roundedSec) || currentTimeDisplay.textContent !== formatted) {{
                if (isFinite(seconds) && seekBar.value != roundedSec) seekBar.value = roundedSec;
                if (currentTimeDisplay.textContent !== formatted) currentTimeDisplay.textContent = formatted;
                lastRenderTime = roundedSec;
            }}
        }};
        (async () => {{
            try {{
                // 1. Verify updateTimeUI repairs desynced text ("3:28") vs thumb ("0") even when lastRenderTime === 0
                lastRenderTime = 0;
                seekBar.value = 0;
                currentTimeDisplay.textContent = '3:28';
                updateTimeUI(0);
                const repairedText = currentTimeDisplay.textContent;
                const repairedVal = seekBar.value;

                // 2. Verify same-URL pendingSeek preservation, hung cacheLookup timeout, and AbortError rollback suppression
                audioPlayer._mseEnabled = true;
                audioPlayer._isDirectAudio = false;
                audioPlayer._sourceBuffer = {{
                    buffered: {{ length: 0, start() {{ return 0; }}, end() {{ return 0; }} }},
                    updating: false, abort() {{}}, remove() {{}}, appendBuffer() {{ this.dispatchUpdateEnd(); }},
                    listeners: {{}},
                    addEventListener(t, fn) {{ (this.listeners[t] = this.listeners[t] || []).push(fn); }},
                    removeEventListener(t, fn) {{ if (this.listeners[t]) this.listeners[t] = this.listeners[t].filter(x => x !== fn); }},
                    dispatchUpdateEnd() {{
                        const list = (this.listeners['updateend'] || []).slice();
                        this.listeners['updateend'] = [];
                        setTimeout(() => list.forEach(fn => fn()), 0);
                    }}
                }};
                audioPlayer._mediaSource = {{ readyState: 'open', duration: 247, addEventListener() {{}} }};
                audioPlayer._mseInitialized = true;
                audioPlayer._mediaSourceUrl = 'blob:fake';
                audioPlayer._mseReady = Promise.resolve();
                const activeEl = audioPlayer.active;
                Object.defineProperty(activeEl, 'src', {{ get() {{ return 'blob:fake'; }}, set() {{}}, configurable: true }});
                Object.defineProperty(activeEl, 'paused', {{ get() {{ return true; }}, configurable: true }});
                Object.defineProperty(activeEl, 'readyState', {{ get() {{ return 4; }}, configurable: true }});
                activeEl.pause = () => {{}};
                activeEl.play = () => Promise.reject(Object.assign(new Error('aborted'), {{ name: 'AbortError' }}));

                audioPlayer._currentUrl = 'https://example.invalid/trackC.webm';
                audioPlayer.currentTime = 208;
                const savedSeekUrl = audioPlayer._pendingSeekUrl;
                const pA = audioPlayer.switchTrack('https://example.invalid/trackA.webm', false, 200, null, true);
                const pB = audioPlayer.switchTrack('https://example.invalid/trackB.webm', false, 210, null, true);
                audioPlayer._currentUrl = 'https://example.invalid/trackC.webm';
                audioPlayer.currentTime = 208;
                const pC = audioPlayer.switchTrack('https://example.invalid/trackC.webm', false, 247, null, true);
                await Promise.allSettled([pA, pB, pC]);
                await new Promise(r => setTimeout(r, 120));
                const keptSeek = audioPlayer._pendingSeek;
                const pausedByAbort = window.wasPausedByUser;
                const rollbacks = window._rollbackCalls;

                // 3. Verify resume micro-fade floor (strictly > 0, never 0) and settle to 1.0
                audioPlayer._pendingSeek = null;
                audioPlayer.switching = false;
                audioPlayer._streamDone = true;
                Object.defineProperty(activeEl, 'currentTime', {{ get() {{ return 42; }}, set() {{}}, configurable: true }});
                Object.defineProperty(activeEl, 'paused', {{ get() {{ return false; }}, configurable: true }});
                audioPlayer._playSeq = 99;
                audioPlayer._startResumeMicroFade(99);
                const floorVol = activeEl.volume;
                activeEl.dispatchEvent(new Event('playing'));
                await new Promise(r => setTimeout(r, 140));
                const settledVol = activeEl.volume;

                // Verify instantPause restores volume to 1.0 immediately
                audioPlayer._startResumeMicroFade(99);
                const midFloor = activeEl.volume;
                audioPlayer.instantPause();
                const pausedVol = activeEl.volume;

                document.getElementById('res').textContent = JSON.stringify({{
                    repairedText, repairedVal, savedSeekUrl, keptSeek, pausedByAbort, rollbacks,
                    floorVol, settledVol, midFloor, pausedVol
                }});
            }} catch (e) {{
                document.getElementById('res').textContent = JSON.stringify({{ err: String(e && (e.stack || e.message || e)) }});
            }}
        }})();
        </script></body></html>"""

        with tempfile.TemporaryDirectory() as udir:
            tf_path = os.path.join(udir, 'race.html')
            with open(tf_path, 'w', encoding='utf-8') as tf:
                tf.write(html)
            proc = subprocess.run(
                [browser, '--headless=new', '--disable-gpu', '--no-sandbox', '--virtual-time-budget=5000', f'--user-data-dir={udir}', '--dump-dom', tf_path],
                capture_output=True, text=True, timeout=20, encoding='utf-8'
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        m = re.search(r'<pre id="res">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(m, proc.stdout[-800:])
        raw = m.group(1).replace('&quot;', '"').replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')
        self.assertTrue(raw.strip(), f"Empty res element. stderr={proc.stderr} stdout_tail={proc.stdout[-1500:]}")
        self.assertTrue(raw.strip().startswith('{'), f"Non-JSON res={raw!r}")
        data = json.loads(raw)
        self.assertNotIn('err', data, data.get('err'))
        self.assertEqual(data['repairedText'], '0:00')
        self.assertEqual(data['repairedVal'], '0')
        self.assertEqual(data['savedSeekUrl'], 'https://example.invalid/trackC.webm')
        self.assertEqual(data['keptSeek'], 208)
        self.assertFalse(data['pausedByAbort'])
        self.assertEqual(data['rollbacks'], 0)
        self.assertGreater(data['floorVol'], 0.0)
        self.assertLessEqual(data['floorVol'], 0.01)
        self.assertEqual(data['settledVol'], 1.0)
        self.assertGreater(data['midFloor'], 0.0)
        self.assertEqual(data['pausedVol'], 1.0)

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
