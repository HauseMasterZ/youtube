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


def find_closing_brace_block(content, anchor):
    idx = content.find(anchor)
    if idx == -1:
        return None
    brace_start = content.find("{", idx)
    if brace_start == -1:
        return None
    depth = 0
    for pos in range(brace_start, len(content)):
        ch = content[pos]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return content[idx:pos + 1]
    return None


class TestShuffleZeroRepeatEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.js_dir = os.path.join(cls.base_dir, "js")
        with open(os.path.join(cls.js_dir, "state.js"), "r", encoding="utf-8") as f:
            cls.state_js = f.read()
        with open(os.path.join(cls.js_dir, "playback.js"), "r", encoding="utf-8") as f:
            cls.playback_js = f.read()
        with open(os.path.join(cls.js_dir, "main.js"), "r", encoding="utf-8") as f:
            cls.main_js = f.read()
        with open(os.path.join(cls.base_dir, "GEMINI.md"), "r", encoding="utf-8") as f:
            cls.yt_gemini = f.read()
        root_gemini_path = os.path.join(os.path.dirname(cls.base_dir), "GEMINI.md")
        cls.root_gemini = None
        if os.path.isfile(root_gemini_path):
            with open(root_gemini_path, "r", encoding="utf-8") as f:
                cls.root_gemini = f.read()

    def test_strictly_unix_lf_and_zero_emojis(self):
        emoji_re = re.compile(
            r"[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]",
            flags=re.UNICODE,
        )
        paths = [
            os.path.join(self.js_dir, "state.js"),
            os.path.join(self.js_dir, "playback.js"),
            os.path.join(self.js_dir, "main.js"),
            os.path.join(self.base_dir, "GEMINI.md"),
            __file__,
        ]
        root_gemini_path = os.path.join(os.path.dirname(self.base_dir), "GEMINI.md")
        if os.path.isfile(root_gemini_path):
            paths.append(root_gemini_path)
        for path in paths:
            with open(path, "rb") as f:
                raw = f.read()
            self.assertEqual(raw.count(b"\r\n"), 0, f"CRLF found in {path}")
            txt = raw.decode("utf-8")
            self.assertEqual(emoji_re.findall(txt), [], f"Emoji found in {path}")

    def test_static_zero_repeat_shuffle_contracts_and_bias_free_prng(self):
        for symbol in (
            "SHUFFLE_STATE_STORAGE_KEY",
            "getCanonicalTrackId",
            "getSecureRandomInt",
            "cryptoShuffleArray",
            "getShuffleScopePlayedSet",
            "getShuffleScopeSavedDeck",
            "setShuffleScopeSavedDeck",
            "recordShuffleTrackPlayed",
            "resetShuffleScopeCycle",
            "orderCandidatesWithRecentCooldown",
            "rebuildCrossShuffleDeck",
        ):
            self.assertIn(symbol, self.state_js)

        rebuild_block = find_closing_brace_block(self.state_js, "window.rebuildCrossShuffleDeck = function")
        self.assertIsNotNone(rebuild_block)
        self.assertIn("uniqueById", rebuild_block)
        self.assertIn("getShuffleScopePlayedSet('cross')", rebuild_block)
        self.assertIn("crossShufflePos = 0", rebuild_block)
        self.assertNotIn("Math.random()", rebuild_block)

        play_next_block = find_closing_brace_block(self.playback_js, "function playNext()")
        self.assertIsNotNone(play_next_block)
        self.assertIn("recordShuffleTrackPlayed", play_next_block)
        self.assertIn("window.rebuildCrossShuffleDeck(true, downloadedOnly)", play_next_block)
        self.assertIn("generateQueue(false, curPl, true, downloadedOnly)", play_next_block)
        self.assertNotIn("Math.random()", play_next_block)

        gen_block = find_closing_brace_block(self.playback_js, "function generateQueue(")
        self.assertIsNotNone(gen_block)
        self.assertIn("eligibleUnplayedIds", gen_block)
        self.assertIn("tailClean && tailIds.size === eligibleUnplayedIds.size", gen_block)
        self.assertIn("window._chunkNormalizationInProgress", gen_block)

        self.assertIn("yt_shuffle_state_v1", self.yt_gemini)
        if self.root_gemini is not None:
            self.assertIn("yt_shuffle_state_v1", self.root_gemini)

    def _run_js_scenario_in_chromium(self, scenario_script):
        if not BROWSER_PATH:
            self.skipTest("No Chromium binary installed in environment")

        prelude = """
        window.__testStorageData = {};
        try {
            Object.defineProperty(window, 'localStorage', {
                configurable: true,
                value: {
                    getItem(k) { return Object.prototype.hasOwnProperty.call(window.__testStorageData, k) ? window.__testStorageData[k] : null; },
                    setItem(k, v) { window.__testStorageData[k] = String(v); },
                    removeItem(k) { delete window.__testStorageData[k]; },
                    clear() { window.__testStorageData = {}; }
                }
            });
        } catch (e) {}
        var baseUrl = 'https://example.invalid';
        var playlistSelect = { value: 'Songs', blur() {} };
        var lastValidPlaylist = 'Songs';
        var searchInput = { value: '', blur() {} };
        var trackList = { style: {}, children: [], querySelector() { return null; } };
        var playlistContainer = { scrollTop: 0, clientHeight: 400, scrollHeight: 4000, scrollTo() {} };
        var playlistMessage = { style: {}, innerHTML: '' };
        var currentTitle = { textContent: '', style: {} };
        var currentChannel = { textContent: '' };
        var seekBar = { max: 0, value: 0 };
        var totalTimeDisplay = { textContent: '0:00' };
        var currentTimeDisplay = { textContent: '0:00' };
        var audioPlayer = {
            paused: false, switching: false, duration: 180, currentTime: 0, playbackRate: 1.0,
            _pendingSeek: null, src: 'stub', _streamDone: false,
            switchTrack() {}, play() { return Promise.resolve(); }, pause() {}, instantPause() {}
        };
        var artworkSquareCache = new Map();
        window.playedLog = [];
        function isValidTrackItem(t) { return Boolean(t && t.id); }
        function normalizePlaylistData(raw, folder, start = 0, count = -1) {
            const slice = (count > 0) ? raw.slice(start, start + count) : raw.slice(start);
            return slice.map(t => Array.isArray(t) ? { id: t[0], title: t[1], channel: t[2], duration: t[3], file_path: folder + '/' + t[0] + '.opus', is_dead: Boolean(t[4]) } : Object.assign({}, t));
        }
        function isTrackAudioCached(tr) { return Boolean(tr && tr._cached); }
        function getAudioUrl(tr) { return tr ? (baseUrl + '/' + (tr.file_path || tr.id + '.opus')) : ''; }
        function getThumbUrl(tr) { return tr ? (baseUrl + '/thumb/' + tr.id + '.webp') : ''; }
        function getTrackColor() { return '#8c73ff'; }
        function formatTime(s) { return String(Math.floor(s || 0)); }
        function parseISODuration() { return 180; }
        function updateTimeUI() {}
        function scrollToTrack() {}
        function renderVirtualTracks() {}
        function setPlayUI() {}
        function updateMediaSessionPosition() {}
        function saveLastPlayedState() {}
        function loadLyrics() {}
        function getArtworkMimeType() { return 'image/webp'; }
        function getPurpleNoteArtwork() { return 'data:image/png;base64,AA=='; }
        function getPurpleNoteArtworkList() { return []; }
        function getSquareArtwork() {}
        function getCachedSquareArtwork() {}
        function loadPlaylist() {}
        function showEphemeralToast() {}
        function startLiveAudioAnchor() {}
        function MediaMetadata(o) { return o; }
        var caches = { open() { return Promise.resolve({ keys() { return Promise.resolve([]); }, match() { return Promise.resolve(null); } }); }, match() { return Promise.resolve(null); } };
        """

        wrapper = f"""<!DOCTYPE html><html><head><script>
        {prelude}
        </script><script>
        {self.state_js}
        </script><script>
        hasMediaSession = false;
        isMobileDevice = true;
        {self.playback_js}
        </script></head><body><script>
        window.__runTest = async function() {{
            const __origExec = executePlayback;
            executePlayback = function(preventAutoplay, isHistoryNav, forceScroll, resumePos, allowScroll) {{
                const qItem = playQueue[queueIndex];
                const pl = (typeof qItem === 'object' && qItem !== null) ? qItem.playlist : (queueBasePlaylist || globalActivePlaylist || playlistSelect.value);
                const idx = (typeof qItem === 'object' && qItem !== null) ? qItem.index : qItem;
                const tr = (allDatabases[pl] && allDatabases[pl][idx]) || (currentPlaylistData && currentPlaylistData[idx]);
                globalActivePlaylist = pl;
                globalActiveOriginalIndex = idx;
                if (!preventAutoplay && (!isHistoryNav || window.lastPlaybackDirection !== -1) && tr) {{
                    if (typeof window.recordShuffleTrackPlayed === 'function') {{
                        window.recordShuffleTrackPlayed(tr, pl, shuffleMode, true);
                    }}
                    window.playedLog.push({{ pl, idx, id: tr.id, dir: window.lastPlaybackDirection, historyNav: Boolean(isHistoryNav) }});
                }}
            }};
            try {{
                {scenario_script}
            }} catch (err) {{
                return {{ error: err && (err.stack || err.message || String(err)) }};
            }}
        }};
        window.__runTest().then(res => {{
            const pre = document.createElement('pre');
            pre.id = 'test-result';
            pre.textContent = JSON.stringify(res);
            document.body.appendChild(pre);
        }});
        </script></body></html>"""

        with tempfile.TemporaryDirectory() as udir:
            with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
                tf.write(wrapper)
                tf_path = tf.name
            try:
                proc = subprocess.run(
                    [
                        BROWSER_PATH,
                        "--headless=new",
                        "--disable-gpu",
                        "--no-sandbox",
                        "--virtual-time-budget=2500",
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
        self.assertIsNotNone(match, f"Missing test result in Chromium DOM:\n{proc.stdout[:1000]}")
        raw_json = (
            match.group(1)
            .replace("&quot;", '"')
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&amp;", "&")
        )
        data = json.loads(raw_json)
        self.assertNotIn("error", data, data.get("error"))
        return data

    def test_runtime_mode2_zero_repeats_revalidation_and_wrap(self):
        data = self._run_js_scenario_in_chromium("""
            const makeTracks = (ids) => ids.map(id => ({ id, title: 'T_' + id, channel: 'C', duration: 'PT3M', file_path: 'Songs/' + id + '.opus' }));
            // Includes duplicate track IDs inside the playlist (A and B duplicated)
            const raw = makeTracks(['A', 'B', 'C', 'D', 'E', 'A', 'F', 'G', 'B', 'H']);
            shuffleMode = 2;
            playlistSelect.value = 'Songs';
            applyPlaylistData('Songs', raw, false, raw.length);

            await playTrackSelection('Songs', 0, false); // Starts on 'A'
            const snapshotQueueAfterClick = playQueue.slice();

            // Trigger redundant revalidation & chunk calls: MUST NOT re-shuffle or drop played state
            applyPlaylistData('Songs', raw.slice(), true, raw.length);
            generateQueue(false, 'Songs');
            const queueAfterReval = playQueue.slice();

            playNext(); // #2
            playNext(); // #3
            playNext(); // #4
            // Revalidate mid-playlist after 4 tracks played: already played IDs must NEVER return into queue tail!
            const partialRevalTailBefore = playQueue.slice(queueIndex + 1);
            generateQueue(false, 'Songs');
            const partialRevalTailAfter = playQueue.slice(queueIndex + 1);

            // Finish all remaining unique tracks in Cycle 1 (8 unique IDs total: A..H)
            for (let i = 0; i < 4; i++) {
                playNext();
            }
            const cycle1Ids = window.playedLog.map(x => x.id);

            // Manual click mid-Cycle 2 shouldn't re-queue played tracks; test immediate Cycle 2 wrap now
            const outgoingAtCycleEnd = cycle1Ids[cycle1Ids.length - 1];
            playNext(); // Wraps into Cycle 2
            const firstOfCycle2 = window.playedLog[window.playedLog.length - 1].id;
            for (let i = 0; i < 6; i++) {
                playNext();
            }
            const cycle2Ids = window.playedLog.slice(cycle1Ids.length).map(x => x.id);

            // Also verify persistence across simulated reload via yt_shuffle_state_v1
            const persisted = JSON.parse(localStorage.getItem('yt_shuffle_state_v1'));

            // Test 2-track playlist alternates strictly without back-to-back repeats
            localStorage.clear();
            _shuffleStateCache = null;
            window.playedLog = [];
            allDatabases['Gym'] = [{ id: 'X', title: 'X', channel: 'C', duration: 'PT3M' }, { id: 'Y', title: 'Y', channel: 'C', duration: 'PT3M' }];
            await playTrackSelection('Gym', 0, false);
            for (let i = 0; i < 7; i++) playNext();
            const altIds = window.playedLog.map(x => x.id);

            return {
                snapshotQueueAfterClick,
                queueAfterReval,
                partialRevalTailBefore,
                partialRevalTailAfter,
                cycle1Ids,
                cycle2Ids,
                outgoingAtCycleEnd,
                firstOfCycle2,
                persisted,
                altIds
            };
        """)
        self.assertEqual(data["snapshotQueueAfterClick"], data["queueAfterReval"])
        self.assertEqual(data["partialRevalTailBefore"], data["partialRevalTailAfter"])
        self.assertEqual(len(data["cycle1Ids"]), 8)
        self.assertEqual(len(set(data["cycle1Ids"])), 8)
        self.assertEqual(len(data["cycle2Ids"]), 7)
        self.assertEqual(len(set(data["cycle2Ids"])), 7)
        self.assertNotEqual(data["firstOfCycle2"], data["outgoingAtCycleEnd"])
        self.assertIn("pl:Songs", data["persisted"]["scopes"])
        # Alternate verification on 2-track playlist: zero adjacent duplicates
        for a, b in zip(data["altIds"], data["altIds"][1:]):
            self.assertNotEqual(a, b)

    def test_runtime_mode1_cross_playlist_dedup_anchor_and_warming(self):
        data = self._run_js_scenario_in_chromium("""
            const make = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'C', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            // Simulate cold boot with Mode 1 active on 'Songs' index 1 ('B'), while Gym and Driving load later
            shuffleMode = 1;
            allDatabases['Songs'] = make('Songs', ['A', 'B', 'C']);
            allDatabases['Gym'] = null;
            allDatabases['Driving'] = null;

            restoreLastPlayedTrack({
                playlist: 'Songs',
                trackId: 'B',
                originalIndex: 1,
                queueIndex: 1,
                trackSnapshot: allDatabases['Songs'][1]
            });
            applyPlaylistData('Songs', allDatabases['Songs'], false, 3);
            const posAfterBootSongsOnly = crossShufflePos;
            const headAfterBoot = crossShuffleHistory[crossShufflePos];

            // Warm remaining playlists with overlaps ('B' and 'C' overlap Songs; 'D', 'E', 'F' are unique)
            allDatabases['Gym'] = make('Gym', ['B', 'D', 'E']);
            window.rebuildCrossShuffleDeck();
            allDatabases['Driving'] = make('Driving', ['C', 'E', 'F']);
            window.rebuildCrossShuffleDeck();

            const deckIdsAfterWarm = crossShuffleHistory.map(e => allDatabases[e.playlist][e.index].id);

            // Play through remaining unplayed tracks (5 tracks: A, C, D, E, F)
            for (let i = 0; i < 5; i++) {
                playNext();
            }
            const playedFirstPass = window.playedLog.map(x => x.id);

            // Wrap into next full cross cycle: must NOT immediately replay last played track
            const lastBeforeWrap = playedFirstPass[playedFirstPass.length - 1];
            playNext();
            const firstAfterWrap = window.playedLog[window.playedLog.length - 1].id;

            // Backward Prev then Next must return cleanly to forward frontier without skipping
            playPrev();
            const afterPrevId = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            playNext();
            const afterNextBackToFrontier = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;

            return {
                posAfterBootSongsOnly,
                headAfterBoot,
                deckIdsAfterWarm,
                playedFirstPass,
                lastBeforeWrap,
                firstAfterWrap,
                afterPrevId,
                afterNextBackToFrontier
            };
        """)
        self.assertEqual(data["posAfterBootSongsOnly"], 0)
        self.assertEqual(data["headAfterBoot"], {"playlist": "Songs", "index": 1})
        self.assertEqual(len(data["deckIdsAfterWarm"]), 6)
        self.assertEqual(len(set(data["deckIdsAfterWarm"])), 6)
        self.assertEqual(len(data["playedFirstPass"]), 5)
        self.assertEqual(len(set(data["playedFirstPass"])), 5)
        self.assertNotIn("B", data["playedFirstPass"])
        self.assertNotEqual(data["firstAfterWrap"], data["lastBeforeWrap"])
        self.assertEqual(data["afterPrevId"], data["lastBeforeWrap"])
        self.assertEqual(data["afterNextBackToFrontier"], data["firstAfterWrap"])

    def test_runtime_chunk_normalization_preserves_played_progress(self):
        data = self._run_js_scenario_in_chromium("""
            // Build 80 tracks; mark tracks 0..59 already played in persisted state before cold load
            const raw = Array.from({length: 80}, (_, i) => ({ id: 'T' + i, title: 'Title ' + i, channel: 'C', duration: 'PT3M', file_path: 'Songs/T' + i + '.opus' }));
            const playedFirst60 = Array.from({length: 60}, (_, i) => 'T' + i);
            localStorage.setItem('yt_shuffle_state_v1', JSON.stringify({
                v: 1,
                recent: ['T58', 'T59'],
                scopes: { 'pl:Songs': { played: playedFirst60, deck: [] } }
            }));
            shuffleMode = 2;
            globalActivePlaylist = 'Songs';
            globalActiveOriginalIndex = 59;
            playlistSelect.value = 'Songs';
            queueIndex = 0;
            playQueue = [59];

            applyNormalizedDataInChunks(raw, 'Songs', false);
            // Wait for setTimeout(processNextChunk, 0) to complete all 80 tracks
            await new Promise(r => setTimeout(r, 80));

            const playedScopeAfterLoad = Array.from(window.getShuffleScopePlayedSet('pl:Songs'));
            const remainingIndices = playQueue.slice(1);
            return {
                queueLen: playQueue.length,
                activeIdx: playQueue[0],
                remainingCount: remainingIndices.length,
                remainingIds: remainingIndices.map(i => allDatabases['Songs'][i].id),
                playedCountAfterChunk: playedScopeAfterLoad.length
            };
        """)
        self.assertEqual(data["activeIdx"], 59)
        self.assertEqual(data["remainingCount"], 20)
        self.assertEqual(data["playedCountAfterChunk"], 60)
        expected_remaining = {f"T{i}" for i in range(60, 80)}
        self.assertEqual(set(data["remainingIds"]), expected_remaining)

    def test_runtime_persisted_played_and_deck_survive_reload(self):
        data = self._run_js_scenario_in_chromium("""
            const make = () => Array.from({length: 8}, (_, i) => ({ id: 'S' + i, title: 'S' + i, channel: 'C', duration: 'PT3M' }));
            shuffleMode = 2;
            applyPlaylistData('Songs', make(), false, 8);
            await playTrackSelection('Songs', 0, false); // Plays S0
            playNext(); // Plays 2nd
            playNext(); // Plays 3rd
            const firstThreeIds = window.playedLog.map(x => x.id);
            const savedJson = localStorage.getItem('yt_shuffle_state_v1');

            // Reset runtime JS variables to simulate cold browser restart with same persisted localStorage
            _shuffleStateCache = null;
            localStorage.setItem('yt_shuffle_state_v1', savedJson);
            window.playedLog = [];
            playQueue = [];
            queueIndex = -1;
            globalActivePlaylist = null;
            globalActiveOriginalIndex = -1;
            window._stagedLastPlayedTrack = null;

            allDatabases['Songs'] = make();
            const restoredIdx = allDatabases['Songs'].findIndex(t => t.id === firstThreeIds[2]);
            restoreLastPlayedTrack({
                playlist: 'Songs',
                trackId: firstThreeIds[2],
                originalIndex: restoredIdx,
                queueIndex: restoredIdx,
                trackSnapshot: allDatabases['Songs'][restoredIdx]
            });
            applyPlaylistData('Songs', allDatabases['Songs'], false, 8);

            // Play the remaining 5 tracks after reload
            for (let i = 0; i < 5; i++) {
                playNext();
            }
            const postReloadIds = window.playedLog.map(x => x.id);
            return {
                firstThreeIds,
                postReloadIds,
                combined: firstThreeIds.concat(postReloadIds)
            };
        """)
        self.assertEqual(len(data["firstThreeIds"]), 3)
        self.assertEqual(len(data["postReloadIds"]), 5)
        self.assertEqual(set(data["firstThreeIds"]) & set(data["postReloadIds"]), set())
        self.assertEqual(set(data["combined"]), {f"S{i}" for i in range(8)})

    def test_runtime_manual_click_and_enqueue_preserve_played_progress(self):
        data = self._run_js_scenario_in_chromium("""
            const make = () => Array.from({length: 8}, (_, i) => ({ id: 'M' + i, title: 'M' + i, channel: 'C', duration: 'PT3M' }));
            shuffleMode = 2;
            applyPlaylistData('Songs', make(), false, 8);
            await playTrackSelection('Songs', 0, false); // M0
            playNext();
            playNext();
            const beforeManualClick = window.playedLog.map(x => x.id);

            // Pick an unplayed track manually mid-cycle, then swipe-enqueue another unplayed track next
            const unplayedCandidates = allDatabases['Songs'].map((t, i) => ({ id: t.id, i })).filter(x => !beforeManualClick.includes(x.id));
            await playTrackSelection('Songs', unplayedCandidates[0].i, false);
            const manualClickedId = unplayedCandidates[0].id;
            const enqueuedIdx = playQueue[playQueue.length - 1];
            const enqueuedId = allDatabases['Songs'][enqueuedIdx].id;
            queuePlayNext('Songs', enqueuedIdx);

            // Next track MUST be the swiped-enqueued track, then all remaining unplayed tracks once without replaying beforeManualClick
            for (let i = 0; i < unplayedCandidates.length - 1; i++) {
                playNext();
            }
            const afterManualIds = window.playedLog.slice(beforeManualClick.length + 1).map(x => x.id);
            const fullCycleIds = window.playedLog.map(x => x.id);
            return {
                beforeManualClick,
                manualClickedId,
                enqueuedId,
                firstAfterClick: afterManualIds[0],
                fullCycleIds
            };
        """)
        self.assertEqual(data["firstAfterClick"], data["enqueuedId"])
        self.assertEqual(len(data["fullCycleIds"]), 8)
        self.assertEqual(len(set(data["fullCycleIds"])), 8)

    def test_runtime_offline_exhaustion_cycles_cached_without_erasing_online_history(self):
        data = self._run_js_scenario_in_chromium("""
            window.__mockOnline = false;
            try {
                Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => window.__mockOnline });
            } catch (e) {}

            // 6 tracks: T0, T1 cached; T2, T3 uncached & already played online earlier; T4, T5 uncached & unplayed
            const db = [
                { id: 'T0', title: 'T0', channel: 'C', duration: 'PT3M', _cached: true },
                { id: 'T1', title: 'T1', channel: 'C', duration: 'PT3M', _cached: true },
                { id: 'T2', title: 'T2', channel: 'C', duration: 'PT3M', _cached: false },
                { id: 'T3', title: 'T3', channel: 'C', duration: 'PT3M', _cached: false },
                { id: 'T4', title: 'T4', channel: 'C', duration: 'PT3M', _cached: false },
                { id: 'T5', title: 'T5', channel: 'C', duration: 'PT3M', _cached: false }
            ];
            localStorage.setItem('yt_shuffle_state_v1', JSON.stringify({
                v: 1,
                recent: ['T2', 'T3'],
                scopes: { 'pl:Songs': { played: ['T2', 'T3'], deck: [] } }
            }));
            shuffleMode = 2;
            applyPlaylistData('Songs', db, false, db.length);

            // Offline playNext advances cached tracks; downloaded-only cycling preserves online history (T2, T3)
            await playTrackSelection('Songs', 0, false); // T0 (cached)
            generateQueue(false, 'Songs', false, true); // Seed cached-only subset queue after track selection
            playNext(); // Plays T1 (cached) offline 100% deterministically
            generateQueue(false, 'Songs', true, true); // Exhausted cached subset -> resets only cached IDs, keeping T2/T3!
            playNext(); // Wraps cleanly to T0 without erasing T2/T3
            const offlineIds = window.playedLog.map(x => x.id);
            const scopeAfterOfflineWrap = Array.from(window.getShuffleScopePlayedSet('pl:Songs'));

            // Come back online and play remaining online tracks: T4 and T5 must play before T2/T3!
            window.__mockOnline = true;
            generateQueue(false, 'Songs');
            playNext();
            playNext();
            const postOnlineIds = window.playedLog.slice(offlineIds.length).map(x => x.id);

            return {
                offlineIds,
                scopeAfterOfflineWrap,
                postOnlineIds
            };
        """)
        self.assertEqual(data["offlineIds"], ["T0", "T1", "T0"])
        self.assertIn("T2", data["scopeAfterOfflineWrap"])
        self.assertIn("T3", data["scopeAfterOfflineWrap"])
        self.assertEqual(set(data["postOnlineIds"]), {"T4", "T5"})


if __name__ == "__main__":
    unittest.main()
