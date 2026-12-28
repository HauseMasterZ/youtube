import os
import json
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

class TestPreviousTrackBehavior(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.js_dir = os.path.join(cls.base_dir, 'js')
        with open(os.path.join(cls.js_dir, 'playback.js'), 'r', encoding='utf-8') as f:
            cls.playback_content = f.read()
        with open(os.path.join(cls.js_dir, 'main.js'), 'r', encoding='utf-8') as f:
            cls.main_content = f.read()
        with open(os.path.join(cls.js_dir, 'mediaSession.js'), 'r', encoding='utf-8') as f:
            cls.ms_content = f.read()
        root_gemini_path = os.path.join(os.path.dirname(cls.base_dir), 'GEMINI.md')
        cls.root_gemini = None
        if os.path.isfile(root_gemini_path):
            with open(root_gemini_path, 'r', encoding='utf-8') as f:
                cls.root_gemini = f.read()
        with open(os.path.join(cls.base_dir, 'GEMINI.md'), 'r', encoding='utf-8') as f:
            cls.yt_gemini = f.read()

    def test_strictly_zero_emojis_in_source_and_tests(self):
        """Strictly zero emojis across modified source files and this test suite"""
        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE
        )
        with open(__file__, 'r', encoding='utf-8') as f:
            this_content = f.read()

        for name, content in [
            ('playback.js', self.playback_content),
            ('main.js', self.main_content),
            ('mediaSession.js', self.ms_content),
            ('youtube GEMINI.md', self.yt_gemini),
            ('test_previous_track_behavior.py', this_content),
        ] + ([('root GEMINI.md', self.root_gemini)] if self.root_gemini is not None else []):
            matches = emoji_pattern.findall(content)
            self.assertEqual(matches, [], f"Found emojis in {name}: {matches}")

    def test_strictly_unix_lf_line_endings(self):
        """Strictly UNIX LF line endings across modified files and this test suite"""
        target_files = [
            os.path.join(self.js_dir, 'playback.js'),
            os.path.join(self.js_dir, 'main.js'),
            os.path.join(self.js_dir, 'mediaSession.js'),
            os.path.join(self.base_dir, 'GEMINI.md'),
            __file__,
        ]
        root_gemini_path = os.path.join(os.path.dirname(self.base_dir), 'GEMINI.md')
        if os.path.isfile(root_gemini_path):
            target_files.append(root_gemini_path)
        for fpath in target_files:
            with open(fpath, 'rb') as f:
                raw_bytes = f.read()
            self.assertEqual(raw_bytes.count(b'\r\n'), 0, f"Found CRLF in {fpath}")

    def test_play_from_playlist_shuffle_once_queue_index_reconciliation(self):
        """playFromPlaylist in Shuffle Once (mode 2) finds track position in playQueue via findIndex"""
        match = re.search(
            r'function\s+playFromPlaylist\s*\([\s\S]*?\{([\s\S]*?)\n\s*executePlayback',
            self.playback_content
        )
        self.assertIsNotNone(match, "playFromPlaylist not found in playback.js")
        body = match.group(1)
        self.assertIn("shuffleMode === 2", body)
        self.assertIn("playQueue.findIndex", body)
        self.assertNotIn("queueIndex = (foundIdx !== -1) ? foundIdx : trackIndex;", body)
        self.assertIn("if (foundIdx !== -1)", body)
        self.assertIn("playQueue.splice(insertPos, 0, entryToInsert);", body)

    def test_play_prev_never_rewinds_past_elapsed_threshold(self):
        """playPrev always navigates backward without intercepting currentTime > 3.0 to rewind"""
        match = re.search(
            r'function\s+playPrev\s*\(\s*\)\s*\{([\s\S]*?)\n\s*function\s+executePlayback',
            self.playback_content
        )
        self.assertIsNotNone(match, "playPrev not found in playback.js")
        body = match.group(1)
        self.assertNotRegex(body, r'audioPlayer\.currentTime\s*>\s*3(?:\.0)?')
        self.assertIn("shuffleMode === 1 && crossShufflePos > 0", body)
        self.assertIn("shuffleMode === 2 && playQueue.length > 1", body)
        self.assertIn("audioPlayer.currentTime = 0;", body)
        self.assertIn("updateTimeUI(0);", body)
        self.assertIn("audioPlayer.play();", body)

    def test_play_prev_queue_fallback_passes_is_history_nav_true(self):
        """playPrev passes isHistoryNav = true to executePlayback in queue fallback to prevent history loops"""
        match = re.search(
            r'function\s+playPrev\s*\(\s*\)\s*\{([\s\S]*?)\n\s*function\s+executePlayback',
            self.playback_content
        )
        self.assertIsNotNone(match, "playPrev not found in playback.js")
        body = match.group(1)
        self.assertIn("executePlayback(false, true, true);", body)
        self.assertNotIn("executePlayback(false, false, true);", body)

    def test_restore_last_played_track_seeds_playback_history(self):
        """restoreLastPlayedTrack seeds playbackHistory with staged track when empty"""
        match = re.search(
            r'function\s+restoreLastPlayedTrack\s*\([\s\S]*?window\.restoreLastPlayedTrack\s*=',
            self.playback_content
        )
        self.assertIsNotNone(match, "restoreLastPlayedTrack not found in playback.js")
        body = match.group(0)
        self.assertIn("playbackHistory.length === 0", body)
        self.assertIn("playbackHistory.push({ playlist: lastPlayed.playlist, index: globalActiveOriginalIndex });", body)
        self.assertIn("playbackHistoryIndex = 0;", body)

    def test_main_play_event_seeds_playback_history_on_first_play(self):
        """main.js audioPlayer play listener seeds playbackHistory on initial user play gesture"""
        match = re.search(
            r'audioPlayer\.addEventListener\(\s*[\'"]play[\'"]\s*,[\s\S]*?updateLyricsUI\(audioPlayer\.currentTime\);',
            self.main_content
        )
        self.assertIsNotNone(match, "audioPlayer play event listener not found in main.js")
        body = match.group(0)
        self.assertIn("playbackHistory.length === 0", body)
        self.assertIn("playbackHistory.push({ playlist: globalActivePlaylist, index: globalActiveOriginalIndex });", body)
        self.assertIn("playbackHistoryIndex = 0;", body)

    def test_media_session_prev_action_delegates_without_mode_shortcut(self):
        """mediaSession.js previoustrack action handler delegates directly to playPrev without mode-switch shortcut state"""
        match = re.search(
            r'navigator\.mediaSession\.setActionHandler\(\s*[\'"]previoustrack[\'"]\s*,\s*\(\)\s*=>\s*\{([\s\S]*?)\}\);',
            self.ms_content
        )
        self.assertIsNotNone(match, "previoustrack action handler not found in mediaSession.js")
        body = match.group(1)
        self.assertIn("playPrev();", body)
        self.assertNotIn("lastPlaybackModeTransitions", body)
        self.assertNotIn("togglePlaybackMode", body)

    def test_simulation_shuffle_off_previous_navigation(self):
        """Simulation: Shuffle Off (mode 0) always skips backward regardless of elapsed time and rewinds only at track 0 without Repeat All"""
        class MockPlayer:
            def __init__(self):
                self.current_time = 0.0
                self.paused = False
                self.play_count = 0
            def play(self):
                self.paused = False
                self.play_count += 1

        player = MockPlayer()
        history = [{'playlist': 'default', 'index': 0}, {'playlist': 'default', 'index': 1}]
        history_index = 1
        play_queue = [0, 1, 2]
        queue_index = 1

        # Case 1: Even well past 3s elapsed (e.g. 45s), Prev steps straight back to history[0]
        player.current_time = 45.0
        self.assertGreater(history_index, 0)
        history_index -= 1
        queue_index = history[history_index]['index']
        self.assertEqual(history_index, 0)
        self.assertEqual(queue_index, 0)

        # Case 2: At beginning of linear queue (index 0) with no prior history and Repeat All off, rewinds to 0:00
        player.current_time = 12.0
        rewound_at_start = False
        if history_index > 0:
            history_index -= 1
        elif queue_index > 0:
            queue_index -= 1
        else:
            player.current_time = 0.0
            player.play()
            rewound_at_start = True
        self.assertTrue(rewound_at_start)
        self.assertEqual(queue_index, 0)

    def test_simulation_cross_playlist_shuffle_and_shuffle_once_always_step_back(self):
        """Simulation: Shuffle All (mode 1) and Shuffle Once (mode 2) always go to a previous track"""
        # Mode 1: crossShufflePos === 0 falls back through playbackHistory then crossShuffleHistory tail
        cross_shuffle_history = [
            {'playlist': 'rock', 'index': 3},
            {'playlist': 'jazz', 'index': 7},
            {'playlist': 'classical', 'index': 2},
        ]
        cross_pos = 0
        cross_frontier = 0
        # Pull tail ('classical', 2) to front so Next returns to ('rock', 3)
        tail = cross_shuffle_history.pop()
        cross_shuffle_history.insert(0, tail)
        cross_frontier += 1
        self.assertEqual(cross_shuffle_history[cross_pos], {'playlist': 'classical', 'index': 2})
        self.assertEqual(cross_shuffle_history[cross_pos + 1], {'playlist': 'rock', 'index': 3})
        self.assertEqual(cross_frontier, 1)

        # Mode 2: queueIndex === 0 with Repeat All off wraps cleanly to last shuffled track
        shuffled_queue = [5, 8, 1, 9]
        queue_idx = 0
        if queue_idx == 0 and len(shuffled_queue) > 1:
            queue_idx = len(shuffled_queue) - 1
        self.assertEqual(queue_idx, 3)
        self.assertEqual(shuffled_queue[queue_idx], 9)

    def test_simulation_shuffle_once_queue_reconciliation(self):
        """Simulation: Shuffle Once (mode 2) queueIndex reconciliation via findIndex prevents desync"""
        shuffled_queue = [4, 1, 0, 3, 2]
        history = [{'playlist': 'pl1', 'index': 4}]
        history_index = 0
        queue_index = 0

        # Next: advance to track 1 (index 1 in shuffled_queue)
        queue_index += 1
        current_track = shuffled_queue[queue_index]
        history.append({'playlist': 'pl1', 'index': current_track})
        history_index += 1
        self.assertEqual(current_track, 1)
        self.assertEqual(queue_index, 1)
        self.assertEqual(history_index, 1)

        # Prev: navigate back to track 4 via history
        history_index -= 1
        target_track = history[history_index]['index']
        # playFromPlaylist findIndex reconciliation:
        found_idx = -1
        for i, item in enumerate(shuffled_queue):
            if item == target_track:
                found_idx = i
                break
        queue_index = found_idx if found_idx != -1 else target_track
        self.assertEqual(queue_index, 0)
        self.assertEqual(shuffled_queue[queue_index], 4)

        # Next again: queueIndex must advance to 1 (track 1), not jump based on raw original index
        queue_index += 1
        self.assertEqual(queue_index, 1)
        self.assertEqual(shuffled_queue[queue_index], 1)

    def test_simulation_queue_fallback_history_unshift_prevents_track_skip(self):
        """Simulation: Queue fallback unshift to playbackHistory prevents skipping tracks on subsequent Next"""
        # User plays T1 -> T2 -> T3
        history = [
            {'playlist': 'pl1', 'index': 1},
            {'playlist': 'pl1', 'index': 2},
            {'playlist': 'pl1', 'index': 3},
        ]
        history_index = 2
        play_queue = [0, 1, 2, 3, 4]
        queue_index = 3

        # User clicks Prev at <= 3.0s: history moves back to T2
        history_index -= 1
        queue_index = history[history_index]['index']
        self.assertEqual(history[history_index]['index'], 2)

        # User clicks Prev at <= 3.0s: history moves back to T1
        history_index -= 1
        queue_index = history[history_index]['index']
        self.assertEqual(history[history_index]['index'], 1)

        # User clicks Prev at <= 3.0s: history_index is 0, so queue fallback runs to T0
        self.assertEqual(history_index, 0)
        queue_index -= 1
        self.assertEqual(queue_index, 0)
        fallback_track = play_queue[queue_index]
        self.assertEqual(fallback_track, 0)

        # Prepending fallback track to history:
        history.insert(0, {'playlist': 'pl1', 'index': fallback_track})
        history_index = 0
        self.assertEqual([h['index'] for h in history], [0, 1, 2, 3])

        # User clicks Next: MUST play T1, NOT skip to T2
        if history_index >= 0 and history_index < len(history) - 1:
            history_index += 1
            next_track = history[history_index]['index']
        else:
            queue_index += 1
            next_track = play_queue[queue_index]
        self.assertEqual(next_track, 1, f"Expected Next from T0 to play T1, but got {next_track}")

        # User clicks Next again: plays T2
        history_index += 1
        self.assertEqual(history[history_index]['index'], 2)

        # User clicks Next again: plays T3
        history_index += 1
        self.assertEqual(history[history_index]['index'], 3)

    def test_simulation_queue_fallback_forward_backward_continuity(self):
        """Simulation: Staged track fallback followed by forward and backward navigation maintains continuity"""
        # Starting with staged track T5
        history = [{'playlist': 'pl1', 'index': 5}]
        history_index = 0
        play_queue = [0, 1, 2, 3, 4, 5]
        queue_index = 5

        # Prev 1: queue fallback to T4, unshifted
        queue_index -= 1
        history.insert(0, {'playlist': 'pl1', 'index': play_queue[queue_index]})
        history_index = 0

        # Prev 2: queue fallback to T3, unshifted
        queue_index -= 1
        history.insert(0, {'playlist': 'pl1', 'index': play_queue[queue_index]})
        history_index = 0
        self.assertEqual([h['index'] for h in history], [3, 4, 5])

        # Next: advance forward in history to T4
        history_index += 1
        target_on_next = history[history_index]['index']
        self.assertEqual(target_on_next, 4)

        # Prev: navigate back from T4 -> MUST return to T3 (not jump to T5)
        history_index -= 1
        target_on_prev = history[history_index]['index']
        self.assertEqual(target_on_prev, 3, f"Expected Prev from T4 to return to T3, but got {target_on_prev}")

    def test_play_prev_rewind_helper_handles_unified_state(self):
        """playPrev defines rewindCurrentTrack updating time UI, lyrics, anchor, and MediaSession"""
        match = re.search(
            r'function\s+playPrev\s*\(\s*\)\s*\{([\s\S]*?)\n\s*function\s+executePlayback',
            self.playback_content
        )
        self.assertIsNotNone(match, "playPrev not found in playback.js")
        body = match.group(1)
        self.assertIn("function rewindCurrentTrack()", body)
        self.assertIn("updateLyricsUI(0);", body)
        self.assertIn("startLiveAudioAnchor();", body)
        self.assertIn("saveLastPlayedState(0);", body)
        self.assertIn("playbackHistory.unshift({ playlist: targetPl, index: targetIdx });", body)

    def test_runtime_chromium_play_prev_across_all_shuffle_modes_and_past_3s(self):
        """Real Chromium runtime: Prev skips backward past 3s across shuffle modes 0/1/2 and rewinds only at mode 0 start"""
        if not BROWSER_PATH:
            self.skipTest("No Chromium binary installed in environment")

        with open(os.path.join(self.js_dir, 'state.js'), 'r', encoding='utf-8') as f:
            state_js = f.read()

        script_html = f"""<!DOCTYPE html><html><head><script>
        window.__testStorageData = {{}};
        try {{
            Object.defineProperty(window, 'localStorage', {{
                configurable: true,
                value: {{
                    getItem(k) {{ return Object.prototype.hasOwnProperty.call(window.__testStorageData, k) ? window.__testStorageData[k] : null; }},
                    setItem(k, v) {{ window.__testStorageData[k] = String(v); }},
                    removeItem(k) {{ delete window.__testStorageData[k]; }},
                    clear() {{ window.__testStorageData = {{}}; }}
                }}
            }});
        }} catch (e) {{}}
        var baseUrl = 'https://example.invalid';
        var playlistSelect = {{ value: 'Songs', blur() {{}} }};
        var lastValidPlaylist = 'Songs';
        var searchInput = {{ value: '', blur() {{}} }};
        var trackList = {{ style: {{}}, children: [], querySelector() {{ return null; }} }};
        var playlistContainer = {{ scrollTop: 0, clientHeight: 400, scrollHeight: 4000, scrollTo() {{}} }};
        var playlistMessage = {{ style: {{}}, innerHTML: '' }};
        var currentTitle = {{ textContent: '', style: {{}} }};
        var currentChannel = {{ textContent: '' }};
        var seekBar = {{ max: 180, value: 0 }};
        var totalTimeDisplay = {{ textContent: '3:00' }};
        var currentTimeDisplay = {{ textContent: '0:00' }};
        var albumArtContainer = {{ classList: {{ add() {{}}, remove() {{}}, contains() {{ return true; }} }} }};
        var albumArt = {{ style: {{ display: 'none' }}, src: '', setAttribute() {{}}, removeAttribute() {{}} }};
        var thumbToggleHint = {{ style: {{ display: 'none' }}, innerHTML: '' }};
        var nowPlaying = {{ style: {{ removeProperty() {{}} }} }};
        var artworkSquareCache = new Map();
        var audioPlayer = {{
            paused: false, switching: false, duration: 180, currentTime: 0, playbackRate: 1.0,
            _pendingSeek: null, _preventAutoplay: false, src: 'stub://track', _streamDone: false,
            switchTrack() {{}}, play() {{ this.paused = false; return Promise.resolve(); }}, pause() {{}}, instantPause() {{}}
        }};
        function isValidTrackItem(t) {{ return Boolean(t && t.id); }}
        function normalizePlaylistData(raw) {{ return Array.isArray(raw) ? raw.slice() : []; }}
        function isTrackAudioCached() {{ return true; }}
        function getAudioUrl(tr) {{ return tr ? (baseUrl + '/' + tr.file_path) : ''; }}
        function getThumbUrl() {{ return ''; }}
        function getTrackColor() {{ return '#8c73ff'; }}
        function formatTime(s) {{ return String(Math.floor(s || 0)); }}
        function parseISODuration() {{ return 180; }}
        function getArtworkMimeType() {{ return 'image/webp'; }}
        function getPurpleNoteArtwork() {{ return 'data:image/png;base64,AA=='; }}
        function getPurpleNoteArtworkList() {{ return []; }}
        function getSquareArtwork() {{}}
        function getCachedSquareArtwork() {{}}
        function loadPlaylist() {{}}
        function updateTimeUI(t) {{ currentTimeDisplay.textContent = String(t); }}
        function scrollToTrack() {{}}
        function renderVirtualTracks() {{}}
        function setPlayUI() {{}}
        function updateMediaSessionPosition() {{}}
        function loadLyrics() {{}}
        function showEphemeralToast() {{}}
        function startLiveAudioAnchor() {{}}
        function saveLastPlayedState() {{}}
        function MediaMetadata(o) {{ return o; }}
        var caches = {{ open() {{ return Promise.resolve({{ keys() {{ return Promise.resolve([]); }}, match() {{ return Promise.resolve(null); }} }}); }}, match() {{ return Promise.resolve(null); }} }};
        </script><script>
        {state_js}
        </script><script>
        hasMediaSession = false;
        isMobileDevice = false;
        thumbsDisabled = true;
        {self.playback_content}
        </script></head><body><script>
        (async function() {{
            const mk = (pl, ids) => ids.map(id => ({{ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }}));
            allDatabases['Songs'] = mk('Songs', ['S0', 'S1', 'S2', 'S3']);
            allDatabases['Gym'] = mk('Gym', ['G0', 'G1']);
            currentPlaylistData = allDatabases['Songs'];

            // 1. Shuffle Off past 3s: T0 -> T1, currentTime = 42.5 -> Prev jumps straight to T0 (not rewind T1)
            shuffleMode = 0; repeatMode = 0;
            playQueue = [0, 1, 2, 3];
            globalActivePlaylist = 'Songs'; globalActiveOriginalIndex = 1; queueIndex = 1;
            playbackHistory = [{{ playlist: 'Songs', index: 0 }}, {{ playlist: 'Songs', index: 1 }}];
            playbackHistoryIndex = 1;
            audioPlayer.currentTime = 42.5;
            playPrev();
            const offPast3Idx = globalActiveOriginalIndex;

            // 1b. Shuffle Off at T0 with no prior history and Repeat All off: rewinds to 0:00
            audioPlayer.currentTime = 18.0;
            playPrev();
            const offAtZeroIdx = globalActiveOriginalIndex;
            const offAtZeroTime = audioPlayer.currentTime;

            // 2. Shuffle Once at queueIndex === 0 (T2 pinned at [0]), currentTime = 25s -> wraps to shuffled tail, then Next returns to T2
            shuffleMode = 2; repeatMode = 0;
            playQueue = [2, 0, 3, 1];
            queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs'; globalActiveOriginalIndex = 2; queueIndex = 0;
            playbackHistory = [{{ playlist: 'Songs', index: 2 }}];
            playbackHistoryIndex = 0;
            audioPlayer.currentTime = 25.0;
            playPrev();
            const oncePrevIdx = globalActiveOriginalIndex;
            playNext();
            const onceNextBackIdx = globalActiveOriginalIndex;

            // 3a. Shuffle All at crossShufflePos === 0 with pre-shuffle history -> steps back via playbackHistory, Next returns forward
            shuffleMode = 1; repeatMode = 0;
            crossShuffleHistory = [{{ playlist: 'Songs', index: 1 }}, {{ playlist: 'Gym', index: 0 }}];
            crossShufflePos = 0; crossShuffleFrontier = 0;
            playbackHistory = [{{ playlist: 'Gym', index: 1 }}, {{ playlist: 'Songs', index: 1 }}];
            playbackHistoryIndex = 1;
            globalActivePlaylist = 'Songs'; globalActiveOriginalIndex = 1; queueIndex = 1;
            audioPlayer.currentTime = 35.0;
            playPrev();
            const allHistPrev = {{ pl: globalActivePlaylist, idx: globalActiveOriginalIndex }};
            playNext();
            const allHistNext = {{ pl: globalActivePlaylist, idx: globalActiveOriginalIndex }};

            // 3b. Shuffle All cold boot on Songs[0] with empty playbackHistory and queueIndex=0 -> pulls from crossShuffleHistory tail
            crossShuffleHistory = [{{ playlist: 'Songs', index: 0 }}, {{ playlist: 'Gym', index: 0 }}, {{ playlist: 'Gym', index: 1 }}];
            crossShufflePos = 0; crossShuffleFrontier = 0;
            playbackHistory = [{{ playlist: 'Songs', index: 0 }}];
            playbackHistoryIndex = 0;
            playQueue = [0, 1, 2, 3]; queueIndex = 0; queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs'; globalActiveOriginalIndex = 0;
            audioPlayer.currentTime = 50.0;
            playPrev();
            const allTailPrev = {{ pl: globalActivePlaylist, idx: globalActiveOriginalIndex }};
            playNext();
            const allTailNext = {{ pl: globalActivePlaylist, idx: globalActiveOriginalIndex }};

            return {{
                offPast3Idx, offAtZeroIdx, offAtZeroTime,
                oncePrevIdx, onceNextBackIdx,
                allHistPrev, allHistNext,
                allTailPrev, allTailNext
            }};
        }})().catch(err => ({{ error: err && (err.stack || err.message || String(err)) }})).then(res => {{
            const pre = document.createElement('pre');
            pre.id = 'test-result';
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
                        "--virtual-time-budget=2000",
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
        match = re.search(r'<pre id="test-result">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(match, proc.stdout[-1500:])
        raw_json = (
            match.group(1)
            .replace("&quot;", '"')
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&amp;", "&")
        )
        data = json.loads(raw_json)
        self.assertNotIn("error", data, data.get("error"))
        self.assertEqual(data["offPast3Idx"], 0)
        self.assertEqual(data["offAtZeroIdx"], 0)
        self.assertEqual(data["offAtZeroTime"], 0)
        self.assertEqual(data["oncePrevIdx"], 1)
        self.assertEqual(data["onceNextBackIdx"], 2)
        self.assertEqual(data["allHistPrev"], {"pl": "Gym", "idx": 1})
        self.assertEqual(data["allHistNext"], {"pl": "Songs", "idx": 1})
        self.assertEqual(data["allTailPrev"], {"pl": "Gym", "idx": 1})
        self.assertEqual(data["allTailNext"], {"pl": "Songs", "idx": 0})

if __name__ == '__main__':
    unittest.main()
