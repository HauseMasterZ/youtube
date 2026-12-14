import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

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


class TestMode2HonestInterruptFlag(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.base_dir = base_dir
        with open(os.path.join(base_dir, 'js', 'state.js'), 'r', encoding='utf-8') as f:
            cls.state_content = f.read()
        with open(os.path.join(base_dir, 'js', 'main.js'), 'r', encoding='utf-8') as f:
            cls.main_content = f.read()
        with open(os.path.join(base_dir, 'js', 'mediaSession.js'), 'r', encoding='utf-8') as f:
            cls.ms_content = f.read()

    def test_unix_lf_and_zero_emojis(self):
        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE
        )
        paths = [
            os.path.join(self.base_dir, 'js', 'state.js'),
            os.path.join(self.base_dir, 'js', 'main.js'),
            os.path.join(self.base_dir, 'js', 'mediaSession.js'),
            __file__,
        ]
        for path in paths:
            with open(path, 'rb') as f:
                raw = f.read()
            self.assertNotIn(b'\r\n', raw, f"CRLF detected in {path}")
            self.assertEqual(emoji_pattern.findall(raw.decode('utf-8')), [], f"Emoji detected in {path}")

    def test_flag_defined_and_declared_paused_state_honors_it(self):
        """state.js enables mode2HonestInterruptPause by default and declares honest paused on external interrupts."""
        self.assertIn("window.mode2HonestInterruptPause = true;", self.state_content)
        self.assertRegex(
            self.state_content,
            r"const\s+isHonestMode2Interrupt\s*=\s*Boolean\(\s*window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser\s*\);"
        )

    def test_main_pause_and_visibility_honor_honest_interrupt_flag(self):
        """main.js pause listener and visibilitychange foreground/background stay honest paused during Mode 2 interrupts."""
        self.assertRegex(
            self.main_content,
            r"if\s*\(\s*window\.mode2HonestInterruptPause\s*\)\s*\{\s*if\s*\(\s*typeof\s+cancelAutoKillWatchdog\s*===\s*['\"]function['\"]\s*\)\s*cancelAutoKillWatchdog\(\);\s*navigator\.mediaSession\.playbackState\s*=\s*['\"]paused['\"];\s*updateMediaSessionPosition\(\s*audioPlayer\.currentTime\s*,\s*dur\s*,\s*1\.0\s*,\s*true\s*\);\s*return;\s*\}"
        )
        self.assertRegex(
            self.main_content,
            r"window\.playbackMode\s*===\s*['\"]mode2['\"]\s*&&\s*!window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted"
        )
        self.assertRegex(
            self.main_content,
            r"window\.playbackMode\s*===\s*['\"]mode2['\"]\s*&&\s*!window\.isCallActive\s*&&\s*!audioPlayer\.switching\s*&&\s*!window\.mediaSessionDestroyed\s*&&\s*!\(\s*window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser\s*\)"
        )
        self.assertRegex(
            self.main_content,
            r"navigator\.mediaSession\.playbackState\s*=\s*window\.mode2HonestInterruptPause\s*\?\s*['\"]paused['\"]\s*:\s*['\"]playing['\"];[\s\S]*?updateMediaSessionPosition\(\s*audioPlayer\.currentTime\s*,\s*dur\s*,\s*window\.mode2HonestInterruptPause\s*\?\s*1\.0\s*:\s*0\.00001\s*,\s*true\s*\);"
        )

    def test_mediasession_suppresses_anchor_and_forces_rate_1_during_honest_interrupt(self):
        """mediaSession.js suppresses anchor init/start, uses 1.0x rate, cancels watchdog, and sets _forceNextMetadata on manual resume."""
        self.assertRegex(
            self.ms_content,
            r"function\s+initLiveAudioAnchor\s*\(\s*\)\s*\{[\s\S]*?window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser"
        )
        self.assertRegex(
            self.ms_content,
            r"function\s+startLiveAudioAnchor\s*\(\s*\)\s*\{[\s\S]*?if\s*\(\s*window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser\s*\)\s*return;"
        )
        self.assertRegex(
            self.ms_content,
            r"if\s*\(\s*window\.isBtDisconnected\s*\|\|\s*\(\s*window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser\s*\)\s*\)\s*\{\s*rate\s*=\s*1\.0;"
        )
        self.assertRegex(
            self.ms_content,
            r"window\.playbackMode\s*===\s*['\"]mode2['\"]\s*&&\s*!window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser"
        )
        self.assertEqual(
            self.ms_content.count("if (wasExtIntResume) window._forceNextMetadata = true;"),
            3,
            "handlePlayAction, pause resume, and playpause resume must arm _forceNextMetadata when resuming from honest interrupt"
        )
        self.assertIn("if (wasExtIntResume) window._forceNextMetadata = true;", self.main_content)

    def test_mode2_honest_call_and_video_interrupt_roundtrip_simulation(self):
        """Simulate call (AUTO-RESUME) and external video (MANUAL-RESUME) while staying in mode2 throughout."""
        state = {
            'mode': 'mode2',
            'mode2HonestInterruptPause': True,
            'wasPausedByUser': False,
            'wasPlayingBeforeCall': False,
            '_wasExternallyInterrupted': False,
            'active_paused': False,
            'anchor_paused': False,
            'playbackState': 'playing',
            'rate': 1.0,
            'watchdog_armed': False,
        }

        def declared_paused():
            honest_int = state['mode2HonestInterruptPause'] and state['_wasExternallyInterrupted'] and not state['wasPausedByUser']
            return 'playing' if (state['mode'] == 'mode2' and not honest_int) else 'paused'

        def on_pause_event():
            if state['mode'] == 'mode2' and not state['wasPausedByUser']:
                state['_wasExternallyInterrupted'] = True
                state['wasPlayingBeforeCall'] = True
                state['anchor_paused'] = True
                if state['mode2HonestInterruptPause']:
                    state['watchdog_armed'] = False
                    state['playbackState'] = 'paused'
                    state['rate'] = 1.0
                else:
                    state['playbackState'] = 'playing'
                    state['rate'] = 0.00001
            elif state['mode'] == 'mode2' and state['wasPausedByUser']:
                state['_wasExternallyInterrupted'] = False
                state['anchor_paused'] = False
                state['watchdog_armed'] = True
                state['playbackState'] = declared_paused()
                state['rate'] = 0.00001

        def on_play_event():
            state['wasPausedByUser'] = False
            state['_wasExternallyInterrupted'] = False
            state['active_paused'] = False
            if state['mode'] == 'mode2':
                state['anchor_paused'] = False
            state['watchdog_armed'] = False
            state['playbackState'] = 'playing'
            state['rate'] = 1.0

        # 1. Phone call interrupts active Mode 2 playback
        state['active_paused'] = True
        on_pause_event()
        self.assertEqual(state['mode'], 'mode2')
        self.assertFalse(state['wasPausedByUser'])
        self.assertTrue(state['_wasExternallyInterrupted'])
        self.assertTrue(state['anchor_paused'])
        self.assertFalse(state['watchdog_armed'])
        self.assertEqual(state['playbackState'], 'paused')
        self.assertEqual(state['rate'], 1.0)
        self.assertEqual(declared_paused(), 'paused')

        # 2. Call ends -> AUDIOFOCUS_GAIN auto-resumes normally in Mode 2
        on_play_event()
        self.assertEqual(state['mode'], 'mode2')
        self.assertFalse(state['active_paused'])
        self.assertFalse(state['anchor_paused'])
        self.assertFalse(state['_wasExternallyInterrupted'])
        self.assertEqual(state['playbackState'], 'playing')
        self.assertEqual(state['rate'], 1.0)

        # 3. External video interrupts Mode 2 playback -> honest paused -> manual user Play -> normal Mode 2
        state['active_paused'] = True
        on_pause_event()
        self.assertEqual(state['playbackState'], 'paused')
        self.assertEqual(state['rate'], 1.0)
        on_play_event()
        self.assertFalse(state['anchor_paused'])
        self.assertEqual(state['playbackState'], 'playing')

        # 4. Subsequent manual user pause in Mode 2 STILL pins the card as normal
        state['wasPausedByUser'] = True
        state['active_paused'] = True
        on_pause_event()
        self.assertEqual(state['playbackState'], 'playing')
        self.assertEqual(state['rate'], 0.00001)
        self.assertFalse(state['anchor_paused'])

    def test_post_interrupt_flush_defers_anchor_and_suspends_audiocontext(self):
        """External interrupt suspends liveAudioContext and post-flush resume defers OneShot anchor by ~1s."""
        self.assertIn("window._extInterruptAnchorDeferUntil = 0;", self.state_content)
        self.assertRegex(
            self.ms_content,
            r"if\s*\(\s*resumingFromExternalInterrupt\s*\)\s*\{\s*window\._extInterruptAnchorDeferUntil\s*=\s*Date\.now\(\)\s*\+\s*1000;\s*\}"
        )
        self.assertRegex(
            self.ms_content,
            r"navigator\.mediaSession\.playbackState\s*=\s*['\"]playing['\"];\s*\}\s*if\s*\(\s*typeof\s+republishMediaMetadata"
        )
        self.assertRegex(
            self.ms_content,
            r"if\s*\(\s*liveAudioContext\s*&&\s*liveAudioContext\.state\s*===\s*['\"]running['\"]\s*\)\s*\{[\s\S]*?liveAudioContext\.suspend\(\)"
        )
        self.assertRegex(
            self.ms_content,
            r"typeof\s+window\._extInterruptAnchorDeferUntil\s*===\s*['\"]number['\"]\s*&&\s*Date\.now\(\)\s*<\s*window\._extInterruptAnchorDeferUntil"
        )

    def test_runtime_chromium_mode2_ext_interrupt_flush_defers_anchor_and_suspends_ctx(self):
        """Runtime test: external interrupt suspends AudioContext cleanly; post-flush resume defers OneShot anchor across 1s settle window."""
        if not BROWSER_PATH:
            self.skipTest("No Chromium binary installed in environment")

        script_html = f"""<!DOCTYPE html><html><head><script>
        var playlistSelect = {{ value: 'Songs', blur() {{}} }};
        var searchInput = {{ value: '', blur() {{}} }};
        var trackList = {{ style: {{}}, children: [] }};
        var seekBar = {{ max: '200', value: '0' }};
        var audioPlayerListeners = {{}};
        var audioPlayer = {{
            paused: false, switching: false, _pendingSeek: null, _expectedDuration: 200,
            duration: 200, currentTime: 30, playbackRate: 1.0, src: 'blob:ext-test',
            active: {{ currentTime: 30 }},
            addEventListener(ev, fn) {{ audioPlayerListeners[ev] = audioPlayerListeners[ev] || []; audioPlayerListeners[ev].push(fn); }},
            play() {{ this.paused = false; (audioPlayerListeners.play || []).forEach(fn => fn()); return Promise.resolve(); }},
            pause() {{ this.paused = true; (audioPlayerListeners.pause || []).forEach(fn => fn()); }},
            instantPause() {{ this.pause(); }}
        }};
        window.__ctxEvents = [];
        window.AudioContext = window.webkitAudioContext = function() {{
            const ctx = {{
                state: 'running',
                createMediaStreamDestination() {{ return {{ stream: {{ getAudioTracks() {{ return [{{ readyState: 'live', stop() {{}} }}]; }} }} }}; }},
                createOscillator() {{ return {{ connect() {{}}, start() {{}}, disconnect() {{}}, stop() {{}} }}; }},
                createGain() {{ return {{ gain: {{ value: 1 }}, connect() {{}} }}; }},
                suspend() {{ window.__ctxEvents.push('suspend'); ctx.state = 'suspended'; return Promise.resolve(); }},
                resume() {{ window.__ctxEvents.push('resume'); ctx.state = 'running'; return Promise.resolve(); }}
            }};
            return ctx;
        }};
        window.__metaWrites = [];
        function MediaMetadata(o) {{ this.title = o.title; this.artist = o.artist; this.album = o.album; this.artwork = o.artwork; }}
        Object.defineProperty(navigator, 'mediaSession', {{
            configurable: true,
            value: {{
                _md: null, _state: 'none',
                get metadata() {{ return this._md; }},
                set metadata(v) {{
                    this._md = v;
                    window.__metaWrites.push({{ title: v ? v.title : null, stateAtWrite: this._state }});
                }},
                get playbackState() {{ return this._state; }},
                set playbackState(s) {{ this._state = s; }},
                setActionHandler() {{}},
                setPositionState() {{}}
            }}
        }});
        function setPlayUI() {{}}
        function applyShuffleUI() {{}}
        function applyRepeatUI() {{}}
        function applyAutoplayUI() {{}}
        function getThumbUrl() {{ return ''; }}
        window.publishTrackMetadata = function(tr) {{ navigator.mediaSession.metadata = new MediaMetadata({{ title: tr.title, artist: tr.channel, album: 'Songs', artwork: [] }}); }};
        </script><script>
        {self.state_content}
        isMobileDevice = true;
        hasMediaSession = true;
        window.playbackMode = 'mode2';
        globalActivePlaylist = 'Songs';
        globalActiveOriginalIndex = 0;
        allDatabases = {{ Songs: [{{ id: 't1', title: 'Track One', channel: 'Artist', duration_seconds: 200 }}] }};
        window.lastPublishedTrackKey = 't1';
        </script></head><body>
        <audio id="live-stream-anchor"></audio>
        <audio id="focus-probe"></audio>
        <script>
        const anchor = document.getElementById('live-stream-anchor');
        window.__anchorPlays = 0;
        let _anchorSo = null;
        Object.defineProperty(anchor, 'srcObject', {{ get() {{ return _anchorSo; }}, set(v) {{ _anchorSo = v; }} }});
        let _anchorPaused = true;
        Object.defineProperty(anchor, 'paused', {{ get() {{ return _anchorPaused; }}, set(v) {{ _anchorPaused = !!v; }} }});
        anchor.play = function() {{ window.__anchorPlays++; _anchorPaused = false; return Promise.resolve(); }};
        anchor.pause = function() {{ _anchorPaused = true; }};
        {self.ms_content}
        </script><script>
        (async function() {{
            const __vtKeep = setInterval(() => {{}}, 25);
            try {{
            navigator.mediaSession.metadata = new MediaMetadata({{ title: 'Track One', artist: 'Artist', album: 'Songs', artwork: [] }});
            navigator.mediaSession.playbackState = 'playing';
            window.wasPausedByUser = false;
            startLiveAudioAnchor();
            const playsInitial = window.__anchorPlays;

            // 1. External interrupt pauses Mode 2 honestly and suspends liveAudioContext
            audioPlayer.paused = true;
            (audioPlayerListeners.pause || []).forEach(fn => fn());
            const interruptedPaused = !!anchor.paused;
            const suspendedAfterInterrupt = window.__ctxEvents.includes('suspend');
            const stateAfterInterrupt = navigator.mediaSession.playbackState;

            // 2. External interrupt flushes -> AUDIOFOCUS_GAIN resumes audioPlayer synchronously
            window.__anchorPlays = 0;
            window.__ctxEvents = [];
            window.__metaWrites = [];
            audioPlayer.paused = false;
            (audioPlayerListeners.play || []).forEach(fn => fn());
            const syncAnchorPlaysAt0ms = window.__anchorPlays;
            const syncAnchorPausedAt0ms = !!anchor.paused;
            const syncResumesAt0ms = window.__ctxEvents.slice();
            const metaWritesOnResume = window.__metaWrites.slice();

            // Wait past 1000ms settle window -> deferred startLiveAudioAnchor fires cleanly
            await new Promise(r => setTimeout(r, 1150));
            const anchorPlaysAfterSettle = window.__anchorPlays;
            const anchorPausedAfterSettle = !!anchor.paused;

            // 3. Subsequent manual user pause overrides any deferral immediately
            window.wasPausedByUser = true;
            audioPlayer.paused = true;
            (audioPlayerListeners.pause || []).forEach(fn => fn());
            const manualPauseAnchorPaused = !!anchor.paused;

            return {{
                playsInitial,
                interruptedPaused,
                suspendedAfterInterrupt,
                stateAfterInterrupt,
                syncAnchorPlaysAt0ms,
                syncAnchorPausedAt0ms,
                syncResumesAt0ms,
                metaWritesOnResume,
                anchorPlaysAfterSettle,
                anchorPausedAfterSettle,
                manualPauseAnchorPaused
            }};
            }} finally {{ clearInterval(__vtKeep); }}
        }})().catch(e => ({{ error: String(e && (e.stack || e)) }})).then(res => {{
            const pre = document.createElement('pre');
            pre.id = 'rt-res';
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
                    [BROWSER_PATH, "--headless=new", "--disable-gpu", "--no-sandbox", "--virtual-time-budget=3000", f"--user-data-dir={udir}", "--dump-dom", tf_path],
                    capture_output=True, text=True, timeout=20, encoding="utf-8"
                )
            finally:
                if os.path.exists(tf_path):
                    os.remove(tf_path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        m = re.search(r'<pre id="rt-res">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(m, proc.stdout[-1000:])
        data = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&"))
        self.assertNotIn("error", data, data.get("error"))
        self.assertGreaterEqual(data["playsInitial"], 1)
        self.assertTrue(data["interruptedPaused"])
        self.assertTrue(data["suspendedAfterInterrupt"])
        self.assertEqual(data["stateAfterInterrupt"], "paused")
        # Synchronous t=0ms resume MUST NOT start OneShot anchor or resume AudioContext yet
        self.assertEqual(data["syncAnchorPlaysAt0ms"], 0)
        self.assertTrue(data["syncAnchorPausedAt0ms"])
        self.assertEqual(data["syncResumesAt0ms"], [])
        # Metadata resurrect must happen with playbackState already set to 'playing'
        self.assertEqual([w["title"] for w in data["metaWritesOnResume"]], [None, "Track One"])
        self.assertTrue(all(w["stateAtWrite"] == "playing" for w in data["metaWritesOnResume"]))
        # After 1s settle window, always-on Mode 2 anchor resumes cleanly
        self.assertEqual(data["anchorPlaysAfterSettle"], 1)
        self.assertFalse(data["anchorPausedAfterSettle"])
        # User manual pause still keeps anchor running immediately
        self.assertFalse(data["manualPauseAnchorPaused"])


if __name__ == '__main__':
    unittest.main()
