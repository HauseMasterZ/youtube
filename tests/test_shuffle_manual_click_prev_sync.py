import json
import os
import re
import subprocess
import unittest


class TestShuffleManualClickPrevSync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.base_dir = base_dir
        with open(os.path.join(base_dir, "js", "state.js"), "r", encoding="utf-8") as f:
            cls.state_js = f.read()
        with open(os.path.join(base_dir, "js", "playback.js"), "r", encoding="utf-8") as f:
            cls.playback_js = f.read()
        with open(__file__, "r", encoding="utf-8") as f:
            cls.test_src = f.read()

    def _run_node(self, scenario_js):
        prelude = f"""
const vm = require('vm');
const storage = Object.create(null);
const sandbox = {{
  console,
  process,
  crypto: require('crypto').webcrypto,
  URL,
  setTimeout,
  clearTimeout,
  Uint32Array,
  Map,
  Set,
  Array,
  Object,
  Math,
  Date,
  JSON,
  Promise,
  RegExp,
  Number,
  String,
  Boolean,
  Error,
  parseInt,
  parseFloat,
  isNaN,
  isFinite,
  localStorage: {{
    getItem: (k) => Object.prototype.hasOwnProperty.call(storage, k) ? storage[k] : null,
    setItem: (k, v) => {{ storage[k] = String(v); }},
    removeItem: (k) => {{ delete storage[k]; }},
    clear: () => {{ for (const k of Object.keys(storage)) delete storage[k]; }},
  }},
  navigator: {{ onLine: true, userAgent: 'Mozilla/5.0' }},
  document: {{
    hidden: false,
    activeElement: null,
    documentElement: {{ style: {{ setProperty: () => {{}}, removeProperty: () => {{}} }} }},
    getElementById: () => null,
    addEventListener: () => {{}},
    querySelectorAll: () => [],
  }},
  caches: {{
    open: async () => ({{ match: async () => null, keys: async () => [], put: async () => {{}} }}),
    match: async () => null,
  }},
  window: null,
  baseUrl: 'https://example.invalid',
  playlistSelect: {{ value: 'Songs', blur() {{}} }},
  lastValidPlaylist: 'Songs',
  searchInput: {{ value: '', blur() {{}} }},
  trackList: {{ style: {{}}, children: [], querySelector() {{ return null; }} }},
  playlistContainer: {{ scrollTop: 0, clientHeight: 400, scrollHeight: 4000, scrollTo() {{}} }},
  playlistMessage: {{ style: {{}}, innerHTML: '' }},
  currentTitle: {{ textContent: '', style: {{}} }},
  currentChannel: {{ textContent: '' }},
  seekBar: {{ max: 180, value: 0 }},
  totalTimeDisplay: {{ textContent: '3:00' }},
  currentTimeDisplay: {{ textContent: '0:00' }},
  albumArtContainer: {{ classList: {{ add() {{}}, remove() {{}}, contains() {{ return true; }} }} }},
  albumArt: {{ style: {{ display: 'none' }}, src: '', setAttribute() {{}}, removeAttribute() {{}} }},
  thumbToggleHint: {{ style: {{ display: 'none' }}, innerHTML: '' }},
  nowPlaying: {{ style: {{ removeProperty() {{}} }}, classList: {{ contains() {{ return false; }} }} }},
  artworkSquareCache: new Map(),
  audioPlayer: {{
    paused: false, switching: false, duration: 180, currentTime: 0, playbackRate: 1.0,
    _pendingSeek: null, _preventAutoplay: false, src: 'stub://track', _streamDone: false,
    switchTrack() {{}}, play() {{ this.paused = false; return Promise.resolve(); }}, pause() {{}}, instantPause() {{}},
  }},
  hasMediaSession: false,
  isMobileDevice: false,
  thumbsDisabled: true,
  isValidTrackItem: (t) => Boolean(t && t.id),
  normalizePlaylistData: (raw) => Array.isArray(raw) ? raw.slice() : [],
  isTrackAudioCached: () => true,
  getAudioUrl: (tr) => tr ? ('https://example.invalid/' + tr.file_path) : '',
  getThumbUrl: () => '',
  getTrackColor: () => '#8c73ff',
  formatTime: (s) => String(Math.floor(s || 0)),
  parseISODuration: () => 180,
  getArtworkMimeType: () => 'image/webp',
  getPurpleNoteArtwork: () => 'data:image/png;base64,AA==',
  getPurpleNoteArtworkList: () => [],
  getSquareArtwork: () => {{}},
  getCachedSquareArtwork: () => {{}},
  loadPlaylist: async () => {{}},
  updateTimeUI: () => {{}},
  scrollToTrack: () => {{}},
  renderVirtualTracks: () => {{}},
  setPlayUI: () => {{}},
  updateMediaSessionPosition: () => {{}},
  loadLyrics: () => {{}},
  showEphemeralToast: () => {{}},
  startLiveAudioAnchor: () => {{}},
  stopLiveAudioAnchor: () => {{}},
  saveLastPlayedState: () => {{}},
  MediaMetadata: function(o) {{ return o; }},
}};
sandbox.window = sandbox;
sandbox.window.localStorage = sandbox.localStorage;
sandbox.window.navigator = sandbox.navigator;
vm.createContext(sandbox);
vm.runInContext({json.dumps(self.state_js)}, sandbox);
vm.runInContext({json.dumps(self.playback_js)}, sandbox);
vm.runInContext(`(async () => {{
  {scenario_js}
}})().then(res => {{
  console.log(JSON.stringify(res));
}}).catch(err => {{
  console.error(err && (err.stack || err.message || String(err)));
  process.exit(1);
}});`, sandbox);
"""
        proc = subprocess.run(
            ["node"],
            input=prelude,
            cwd=self.base_dir,
            capture_output=True,
            text=True,
            timeout=20,
        )
        if proc.returncode != 0:
            self.fail(f"Node scenario failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_zero_emojis_and_lf(self):
        emoji_re = re.compile(
            r"[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]",
            flags=re.UNICODE,
        )
        with open(__file__, "rb") as f:
            self.assertEqual(f.read().count(b"\r\n"), 0)
        self.assertEqual(emoji_re.findall(self.test_src), [])

    def test_mode2_manual_click_c_then_prev_resumes_a_then_c_then_b(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Songs'] = mk('Songs', ['D', 'A', 'C', 'B']); // A has raw index 1, B is 3, C is 2, D is 0
            currentPlaylistData = allDatabases['Songs'];
            playlistSelect.value = 'Songs';
            shuffleMode = 2;
            repeatMode = 0;

            // Play A (raw index 1) with pending next B (3), then D (0), then C (2)
            playQueue = [1, 3, 0, 2];
            queueIndex = 0;
            queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs';
            globalActiveOriginalIndex = 1;
            playbackHistory = [{ playlist: 'Songs', index: 1 }];
            playbackHistoryIndex = 0;
            window.recordShuffleTrackPlayed(allDatabases['Songs'][1], 'Songs', 2, true);

            // Manual click on C (raw index 2)
            await playTrackSelection('Songs', 2, false);
            const afterClickQueue = playQueue.slice();
            const afterClickIdx = queueIndex;
            const afterClickTrack = allDatabases['Songs'][globalActiveOriginalIndex].id;

            // Prev -> MUST play A, then Next -> C, then Next -> B
            playPrev();
            const prevTrack = allDatabases['Songs'][globalActiveOriginalIndex].id;
            const prevQueueIdx = queueIndex;
            playNext();
            const next1Track = allDatabases['Songs'][globalActiveOriginalIndex].id;
            playNext();
            const next2Track = allDatabases['Songs'][globalActiveOriginalIndex].id;

            return { afterClickQueue, afterClickIdx, afterClickTrack, prevTrack, prevQueueIdx, next1Track, next2Track };
        """)
        self.assertEqual(data["afterClickQueue"], [1, 2, 3, 0])
        self.assertEqual(data["afterClickIdx"], 1)
        self.assertEqual(data["afterClickTrack"], "C")
        self.assertEqual(data["prevTrack"], "A")
        self.assertEqual(data["prevQueueIdx"], 0)
        self.assertEqual(data["next1Track"], "C")
        self.assertEqual(data["next2Track"], "B")

    def test_mode2_play_from_playlist_missing_track_splices_instead_of_raw_index(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Songs'] = mk('Songs', ['D', 'A', 'C', 'B']); // A raw idx = 1
            currentPlaylistData = allDatabases['Songs'];
            playlistSelect.value = 'Songs';
            shuffleMode = 2;

            // Simulate A missing from shuffled playQueue [C(2), B(3), D(0)] where playQueue[1] is B!
            playQueue = [2, 3, 0];
            queueIndex = 0;
            queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs';
            globalActiveOriginalIndex = 2;
            playbackHistory = [{ playlist: 'Songs', index: 1 }, { playlist: 'Songs', index: 2 }];
            playbackHistoryIndex = 1;
            window.recordShuffleTrackPlayed(allDatabases['Songs'][1], 'Songs', 2, true);
            window.recordShuffleTrackPlayed(allDatabases['Songs'][2], 'Songs', 2, true);

            playPrev();
            const prevTrack = allDatabases['Songs'][globalActiveOriginalIndex].id;
            const queueAfterPrev = playQueue.slice();
            const idxAfterPrev = queueIndex;
            playNext();
            const next1Track = allDatabases['Songs'][globalActiveOriginalIndex].id;
            playNext();
            const next2Track = allDatabases['Songs'][globalActiveOriginalIndex].id;

            return { prevTrack, queueAfterPrev, idxAfterPrev, next1Track, next2Track };
        """)
        self.assertEqual(data["prevTrack"], "A")
        self.assertEqual(data["queueAfterPrev"], [1, 2, 3, 0])
        self.assertEqual(data["idxAfterPrev"], 0)
        self.assertEqual(data["next1Track"], "C")
        self.assertEqual(data["next2Track"], "B")

    def test_mode2_cross_playlist_manual_click_does_not_leak_old_queue_indices(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Gym'] = mk('Gym', ['G0', 'G1', 'G2']);
            allDatabases['Songs'] = mk('Songs', ['S0', 'S1', 'S2', 'S3']);
            currentPlaylistData = allDatabases['Gym'];
            playlistSelect.value = 'Gym';
            shuffleMode = 2;
            playQueue = [2, 1, 0];
            queueIndex = 0;
            queueBasePlaylist = 'Gym';
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 2;

            await playTrackSelection('Songs', 1, false);
            return {
                queueBasePlaylist,
                queueIndex,
                activePl: globalActivePlaylist,
                activeIdx: globalActiveOriginalIndex,
                queueLen: playQueue.length,
                head: playQueue[0],
            };
        """)
        self.assertEqual(data["queueBasePlaylist"], "Songs")
        self.assertEqual(data["queueIndex"], 0)
        self.assertEqual(data["activePl"], "Songs")
        self.assertEqual(data["activeIdx"], 1)
        self.assertEqual(data["queueLen"], 4)
        self.assertEqual(data["head"], 1)

    def test_mode1_manual_click_c_preserves_a_c_b_and_enqueued_keys_across_playlists(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Gym'] = mk('Gym', ['GA', 'GD']);
            allDatabases['Songs'] = mk('Songs', ['SB', 'SE', 'SC']);
            currentPlaylistData = allDatabases['Gym'];
            playlistSelect.value = 'Gym';
            shuffleMode = 1;
            repeatMode = 0;

            crossShuffleHistory = [
                { playlist: 'Gym', index: 0 },   // A
                { playlist: 'Songs', index: 0 }, // B (manually enqueued even if previously played)
                { playlist: 'Gym', index: 1 },   // D
                { playlist: 'Songs', index: 2 }, // C
            ];
            crossShufflePos = 0;
            crossShuffleFrontier = 0;
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 0;
            queueBasePlaylist = 'Gym';
            window.enqueuedTrackKeys = new Set(['Songs:0']);
            window.recordShuffleTrackPlayed(allDatabases['Gym'][0], 'Gym', 1, true);
            window.recordShuffleTrackPlayed(allDatabases['Songs'][0], 'Songs', 1, true);

            await playTrackSelection('Songs', 2, false); // Manual click C in Songs
            playPrev();
            const prevTrack = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            const enqStillPresent = window.enqueuedTrackKeys.has('Songs:0');
            playNext();
            const next1Track = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            playNext();
            const next2Track = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;

            return { prevTrack, enqStillPresent, next1Track, next2Track };
        """)
        self.assertEqual(data["prevTrack"], "GA")
        self.assertTrue(data["enqStillPresent"])
        self.assertEqual(data["next1Track"], "SC")
        self.assertEqual(data["next2Track"], "SB")

    def test_mode0_manual_click_c_then_prev_resumes_a_then_c(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Songs'] = mk('Songs', ['A', 'B', 'C', 'D']);
            currentPlaylistData = allDatabases['Songs'];
            playlistSelect.value = 'Songs';
            shuffleMode = 0;
            playQueue = [0, 1, 2, 3];
            queueIndex = 0;
            queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs';
            globalActiveOriginalIndex = 0;
            playbackHistory = [{ playlist: 'Songs', index: 0 }];
            playbackHistoryIndex = 0;

            await playTrackSelection('Songs', 2, false);
            playPrev();
            const prevTrack = allDatabases['Songs'][globalActiveOriginalIndex].id;
            playNext();
            const next1Track = allDatabases['Songs'][globalActiveOriginalIndex].id;
            return { prevTrack, next1Track };
        """)
        self.assertEqual(data["prevTrack"], "A")
        self.assertEqual(data["next1Track"], "C")

    def test_mode2_preserved_prefix_not_duplicated_and_new_tracks_append_to_tail(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            // A (0) is in preservedPrefix but intentionally NOT in playedSet; X (4), Y (5) are newly added
            allDatabases['Songs'] = mk('Songs', ['A', 'B', 'C', 'D', 'X', 'Y']);
            currentPlaylistData = allDatabases['Songs'];
            playlistSelect.value = 'Songs';
            shuffleMode = 2;
            playQueue = [0, 1, 3, 2]; // A, B, D, C
            queueIndex = 0;
            queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs';
            globalActiveOriginalIndex = 0;
            playbackHistory = [{ playlist: 'Songs', index: 0 }];
            playbackHistoryIndex = 0;

            await playTrackSelection('Songs', 2, false); // Manual click C
            const ids = playQueue.map(i => allDatabases['Songs'][i].id);
            return { ids, queueIndex };
        """)
        self.assertEqual(data["queueIndex"], 1)
        self.assertEqual(data["ids"][:4], ["A", "C", "B", "D"])
        self.assertEqual(set(data["ids"][4:]), {"X", "Y"})
        self.assertEqual(len(data["ids"]), 6)

    def test_mode2_generate_queue_keeps_existing_tail_before_newly_added(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Songs'] = mk('Songs', ['A', 'B', 'C', 'D', 'X', 'Y']);
            currentPlaylistData = allDatabases['Songs'];
            playlistSelect.value = 'Songs';
            shuffleMode = 2;
            playQueue = [0, 1, 2, 3]; // A, B, C, D
            queueIndex = 0;
            queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs';
            globalActiveOriginalIndex = 0;
            // First call seeds lastGeneratedShuffleMode = 2 cleanly with A,B,C,D
            allDatabases['Songs'] = mk('Songs', ['A', 'B', 'C', 'D']);
            currentPlaylistData = allDatabases['Songs'];
            generateQueue(false, 'Songs');
            const beforeIds = playQueue.slice(1).map(i => allDatabases['Songs'][i].id);

            // Now add X, Y, Z to playlist and rebuild: existing tail order MUST remain unchanged ahead of X,Y,Z
            allDatabases['Songs'] = mk('Songs', ['A', 'B', 'C', 'D', 'X', 'Y', 'Z']);
            currentPlaylistData = allDatabases['Songs'];
            generateQueue(false, 'Songs');
            const afterIds = playQueue.slice(1).map(i => allDatabases['Songs'][i].id);
            return { beforeIds, afterIds };
        """)
        self.assertEqual(data["afterIds"][:3], data["beforeIds"])
        self.assertEqual(set(data["afterIds"][3:]), {"X", "Y", "Z"})

    def test_mode1_rebuild_cross_shuffle_keeps_existing_tail_before_newly_discovered(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Gym'] = mk('Gym', ['A', 'B', 'D']);
            allDatabases['Songs'] = null;
            shuffleMode = 1;
            crossShuffleHistory = [
                { playlist: 'Gym', index: 0 }, // A (active)
                { playlist: 'Gym', index: 1 }, // B (next pending)
                { playlist: 'Gym', index: 2 }, // D (after B)
            ];
            crossShufflePos = 0;
            crossShuffleFrontier = 0;
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 0;

            // Lazy-load Songs with X, Y, Z -> B and D MUST stay strictly at indices 1 and 2
            allDatabases['Songs'] = mk('Songs', ['X', 'Y', 'Z']);
            window.rebuildCrossShuffleDeck();
            const deckIds = crossShuffleHistory.map(e => allDatabases[e.playlist][e.index].id);
            return { deckIds };
        """)
        self.assertEqual(data["deckIds"][:3], ["A", "B", "D"])
        self.assertEqual(set(data["deckIds"][3:]), {"X", "Y", "Z"})

    def test_mode1_manual_click_c_with_played_b_under_frontier_plays_b_before_d(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Gym'] = mk('Gym', ['A', 'B', 'D', 'C']);
            currentPlaylistData = allDatabases['Gym'];
            playlistSelect.value = 'Gym';
            shuffleMode = 1;
            repeatMode = 0;

            crossShuffleHistory = [
                { playlist: 'Gym', index: 0 }, // A (reached via Prev)
                { playlist: 'Gym', index: 1 }, // B (already in playedSet, protected by frontier)
                { playlist: 'Gym', index: 2 }, // D (unplayed)
                { playlist: 'Gym', index: 3 }, // C (unplayed)
            ];
            crossShufflePos = 0;
            crossShuffleFrontier = 1;
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 0;
            queueBasePlaylist = 'Gym';
            window.recordShuffleTrackPlayed(allDatabases['Gym'][0], 'Gym', 1, true);
            window.recordShuffleTrackPlayed(allDatabases['Gym'][1], 'Gym', 1, true);

            await playTrackSelection('Gym', 3, false); // Manual click C
            const afterClick = {
                pos: crossShufflePos,
                frontier: crossShuffleFrontier,
                deck: crossShuffleHistory.map(e => allDatabases[e.playlist][e.index].id),
                preloadId: window.getNextQueuedTrackForPreload() ? window.getNextQueuedTrackForPreload().id : null,
            };

            playPrev();
            const prevTrack = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            playNext();
            const next1Track = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            playNext();
            const next2Track = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            playNext();
            const next3Track = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;

            return { afterClick, prevTrack, next1Track, next2Track, next3Track };
        """)
        self.assertEqual(data["afterClick"]["deck"], ["A", "C", "B", "D"])
        self.assertEqual(data["afterClick"]["pos"], 1)
        self.assertEqual(data["afterClick"]["frontier"], 2)
        self.assertEqual(data["afterClick"]["preloadId"], "B")
        self.assertEqual(data["prevTrack"], "A")
        self.assertEqual(data["next1Track"], "C")
        self.assertEqual(data["next2Track"], "B")
        self.assertEqual(data["next3Track"], "D")

    def test_mode1_manual_click_inside_frontier_and_duplicate_removal_keeps_frontier_aligned(self):
        case1 = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Gym'] = mk('Gym', ['A', 'B', 'C', 'D']);
            allDatabases['Songs'] = mk('Songs', ['C']); // duplicate canonical id 'C'
            currentPlaylistData = allDatabases['Gym'];
            playlistSelect.value = 'Gym';
            shuffleMode = 1;
            repeatMode = 0;

            crossShuffleHistory = [
                { playlist: 'Gym', index: 0 }, // A
                { playlist: 'Gym', index: 1 }, // B (played)
                { playlist: 'Gym', index: 2 }, // C (played)
                { playlist: 'Gym', index: 3 }, // D (unplayed)
            ];
            crossShufflePos = 0;
            crossShuffleFrontier = 2;
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 0;
            window.recordShuffleTrackPlayed(allDatabases['Gym'][0], 'Gym', 1, true);
            window.recordShuffleTrackPlayed(allDatabases['Gym'][1], 'Gym', 1, true);
            window.recordShuffleTrackPlayed(allDatabases['Gym'][2], 'Gym', 1, true);

            await playTrackSelection('Gym', 2, false);
            const out = {
                pos: crossShufflePos,
                frontier: crossShuffleFrontier,
                deck: crossShuffleHistory.map(e => allDatabases[e.playlist][e.index].id),
            };
            playNext();
            out.next1 = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            playNext();
            out.next2 = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            return out;
        """)
        case2 = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Gym'] = mk('Gym', ['A', 'B', 'C', 'D']);
            allDatabases['Songs'] = mk('Songs', ['C']); // duplicate canonical id 'C'
            currentPlaylistData = allDatabases['Gym'];
            playlistSelect.value = 'Gym';
            shuffleMode = 1;
            repeatMode = 0;

            // Click C from Songs when Gym:C duplicate sits at k <= frontier
            crossShuffleHistory = [
                { playlist: 'Gym', index: 0 }, // A
                { playlist: 'Gym', index: 1 }, // B (played)
                { playlist: 'Gym', index: 2 }, // C dup (played)
                { playlist: 'Gym', index: 3 }, // D (unplayed)
            ];
            crossShufflePos = 0;
            crossShuffleFrontier = 2;
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 0;
            window.recordShuffleTrackPlayed(allDatabases['Gym'][0], 'Gym', 1, true);
            window.recordShuffleTrackPlayed(allDatabases['Gym'][1], 'Gym', 1, true);
            window.recordShuffleTrackPlayed(allDatabases['Gym'][2], 'Gym', 1, true);

            await playTrackSelection('Songs', 0, false);
            const out = {
                pos: crossShufflePos,
                frontier: crossShuffleFrontier,
                deck: crossShuffleHistory.map(e => e.playlist + ':' + allDatabases[e.playlist][e.index].id),
            };
            playNext();
            out.next1 = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            playNext();
            out.next2 = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            return out;
        """)
        self.assertEqual(case1["deck"], ["A", "C", "B", "D"])
        self.assertEqual(case1["pos"], 1)
        self.assertEqual(case1["frontier"], 2)
        self.assertEqual(case1["next1"], "B")
        self.assertEqual(case1["next2"], "D")

        self.assertEqual(case2["deck"], ["Gym:A", "Songs:C", "Gym:B", "Gym:D"])
        self.assertEqual(case2["pos"], 1)
        self.assertEqual(case2["frontier"], 2)
        self.assertEqual(case2["next1"], "B")
        self.assertEqual(case2["next2"], "D")

    def test_mode1_queue_play_next_keeps_cross_shuffle_frontier_aligned(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Gym'] = mk('Gym', ['A', 'B', 'D', 'E', 'C']);
            currentPlaylistData = allDatabases['Gym'];
            playlistSelect.value = 'Gym';
            shuffleMode = 1;
            repeatMode = 0;

            crossShuffleHistory = [
                { playlist: 'Gym', index: 0 }, // A
                { playlist: 'Gym', index: 1 }, // B (played, under frontier)
                { playlist: 'Gym', index: 2 }, // D (played, past frontier)
                { playlist: 'Gym', index: 3 }, // E (unplayed)
            ];
            crossShufflePos = 0;
            crossShuffleFrontier = 1;
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 0;
            window.enqueuedTrackKeys = new Set();
            window.recordShuffleTrackPlayed(allDatabases['Gym'][0], 'Gym', 1, true);
            window.recordShuffleTrackPlayed(allDatabases['Gym'][1], 'Gym', 1, true);
            window.recordShuffleTrackPlayed(allDatabases['Gym'][2], 'Gym', 1, true);

            const enq1 = window.queuePlayNext('Gym', 4); // insert C ahead of B
            const afterEnq1 = {
                unqueued: enq1.unqueued,
                frontier: crossShuffleFrontier,
                deck: crossShuffleHistory.map(e => allDatabases[e.playlist][e.index].id),
            };
            const unq1 = window.queuePlayNext('Gym', 4); // unqueue C
            const afterUnq1 = {
                unqueued: unq1.unqueued,
                frontier: crossShuffleFrontier,
                deck: crossShuffleHistory.map(e => allDatabases[e.playlist][e.index].id),
            };
            const enq2 = window.queuePlayNext('Gym', 3); // move existing E from 3 to 1
            const afterEnq2 = {
                unqueued: enq2.unqueued,
                frontier: crossShuffleFrontier,
                deck: crossShuffleHistory.map(e => allDatabases[e.playlist][e.index].id),
            };
            const unq2 = window.queuePlayNext('Gym', 3); // unqueue E
            const afterUnq2 = {
                unqueued: unq2.unqueued,
                frontier: crossShuffleFrontier,
                deck: crossShuffleHistory.map(e => allDatabases[e.playlist][e.index].id),
                preloadId: window.getNextQueuedTrackForPreload() ? window.getNextQueuedTrackForPreload().id : null,
            };
            playNext();
            const nextTrack = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;

            return { afterEnq1, afterUnq1, afterEnq2, afterUnq2, nextTrack };
        """)
        self.assertFalse(data["afterEnq1"]["unqueued"])
        self.assertEqual(data["afterEnq1"]["deck"], ["A", "C", "B", "D", "E"])
        self.assertEqual(data["afterEnq1"]["frontier"], 2)
        self.assertTrue(data["afterUnq1"]["unqueued"])
        self.assertEqual(data["afterUnq1"]["deck"], ["A", "B", "D", "E"])
        self.assertEqual(data["afterUnq1"]["frontier"], 1)
        self.assertFalse(data["afterEnq2"]["unqueued"])
        self.assertEqual(data["afterEnq2"]["deck"], ["A", "E", "B", "D"])
        self.assertEqual(data["afterEnq2"]["frontier"], 2)
        self.assertTrue(data["afterUnq2"]["unqueued"])
        self.assertEqual(data["afterUnq2"]["deck"], ["A", "B", "D"])
        self.assertEqual(data["afterUnq2"]["frontier"], 1)
        self.assertEqual(data["afterUnq2"]["preloadId"], "B")
        self.assertEqual(data["nextTrack"], "B")

    def test_mode1_preload_matches_find_next_cross_idx_frontier_and_played_set(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Gym'] = mk('Gym', ['A', 'B', 'C', 'D']);
            currentPlaylistData = allDatabases['Gym'];
            playlistSelect.value = 'Gym';
            shuffleMode = 1;
            repeatMode = 0;
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 0;
            crossShuffleHistory = [
                { playlist: 'Gym', index: 0 }, // A (active)
                { playlist: 'Gym', index: 1 }, // B (played)
                { playlist: 'Gym', index: 2 }, // C (played)
                { playlist: 'Gym', index: 3 }, // D (unplayed)
            ];
            crossShufflePos = 0;
            window.recordShuffleTrackPlayed(allDatabases['Gym'][0], 'Gym', 1, true);
            window.recordShuffleTrackPlayed(allDatabases['Gym'][1], 'Gym', 1, true);
            window.recordShuffleTrackPlayed(allDatabases['Gym'][2], 'Gym', 1, true);

            // Case 1: B is under frontier -> preload returns B
            crossShuffleFrontier = 1;
            window.enqueuedTrackKeys = new Set();
            const underFrontier = window.getNextQueuedTrackForPreload() ? window.getNextQueuedTrackForPreload().id : null;

            // Case 2: B and C past frontier and played, nothing enqueued -> preload skips to D
            crossShuffleFrontier = 0;
            const skipPlayed = window.getNextQueuedTrackForPreload() ? window.getNextQueuedTrackForPreload().id : null;

            // Case 3: C past frontier and played, but enqueued -> preload returns C
            window.enqueuedTrackKeys = new Set(['Gym:2']);
            const enqueuedPlayed = window.getNextQueuedTrackForPreload() ? window.getNextQueuedTrackForPreload().id : null;

            return { underFrontier, skipPlayed, enqueuedPlayed };
        """)
        self.assertEqual(data["underFrontier"], "B")
        self.assertEqual(data["skipPlayed"], "D")
        self.assertEqual(data["enqueuedPlayed"], "C")

    def test_mode2_manual_click_c_with_played_b_under_frontier_plays_b_before_d(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Songs'] = mk('Songs', ['A', 'B', 'D', 'C']);
            currentPlaylistData = allDatabases['Songs'];
            playlistSelect.value = 'Songs';
            shuffleMode = 2;
            repeatMode = 0;

            playQueue = [0, 1, 2, 3]; // A, B, D, C
            queueIndex = 0;
            playQueueFrontier = 1; // B protected under frontier
            queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs';
            globalActiveOriginalIndex = 0;
            playbackHistory = [{ playlist: 'Songs', index: 0 }];
            playbackHistoryIndex = 0;
            window.recordShuffleTrackPlayed(allDatabases['Songs'][0], 'Songs', 2, true);
            window.recordShuffleTrackPlayed(allDatabases['Songs'][1], 'Songs', 2, true);

            await playTrackSelection('Songs', 3, false); // Manual click C
            const afterClick = {
                queueIds: playQueue.map(i => allDatabases['Songs'][i].id),
                queueIndex,
                frontier: playQueueFrontier,
                preloadId: window.getNextQueuedTrackForPreload() ? window.getNextQueuedTrackForPreload().id : null,
            };

            playPrev();
            const prevTrack = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            playNext();
            const next1Track = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            playNext();
            const next2Track = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            playNext();
            const next3Track = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;

            return { afterClick, prevTrack, next1Track, next2Track, next3Track };
        """)
        self.assertEqual(data["afterClick"]["queueIds"], ["A", "C", "B", "D"])
        self.assertEqual(data["afterClick"]["queueIndex"], 1)
        self.assertEqual(data["afterClick"]["frontier"], 2)
        self.assertEqual(data["afterClick"]["preloadId"], "B")
        self.assertEqual(data["prevTrack"], "A")
        self.assertEqual(data["next1Track"], "C")
        self.assertEqual(data["next2Track"], "B")
        self.assertEqual(data["next3Track"], "D")

    def test_mode2_play_next_then_prev_then_manual_click_c_preserves_b(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Songs'] = mk('Songs', ['A', 'B', 'D', 'C']);
            currentPlaylistData = allDatabases['Songs'];
            playlistSelect.value = 'Songs';
            shuffleMode = 2;
            repeatMode = 0;

            playQueue = [0, 1, 2, 3]; // A, B, D, C
            queueIndex = 0;
            playQueueFrontier = 0;
            queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs';
            globalActiveOriginalIndex = 0;
            playbackHistory = [{ playlist: 'Songs', index: 0 }];
            playbackHistoryIndex = 0;
            window.recordShuffleTrackPlayed(allDatabases['Songs'][0], 'Songs', 2, true);

            // Natural flow: A -> Next (B) -> Prev (A) -> manual click C -> Next MUST play B then D
            playNext();
            const visitedB = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            const frontierAtB = playQueueFrontier;

            playPrev();
            const backAtA = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            const frontierBackAtA = playQueueFrontier;

            await playTrackSelection('Songs', 3, false); // Manual click C
            const afterClickC = {
                queueIds: playQueue.map(i => allDatabases['Songs'][i].id),
                queueIndex,
                frontier: playQueueFrontier,
            };

            playNext();
            const nextAfterC = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;
            playNext();
            const nextAfterB = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;

            return { visitedB, frontierAtB, backAtA, frontierBackAtA, afterClickC, nextAfterC, nextAfterB };
        """)
        self.assertEqual(data["visitedB"], "B")
        self.assertEqual(data["frontierAtB"], 1)
        self.assertEqual(data["backAtA"], "A")
        self.assertEqual(data["frontierBackAtA"], 1)
        self.assertEqual(data["afterClickC"]["queueIds"], ["A", "C", "B", "D"])
        self.assertEqual(data["afterClickC"]["queueIndex"], 1)
        self.assertEqual(data["afterClickC"]["frontier"], 2)
        self.assertEqual(data["nextAfterC"], "B")
        self.assertEqual(data["nextAfterB"], "D")

    def test_mode2_queue_play_next_and_cross_playlist_enqueue_preserve_frontier(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Songs'] = mk('Songs', ['A', 'B', 'D', 'E']);
            allDatabases['Other'] = mk('Other', ['OX']);
            currentPlaylistData = allDatabases['Songs'];
            playlistSelect.value = 'Songs';
            shuffleMode = 2;
            repeatMode = 0;

            playQueue = [0, 1, 2, 3]; // A, B, D, E
            queueIndex = 0;
            playQueueFrontier = 1; // B played & under frontier
            queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs';
            globalActiveOriginalIndex = 0;
            window.enqueuedTrackKeys = new Set();
            window.recordShuffleTrackPlayed(allDatabases['Songs'][0], 'Songs', 2, true);
            window.recordShuffleTrackPlayed(allDatabases['Songs'][1], 'Songs', 2, true);
            window.recordShuffleTrackPlayed(allDatabases['Songs'][2], 'Songs', 2, true);

            const idOf = (item) => (typeof item === 'object' && item !== null)
                ? (item.playlist + ':' + allDatabases[item.playlist][item.index].id)
                : allDatabases['Songs'][item].id;

            // Enqueue cross-playlist OX ahead of B -> frontier shifts 1 -> 2
            window.queuePlayNext('Other', 0);
            const afterEnqOx = { frontier: playQueueFrontier, ids: playQueue.map(idOf) };

            // Manual click E while cross-playlist OX is enqueued and B is under frontier
            await playTrackSelection('Songs', 3, false);
            const afterClickE = {
                frontier: playQueueFrontier,
                queueIndex,
                ids: playQueue.map(idOf),
            };

            // Unqueue OX -> frontier shifts 3 -> 2 (still protecting B at index 2)
            window.queuePlayNext('Other', 0);
            const afterUnqOx = {
                frontier: playQueueFrontier,
                ids: playQueue.map(idOf),
                preloadId: window.getNextQueuedTrackForPreload() ? window.getNextQueuedTrackForPreload().id : null,
            };
            playNext();
            const nextTrack = allDatabases[globalActivePlaylist][globalActiveOriginalIndex].id;

            return { afterEnqOx, afterClickE, afterUnqOx, nextTrack };
        """)
        self.assertEqual(data["afterEnqOx"]["ids"], ["A", "Other:OX", "B", "D", "E"])
        self.assertEqual(data["afterEnqOx"]["frontier"], 2)
        self.assertEqual(data["afterClickE"]["ids"], ["A", "E", "Other:OX", "B"])
        self.assertEqual(data["afterClickE"]["queueIndex"], 1)
        self.assertEqual(data["afterClickE"]["frontier"], 3)
        self.assertEqual(data["afterUnqOx"]["ids"], ["A", "E", "B"])
        self.assertEqual(data["afterUnqOx"]["frontier"], 2)
        self.assertEqual(data["afterUnqOx"]["preloadId"], "B")
        self.assertEqual(data["nextTrack"], "B")

    def test_mode2_generate_queue_preserves_frontier_and_preload_matches_play_next(self):
        gen = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Songs'] = mk('Songs', ['A', 'B', 'D']);
            currentPlaylistData = allDatabases['Songs'];
            playlistSelect.value = 'Songs';
            shuffleMode = 2;
            playQueue = [0, 1, 2];
            queueIndex = 0;
            playQueueFrontier = 0;
            queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs';
            globalActiveOriginalIndex = 0;
            // Seed lastGeneratedShuffleMode = 2
            generateQueue(false, 'Songs');
            const firstId = allDatabases['Songs'][playQueue[1]].id;
            const firstIdx = playQueue[1];
            // Mark first track played and protect it under frontier
            window.recordShuffleTrackPlayed(allDatabases['Songs'][0], 'Songs', 2, true);
            window.recordShuffleTrackPlayed(allDatabases['Songs'][firstIdx], 'Songs', 2, true);
            playQueueFrontier = 1;
            const beforeIds = playQueue.map(i => allDatabases['Songs'][i].id);

            // Idempotent rebuild must keep B untouched under frontier
            generateQueue(false, 'Songs');
            const idempIds = playQueue.map(i => allDatabases['Songs'][i].id);
            const idempFrontier = playQueueFrontier;

            // Add X, Y -> B MUST remain protected at index 1 ahead of newly added tracks
            allDatabases['Songs'] = mk('Songs', ['A', 'B', 'D', 'X', 'Y']);
            currentPlaylistData = allDatabases['Songs'];
            generateQueue(false, 'Songs');
            const afterAddIds = playQueue.map(i => allDatabases['Songs'][i].id);
            const afterAddFrontier = playQueueFrontier;

            return { firstId, beforeIds, idempIds, idempFrontier, afterAddIds, afterAddFrontier };
        """)
        self.assertEqual(gen["idempIds"], gen["beforeIds"])
        self.assertEqual(gen["idempFrontier"], 1)
        self.assertEqual(gen["afterAddIds"][:3], gen["beforeIds"])
        self.assertEqual(set(gen["afterAddIds"][3:]), {"X", "Y"})
        self.assertEqual(gen["afterAddFrontier"], 1)

        preload = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({ id, title: id, channel: 'Ch', duration: 'PT3M', file_path: pl + '/' + id + '.opus' }));
            allDatabases['Songs'] = mk('Songs', ['A', 'B', 'C', 'D']);
            currentPlaylistData = allDatabases['Songs'];
            playlistSelect.value = 'Songs';
            shuffleMode = 2;
            repeatMode = 0;
            queueBasePlaylist = 'Songs';
            globalActivePlaylist = 'Songs';
            globalActiveOriginalIndex = 0;
            playQueue = [0, 1, 2, 3];
            queueIndex = 0;
            window.recordShuffleTrackPlayed(allDatabases['Songs'][0], 'Songs', 2, true);
            window.recordShuffleTrackPlayed(allDatabases['Songs'][1], 'Songs', 2, true);
            window.recordShuffleTrackPlayed(allDatabases['Songs'][2], 'Songs', 2, true);

            playQueueFrontier = 1;
            window.enqueuedTrackKeys = new Set();
            const underFrontier = window.getNextQueuedTrackForPreload() ? window.getNextQueuedTrackForPreload().id : null;

            playQueueFrontier = 0;
            const skipPlayed = window.getNextQueuedTrackForPreload() ? window.getNextQueuedTrackForPreload().id : null;

            window.enqueuedTrackKeys = new Set(['Songs:2']);
            const enqueuedPlayed = window.getNextQueuedTrackForPreload() ? window.getNextQueuedTrackForPreload().id : null;

            return { underFrontier, skipPlayed, enqueuedPlayed };
        """)
        self.assertEqual(preload["underFrontier"], "B")
        self.assertEqual(preload["skipPlayed"], "D")
        self.assertEqual(preload["enqueuedPlayed"], "C")


if __name__ == "__main__":
    unittest.main()
