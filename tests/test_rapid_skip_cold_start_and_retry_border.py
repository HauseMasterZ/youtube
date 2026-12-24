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
        cls.gemini_content = None
        if os.path.isfile(cls.root_gemini_path):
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
        self.assertIn('_ensureGainGraph()', self.dom_content)
        self.assertIn('_applyResumeGainRamp(true)', self.dom_content)
        self.assertIn('_pauseWithGainRamp(', self.dom_content)
        self.assertIn('const isMobile = (typeof isMobileDevice !== \'undefined\' && isMobileDevice);', self.dom_content)
        self.assertIn("new AudioCtx({ latencyHint: 'playback' })", self.dom_content)
        self.assertIn("new AudioCtx({ latencyHint: 'playback' })", self.ms_content)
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

                // 3. Verify mobile-gated Web Audio GainNode pause/resume de-pop engine
                let ctxCount = 0;
                let sourceCount = 0;
                let resumeCalls = 0;
                let nativePauseCalls = 0;
                let paramOps = [];
                let mockCtx = null;
                window.AudioContext = function() {{
                    ctxCount++;
                    const param = {{
                        value: 1.0,
                        cancelScheduledValues(t) {{ paramOps.push(['cancel', t]); }},
                        setValueAtTime(v, t) {{ param.value = v; paramOps.push(['set', v, t]); }},
                        linearRampToValueAtTime(v, t) {{ paramOps.push(['ramp', v, t]); }}
                    }};
                    mockCtx = {{
                        state: 'suspended',
                        currentTime: 10.0,
                        destination: {{}},
                        onstatechange: null,
                        resume() {{ resumeCalls++; mockCtx.state = 'running'; return Promise.resolve(); }},
                        createMediaElementSource() {{ sourceCount++; return {{ connect() {{}} }}; }},
                        createGain() {{ return {{ gain: param, connect() {{}} }}; }}
                    }};
                    return mockCtx;
                }};
                // Desktop gate: zero AudioContext instantiation
                window.isMobileDevice = false;
                const desktopGraph = audioPlayer._ensureGainGraph();
                const desktopCtxCount = ctxCount;

                // Mobile: initialize once, resume from paused schedules 20ms hold + 35ms ramp to 1.0
                window.isMobileDevice = true;
                audioPlayer._pendingSeek = null;
                audioPlayer.switching = false;
                audioPlayer._streamDone = true;
                let fakePaused = true;
                Object.defineProperty(activeEl, 'currentTime', {{ get() {{ return 42; }}, set() {{}}, configurable: true }});
                Object.defineProperty(activeEl, 'paused', {{ get() {{ return fakePaused; }}, configurable: true }});
                activeEl.pause = () => {{ nativePauseCalls++; fakePaused = true; }};
                activeEl.play = () => {{ fakePaused = false; return Promise.resolve(); }};

                window.wasPausedByUser = false;
                paramOps = [];
                await audioPlayer.play();
                const resumeOps = paramOps.slice();
                const resumeCallsAfterPlay = resumeCalls;
                const volOnResume = activeEl.volume;

                // Normal pause ramps to 0.0001 over 20ms and defers native pause() by 28ms
                mockCtx._gainVal = 1.0;
                audioPlayer._gainNode.gain.value = 1.0;
                paramOps = [];
                nativePauseCalls = 0;
                audioPlayer.instantPause();
                const pauseOps = paramOps.slice();
                const syncPauseCalls = nativePauseCalls;
                const volOnPause = activeEl.volume;
                // Double pause does not restart fade
                audioPlayer.instantPause();
                const doublePauseOpsLen = paramOps.length;
                await new Promise(r => setTimeout(r, 60));
                const deferredPauseCalls = nativePauseCalls;

                // Mid-pause-fade resume cancels pending pause and ramps cleanly to 1.0
                fakePaused = false;
                window.wasPausedByUser = false;
                audioPlayer._gainNode.gain.value = 1.0;
                nativePauseCalls = 0;
                audioPlayer.instantPause();
                audioPlayer._gainNode.gain.value = 0.35;
                paramOps = [];
                window.wasPausedByUser = false;
                await audioPlayer.play();
                const reversalOps = paramOps.slice();
                await new Promise(r => setTimeout(r, 60));
                const pausedAfterReversal = nativePauseCalls;

                // Urgent BT-disconnect pause bypasses delay and pauses synchronously
                fakePaused = false;
                window.wasPausedByUser = false;
                audioPlayer._gainNode.gain.value = 1.0;
                window.lastBtDisconnectTime = Date.now();
                nativePauseCalls = 0;
                paramOps = [];
                audioPlayer.instantPause();
                const urgentSyncPauseCalls = nativePauseCalls;
                const urgentOps = paramOps.slice();
                window.lastBtDisconnectTime = 0;

                // 4. Stale queued 'pause' event emitted by _pauseCommitTimer after immediate resume must be swallowed
                let forwardedPauseCount = 0;
                audioPlayer.addEventListener('pause', () => {{ forwardedPauseCount++; }});
                audioPlayer._pendingDeferredPauseEvents = 1;
                window.wasPausedByUser = false;
                audioPlayer._preventAutoplay = false;
                audioPlayer._playPending = true;
                activeEl.dispatchEvent(new Event('pause'));
                const stalePauseSwallowed = (forwardedPauseCount === 0);
                const playPendingAfterStalePause = audioPlayer._playPending;
                const remainingDeferredEvents = audioPlayer._pendingDeferredPauseEvents;

                // Real external interrupt pause (counter === 0) must still forward
                activeEl.dispatchEvent(new Event('pause'));
                const realExternalPauseForwarded = (forwardedPauseCount === 1);

                // 5. Mid-pause-fade rapid resume when gain.value still lags at 1.0 must still cancel downward ramp and ramp back to 1.0
                fakePaused = false;
                window.wasPausedByUser = false;
                audioPlayer._gainNode.gain.value = 1.0;
                audioPlayer.instantPause();
                const pauseTimerActive = Boolean(audioPlayer._pauseCommitTimer);
                audioPlayer._gainNode.gain.value = 1.0; // simulate 1-quantum stale readback
                paramOps = [];
                window.wasPausedByUser = false;
                await audioPlayer.play();
                const staleGainReversalOps = paramOps.slice();

                document.getElementById('res').textContent = JSON.stringify({{
                    repairedText, repairedVal, savedSeekUrl, keptSeek, pausedByAbort, rollbacks,
                    desktopGraphNull: desktopGraph === null, desktopCtxCount, ctxCount, sourceCount,
                    resumeOps, resumeCallsAfterPlay, volOnResume,
                    pauseOps, syncPauseCalls, volOnPause, doublePauseOpsLen, deferredPauseCalls,
                    reversalOps, pausedAfterReversal, urgentSyncPauseCalls, urgentOps,
                    stalePauseSwallowed, playPendingAfterStalePause, remainingDeferredEvents,
                    realExternalPauseForwarded, pauseTimerActive, staleGainReversalOps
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
        self.assertTrue(data['desktopGraphNull'])
        self.assertEqual(data['desktopCtxCount'], 0)
        self.assertEqual(data['ctxCount'], 1)
        self.assertEqual(data['sourceCount'], 1)
        self.assertEqual(data['resumeCallsAfterPlay'], 1)
        self.assertEqual(data['volOnResume'], 1.0)
        self.assertEqual(data['resumeOps'][0][0], 'cancel')
        self.assertEqual(data['resumeOps'][1], ['set', 0.0001, 10])
        self.assertAlmostEqual(data['resumeOps'][2][1], 0.0001, places=5)
        self.assertAlmostEqual(data['resumeOps'][2][2], 10.02, places=3)
        self.assertEqual(data['resumeOps'][3][0], 'ramp')
        self.assertEqual(data['resumeOps'][3][1], 1.0)
        self.assertAlmostEqual(data['resumeOps'][3][2], 10.055, places=3)
        self.assertEqual(data['syncPauseCalls'], 0)
        self.assertEqual(data['volOnPause'], 1.0)
        self.assertEqual(data['pauseOps'][1], ['set', 1, 10])
        self.assertEqual(data['pauseOps'][2][0], 'ramp')
        self.assertAlmostEqual(data['pauseOps'][2][1], 0.0001, places=5)
        self.assertAlmostEqual(data['pauseOps'][2][2], 10.02, places=3)
        self.assertEqual(data['doublePauseOpsLen'], len(data['pauseOps']))
        self.assertEqual(data['deferredPauseCalls'], 1)
        self.assertEqual(data['reversalOps'][1], ['set', 0.35, 10])
        self.assertEqual(data['reversalOps'][2][0], 'ramp')
        self.assertEqual(data['reversalOps'][2][1], 1.0)
        self.assertAlmostEqual(data['reversalOps'][2][2], 10.03, places=3)
        self.assertEqual(data['pausedAfterReversal'], 0)
        self.assertEqual(data['urgentSyncPauseCalls'], 1)
        self.assertEqual(data['urgentOps'][1], ['set', 0.0001, 10])
        self.assertTrue(data['stalePauseSwallowed'])
        self.assertTrue(data['playPendingAfterStalePause'])
        self.assertEqual(data['remainingDeferredEvents'], 0)
        self.assertTrue(data['realExternalPauseForwarded'])
        self.assertTrue(data['pauseTimerActive'])
        self.assertEqual(data['staleGainReversalOps'][0][0], 'cancel')
        self.assertEqual(data['staleGainReversalOps'][2][0], 'ramp')
        self.assertEqual(data['staleGainReversalOps'][2][1], 1.0)

    def test_atomic_media_card_toggle_anti_hunting_guards(self):
        """Atomic toggle guards prevent Play->Pause inversion during _playPending, stale playPromise sync, and duplicate deferred pause IPCs."""
        self.assertIn('if (this._playPending && !this._preventAutoplay && !window.isBtDisconnected && !(window.mode2HonestInterruptPause && window._wasExternallyInterrupted)) return false;', self.dom_content)
        self.assertIn('if (fromInstantPause) {', self.dom_content)
        self.assertIn('this._pauseCommitHandledAt = Date.now();', self.dom_content)
        self.assertIn('if (!this._pauseWithGainRamp(false, true)) {', self.dom_content)
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'js', 'main.js'), encoding='utf-8') as f:
            main_src = f.read()
        self.assertIn('const isDeferredCommitPause = Boolean(', main_src)
        self.assertIn('if (isDeferredCommitPause) return;', main_src)
        self.assertIn('if (!audioPlayer || window.wasPausedByUser || audioPlayer.paused) return;', self.ms_content)
        self.assertIn('const expectedRetrySeq = (typeof audioPlayer !== \'undefined\' && audioPlayer) ? audioPlayer._playSeq : 0;', self.ms_content)
        self.assertEqual(
            self.ms_content.count('if (window.wasPausedByUser || (audioPlayer && audioPlayer._playSeq !== expectedPlaySeq)) return;'),
            3,
        )
        self.assertEqual(
            self.ms_content.count('if (window.wasPausedByUser || audioPlayer._playSeq !== expectedPlaySeq) return;'),
            6,
        )
        self.assertIn('!isElementPaused && !audioPlayer.fadeInterval && !audioPlayer._pauseCommitTimer', main_src)
        self.assertIn('!activeEl.paused && !audioPlayer.fadeInterval && !audioPlayer._pauseCommitTimer', main_src)
        self.assertIn('if (e.type === \'pause\' && this._pendingDeferredPauseEvents > 0)', self.dom_content)
        self.assertIn('const hadPendingPauseFade = Boolean(this._pauseCommitTimer);', self.dom_content)
        self.assertIn('if (hadPendingPauseFade || curVal < 0.99)', self.dom_content)
        if self.gemini_content is not None:
            self.assertIn('## 60. Atomic Media Card Toggle Transition & Anti-Hunting Invariant', self.gemini_content)

    def test_cold_start_end_seek_completes_buffer_and_advances(self):
        """Seeking to full end before first buffer hydrates preserves _playPending, buffers full track, and fires ended on streamDone, 416 recovery, and short streams."""
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'js', 'main.js'), encoding='utf-8') as f:
            main_src = f.read()
        self.assertIn(
            "if (e.type === 'playing' || e.type === 'error' || e.type === 'ended' || (e.type === 'pause' && (window.wasPausedByUser || this._preventAutoplay || this._pendingSeek === null))) {",
            self.dom_content,
        )
        self.assertIn('const fulfillPendingSeekOnStreamDone = () => {', self.dom_content)
        self.assertIn('const isEndSeekTarget = (dur > 0 && this._pendingSeek >= dur - 0.6);', self.dom_content)
        self.assertIn('if ((!isEndSeekTarget || this._streamDone) && (buffEnd >= this._pendingSeek + reqLead || this._streamDone)) {', self.dom_content)
        self.assertIn("if (reader) { try { reader.cancel().catch(() => {}); } catch (e) {} }", self.dom_content)
        self.assertIn(
            "if (this._streamId === activeStreamId) {\n                                        this._pendingSeek = null;\n                                        this._pendingSeekUrl = '';\n                                    }",
            self.dom_content,
        )
        self.assertIn(
            "clearActiveLinkHighlightOverlay();\n            if (typeof updateBufferProgress === 'function') updateBufferProgress();",
            main_src,
        )
        self.assertIn("if (curEndedUrl && curEndedUrl === lastEndedUrl && now - lastEndedTime < 1000) return;", main_src)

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
        <input type="range" id="seek-bar" min="0" max="149" value="0" step="1">
        <span id="current-time">0:00</span><span id="total-time">2:29</span>
        <div id="lyrics-toggle-hint"></div><div id="lyrics-container"></div><div id="lyrics-content"></div>
        <pre id="res"></pre>
        <script>
        window.addEventListener('error', (ev) => {{
            document.getElementById('res').textContent = JSON.stringify({{ err: String(ev.message || ev.error), line: ev.lineno }});
        }});
        window.wasPausedByUser = false;
        window.playbackMode = 'mode1';
        window.savedCachePuts = [];
        Object.defineProperty(window, 'caches', {{
            value: {{
                open: () => Promise.resolve({{
                    match: () => Promise.resolve(null),
                    put: (u, r) => {{
                        window.savedCachePuts.push({{ url: u, partial: r.headers.get('X-Partial-Cached') }});
                        return Promise.resolve();
                    }}
                }})
            }},
            configurable: true
        }});
        let scenarioMode = 'normal';
        let releaseChunk2 = null;
        let releaseDone = null;
        let fetchCount = 0;
        window.fetch = function(url, opts) {{
            fetchCount++;
            if (scenarioMode === 'normal') {{
                let step = 0;
                return Promise.resolve({{
                    ok: true, status: 200,
                    headers: new Headers({{ 'Content-Type': 'audio/webm', 'Content-Length': '60000' }}),
                    body: {{
                        getReader() {{
                            return {{
                                read() {{
                                    step++;
                                    if (step === 1) return Promise.resolve({{ value: new Uint8Array(45000), done: false }});
                                    if (step === 2) return new Promise(res => {{ releaseChunk2 = () => res({{ value: new Uint8Array(15000), done: false }}); }});
                                    if (step === 3) return new Promise(res => {{ releaseDone = () => res({{ value: undefined, done: true }}); }});
                                    return Promise.resolve({{ value: undefined, done: true }});
                                }},
                                cancel() {{ return Promise.resolve(); }}
                            }};
                        }}
                    }}
                }});
            }}
            if (scenarioMode === 'recovery416') {{
                if (opts && opts.headers && opts.headers['Range']) {{
                    return Promise.resolve({{
                        ok: false, status: 416,
                        headers: new Headers({{ 'Content-Range': 'bytes */45000' }}),
                        body: null
                    }});
                }}
                let step = 0;
                return Promise.resolve({{
                    ok: true, status: 200,
                    headers: new Headers({{ 'Content-Type': 'audio/webm' }}),
                    body: {{
                        getReader() {{
                            return {{
                                read() {{
                                    step++;
                                    if (step === 1) return Promise.resolve({{ value: new Uint8Array(45000), done: false }});
                                    if (step === 2) return new Promise((_, rej) => {{ setTimeout(() => rej(new Error('net drop')), 20); }});
                                    return Promise.resolve({{ value: undefined, done: true }});
                                }},
                                cancel() {{ return Promise.resolve(); }}
                            }};
                        }}
                    }}
                }});
            }}
            // short stream (< 40960 bytes)
            let sent = false;
            return Promise.resolve({{
                ok: true, status: 200,
                headers: new Headers({{ 'Content-Type': 'audio/webm', 'Content-Length': '12000' }}),
                body: {{
                    getReader() {{
                        return {{
                            read() {{
                                if (!sent) {{ sent = true; return Promise.resolve({{ value: new Uint8Array(12000), done: false }}); }}
                                return Promise.resolve({{ value: undefined, done: true }});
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
        (async () => {{
            try {{
                let mockBuffEnd = 0;
                audioPlayer._mseEnabled = true;
                audioPlayer._isDirectAudio = false;
                audioPlayer._sourceBuffer = {{
                    buffered: {{
                        get length() {{ return mockBuffEnd > 0 ? 1 : 0; }},
                        start() {{ return 0; }},
                        end() {{ return mockBuffEnd; }}
                    }},
                    updating: false, abort() {{}}, remove() {{ mockBuffEnd = 0; }},
                    listeners: {{}},
                    appendBuffer(buf) {{
                        const len = buf.byteLength || buf.length || 0;
                        if (scenarioMode === 'normal') {{
                            mockBuffEnd = (len >= 45000) ? 3.0 : 149.1;
                        }} else {{
                            mockBuffEnd = 149.0;
                        }}
                        const list = (this.listeners['updateend'] || []).slice();
                        this.listeners['updateend'] = [];
                        setTimeout(() => list.forEach(fn => fn()), 0);
                    }},
                    addEventListener(t, fn) {{ (this.listeners[t] = this.listeners[t] || []).push(fn); }},
                    removeEventListener(t, fn) {{ if (this.listeners[t]) this.listeners[t] = this.listeners[t].filter(x => x !== fn); }}
                }};
                audioPlayer._mediaSource = {{ readyState: 'open', duration: 149, addEventListener() {{}}, endOfStream() {{ this.readyState = 'ended'; }} }};
                audioPlayer._mseInitialized = true;
                audioPlayer._mediaSourceUrl = 'blob:fake';
                audioPlayer._mseReady = Promise.resolve();
                const activeEl = audioPlayer.active;
                Object.defineProperty(activeEl, 'src', {{ get() {{ return 'blob:fake'; }}, set() {{}}, configurable: true }});
                Object.defineProperty(activeEl, 'paused', {{ get() {{ return true; }}, configurable: true }});
                Object.defineProperty(activeEl, 'readyState', {{ get() {{ return 4; }}, configurable: true }});
                activeEl.pause = () => {{}};
                activeEl.play = () => Promise.resolve();

                // Scenario 1: Uncached rapid skip + end-seek before first chunk
                let endedEvents = 0;
                audioPlayer.addEventListener('ended', () => {{ endedEvents++; }});
                const sw1 = audioPlayer.switchTrack('https://example.invalid/illuminati.webm', false, 149, 149, true);
                audioPlayer.currentTime = 149;
                await sw1;
                await new Promise(r => setTimeout(r, 20));
                // Async pause emitted after initial 40KB append while waiting on pendingSeek must keep _playPending true
                activeEl.dispatchEvent(new Event('pause'));
                const pausedWhileBuffering = audioPlayer.paused;
                const playPendingWhileBuffering = audioPlayer._playPending;
                // Chunk 2 pushes buffEnd to 149.1 BEFORE streamDone: must NOT end early before full download
                releaseChunk2();
                await new Promise(r => setTimeout(r, 30));
                const endedBeforeDone = endedEvents;
                const pendingBeforeDone = audioPlayer._pendingSeek;
                // Stream completes: must save full cache (X-Partial-Cached=false) and immediately emit ended
                releaseDone();
                await new Promise(r => setTimeout(r, 30));
                const endedAfterDone = endedEvents;
                const pendingAfterDone = audioPlayer._pendingSeek;
                const savedComplete1 = window.savedCachePuts.some(p => p.url.includes('illuminati') && p.partial === 'false');

                // Scenario 2: Recovery HTTP 416 completes stream with pendingSeek=149
                scenarioMode = 'recovery416';
                audioPlayer._mediaSource.readyState = 'open';
                mockBuffEnd = 0;
                endedEvents = 0;
                window.savedCachePuts = [];
                window.wasPausedByUser = false;
                await audioPlayer.switchTrack('https://example.invalid/rec416.webm', false, 149, 149, true);
                await new Promise(r => setTimeout(r, 450));
                const endedOn416 = endedEvents;
                const pendingAfter416 = audioPlayer._pendingSeek;
                const savedComplete416 = window.savedCachePuts.some(p => p.url.includes('rec416') && p.partial === 'false');

                // Scenario 3: Short stream (< 40960 bytes) finishes in initial fetch loop
                scenarioMode = 'short';
                audioPlayer._mediaSource.readyState = 'open';
                mockBuffEnd = 0;
                endedEvents = 0;
                window.savedCachePuts = [];
                window.wasPausedByUser = false;
                await audioPlayer.switchTrack('https://example.invalid/short.webm', false, 149, 149, true);
                await new Promise(r => setTimeout(r, 50));
                const endedOnShort = endedEvents;
                const streamDoneOnShort = audioPlayer._streamDone;
                const pendingAfterShort = audioPlayer._pendingSeek;
                const savedCompleteShort = window.savedCachePuts.some(p => p.url.includes('short') && p.partial === 'false');

                document.getElementById('res').textContent = JSON.stringify({{
                    pausedWhileBuffering, playPendingWhileBuffering,
                    endedBeforeDone, pendingBeforeDone,
                    endedAfterDone, pendingAfterDone, savedComplete1,
                    endedOn416, pendingAfter416, savedComplete416,
                    endedOnShort, streamDoneOnShort, pendingAfterShort, savedCompleteShort
                }});
            }} catch (e) {{
                document.getElementById('res').textContent = JSON.stringify({{ err: String(e && (e.stack || e.message || e)) }});
            }}
        }})();
        </script></body></html>"""

        with tempfile.TemporaryDirectory() as udir:
            tf_path = os.path.join(udir, 'end_seek.html')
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
        self.assertTrue(raw.strip().startswith('{'), f"Non-JSON res={raw!r}")
        data = json.loads(raw)
        self.assertNotIn('err', data, data.get('err'))
        self.assertFalse(data['pausedWhileBuffering'])
        self.assertTrue(data['playPendingWhileBuffering'])
        self.assertEqual(data['endedBeforeDone'], 0)
        self.assertEqual(data['pendingBeforeDone'], 149)
        self.assertEqual(data['endedAfterDone'], 1)
        self.assertIsNone(data['pendingAfterDone'])
        self.assertTrue(data['savedComplete1'])
        self.assertEqual(data['endedOn416'], 1)
        self.assertIsNone(data['pendingAfter416'])
        self.assertTrue(data['savedComplete416'])
        self.assertEqual(data['endedOnShort'], 1)
        self.assertTrue(data['streamDoneOnShort'])
        self.assertIsNone(data['pendingAfterShort'])
        self.assertTrue(data['savedCompleteShort'])

    def test_rule_58_documented_and_clean_formatting(self):
        """Rule 58 is documented in root GEMINI.md with zero emojis and UNIX LF line endings."""
        if self.gemini_content is not None:
            self.assertIn('## 58. Rapid-Skip Media Card Persistence, Cold-Start Buffer Hydration & Offline Retry Border Invariant', self.gemini_content)
        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE,
        )
        paths = [self.css_path, self.ms_path, self.pb_path, self.dom_path, __file__]
        if os.path.isfile(self.root_gemini_path):
            paths.append(self.root_gemini_path)
        for path in paths:
            with open(path, 'rb') as f:
                raw = f.read()
            self.assertNotIn(b'\r\n', raw, f"CRLF detected in {path}")
            self.assertEqual(emoji_pattern.findall(raw.decode('utf-8')), [], f"Emoji found in {path}")


if __name__ == '__main__':
    unittest.main()
