import json
import os
import re
import subprocess
import unittest


class TestShufflePartialStartupMix(unittest.TestCase):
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

    def _run_node(self, scenario_js, is_mobile=False, online=True):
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
  navigator: {{ onLine: {'true' if online else 'false'}, userAgent: {'"Mozilla/5.0 (Linux; Android 14)"' if is_mobile else '"Mozilla/5.0"'} }},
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
  playlistSelect: {{ value: 'Gym', blur() {{}} }},
  lastValidPlaylist: 'Gym',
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
  isMobileDevice: {'true' if is_mobile else 'false'},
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

    def test_desktop_partial_startup_defers_save_and_mixes_all_playlists(self):
        data = self._run_node("""
            const mk = (pl, n) => Array.from({ length: n }, (_, i) => ({
                id: pl[0] + '_' + i,
                title: pl + ' ' + i,
                channel: 'Ch',
                duration: 'PT3M',
                file_path: pl + '/' + pl[0] + '_' + i + '.opus',
            }));
            const fullGym = mk('Gym', 200);
            const fullDriving = mk('Driving', 500);
            const fullSongs = mk('Songs', 1300);

            shuffleMode = 1;
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 0;
            window._chunkNormalizationInProgress = 'Gym';
            allDatabases['Gym'] = fullGym.slice(0, 60);
            allDatabases['Driving'] = null;
            allDatabases['Songs'] = null;
            window.rebuildCrossShuffleDeck();
            const needsMixAfterChunk = Boolean(window._crossShuffleNeedsFullMix);
            const storedAfterChunk = localStorage.getItem('yt_shuffle_state_v1');

            allDatabases['Driving'] = fullDriving;
            window.rebuildCrossShuffleDeck();
            const needsMixAfterDriving = Boolean(window._crossShuffleNeedsFullMix);
            const storedAfterDriving = localStorage.getItem('yt_shuffle_state_v1');

            window._chunkNormalizationInProgress = null;
            allDatabases['Gym'] = fullGym;
            window.rebuildCrossShuffleDeck();
            const needsMixAfterGymFull = Boolean(window._crossShuffleNeedsFullMix);
            const storedAfterGymFull = localStorage.getItem('yt_shuffle_state_v1');

            allDatabases['Songs'] = fullSongs;
            window.rebuildCrossShuffleDeck();
            const needsMixAfterAll = Boolean(window._crossShuffleNeedsFullMix);
            const storedAfterAll = JSON.parse(localStorage.getItem('yt_shuffle_state_v1'));

            const head30 = crossShuffleHistory.slice(1, 31).map(e => e.playlist);
            const counts = { Gym: 0, Driving: 0, Songs: 0 };
            for (const pl of head30) counts[pl] = (counts[pl] || 0) + 1;

            // Steady-state rebuild must preserve unplayed tail order verbatim
            const tailBefore = crossShuffleHistory.slice(1, 21).map(e => allDatabases[e.playlist][e.index].id);
            window.rebuildCrossShuffleDeck();
            const tailAfter = crossShuffleHistory.slice(1, 21).map(e => allDatabases[e.playlist][e.index].id);

            return {
                needsMixAfterChunk,
                storedAfterChunk,
                needsMixAfterDriving,
                storedAfterDriving,
                needsMixAfterGymFull,
                storedAfterGymFull,
                needsMixAfterAll,
                savedDeckLen: storedAfterAll.scopes.cross.deck.length,
                totalLen: crossShuffleHistory.length,
                counts,
                tailBefore,
                tailAfter,
            };
        """, is_mobile=False, online=True)
        self.assertTrue(data["needsMixAfterChunk"])
        self.assertIsNone(data["storedAfterChunk"])
        self.assertTrue(data["needsMixAfterDriving"])
        self.assertIsNone(data["storedAfterDriving"])
        self.assertTrue(data["needsMixAfterGymFull"])
        self.assertIsNone(data["storedAfterGymFull"])
        self.assertFalse(data["needsMixAfterAll"])
        self.assertEqual(data["totalLen"], 2000)
        self.assertEqual(data["savedDeckLen"], 1999)
        self.assertGreaterEqual(data["counts"]["Songs"], 6)
        self.assertLess(data["counts"]["Gym"], 20)
        self.assertLess(data["counts"]["Driving"], 25)
        self.assertEqual(data["tailBefore"], data["tailAfter"])

    def test_saved_deck_survives_partial_startup_and_skip_calls(self):
        data = self._run_node("""
            const mk = (pl, ids) => ids.map(id => ({
                id,
                title: id,
                channel: 'Ch',
                duration: 'PT3M',
                file_path: pl + '/' + id + '.opus',
            }));
            const savedOrder = ['S2', 'D1', 'G2', 'S1', 'D2', 'G1'];
            localStorage.setItem('yt_shuffle_state_v1', JSON.stringify({
                v: 1,
                recent: [],
                scopes: {
                    cross: {
                        played: [],
                        deck: savedOrder.slice(),
                    },
                },
            }));

            shuffleMode = 1;
            repeatMode = 0;
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 0;
            window._chunkNormalizationInProgress = 'Gym';
            allDatabases['Gym'] = mk('Gym', ['G0', 'G1']);
            currentPlaylistData = allDatabases['Gym'];
            allDatabases['Driving'] = null;
            allDatabases['Songs'] = null;
            window.rebuildCrossShuffleDeck();

            // Simulate user skipping and clicking during partial boot
            playNext();
            await playTrackSelection('Gym', 0, false);
            const deckWhilePartial = JSON.parse(localStorage.getItem('yt_shuffle_state_v1')).scopes.cross.deck;

            // Finish loading all playlists
            window._chunkNormalizationInProgress = null;
            allDatabases['Gym'] = mk('Gym', ['G0', 'G1', 'G2']);
            allDatabases['Driving'] = mk('Driving', ['D1', 'D2']);
            allDatabases['Songs'] = mk('Songs', ['S1', 'S2']);
            window.rebuildCrossShuffleDeck();

            const finalTailIds = crossShuffleHistory
                .slice(crossShufflePos + 1)
                .map(e => allDatabases[e.playlist][e.index].id);
            const playedSet = Array.from(window.getShuffleScopePlayedSet('cross'));
            const expectedTail = savedOrder.filter(id => id !== 'G0' && !playedSet.includes(id));

            return {
                deckWhilePartial,
                finalTailIds,
                expectedTail,
                needsMix: Boolean(window._crossShuffleNeedsFullMix),
            };
        """, is_mobile=False, online=True)
        self.assertIn("S2", data["deckWhilePartial"])
        self.assertIn("D1", data["deckWhilePartial"])
        self.assertFalse(data["needsMix"])
        self.assertEqual(data["finalTailIds"], data["expectedTail"])

    def test_mobile_chunk_normalization_finishes_without_waiting_for_other_playlists(self):
        data = self._run_node("""
            const mk = (pl, n) => Array.from({ length: n }, (_, i) => ({
                id: 'G_' + i,
                title: 'G_' + i,
                channel: 'Ch',
                duration: 'PT3M',
                file_path: pl + '/G_' + i + '.opus',
            }));
            const fullGym = mk('Gym', 200);

            shuffleMode = 1;
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 0;
            window._chunkNormalizationInProgress = 'Gym';
            allDatabases['Gym'] = fullGym.slice(0, 60);
            allDatabases['Driving'] = null;
            allDatabases['Songs'] = null;
            window.rebuildCrossShuffleDeck();
            const needsMixPartial = Boolean(window._crossShuffleNeedsFullMix);
            const storedPartial = localStorage.getItem('yt_shuffle_state_v1');

            window._chunkNormalizationInProgress = null;
            allDatabases['Gym'] = fullGym;
            window.rebuildCrossShuffleDeck();
            const needsMixDone = Boolean(window._crossShuffleNeedsFullMix);
            const storedDone = JSON.parse(localStorage.getItem('yt_shuffle_state_v1'));
            const head30Beyond60 = crossShuffleHistory.slice(1, 31).filter(e => e.index >= 60).length;

            return {
                needsMixPartial,
                storedPartial,
                needsMixDone,
                savedDeckLen: storedDone.scopes.cross.deck.length,
                head30Beyond60,
            };
        """, is_mobile=True, online=True)
        self.assertTrue(data["needsMixPartial"])
        self.assertIsNone(data["storedPartial"])
        self.assertFalse(data["needsMixDone"])
        self.assertEqual(data["savedDeckLen"], 199)
        self.assertGreaterEqual(data["head30Beyond60"], 8)

    def test_desktop_failed_warm_playlist_does_not_stall_partial_mode(self):
        data = self._run_node("""
            const mk = (pl, n) => Array.from({ length: n }, (_, i) => ({
                id: pl[0] + '_' + i,
                title: pl + ' ' + i,
                channel: 'Ch',
                duration: 'PT3M',
                file_path: pl + '/' + pl[0] + '_' + i + '.opus',
            }));
            shuffleMode = 1;
            globalActivePlaylist = 'Gym';
            globalActiveOriginalIndex = 0;
            allDatabases['Gym'] = mk('Gym', 40);
            allDatabases['Driving'] = mk('Driving', 40);
            allDatabases['Songs'] = null;
            window.rebuildCrossShuffleDeck();
            const needsMixBeforeFail = Boolean(window._crossShuffleNeedsFullMix);

            window._crossShuffleWarmFailed = new Set(['Songs']);
            window.rebuildCrossShuffleDeck();
            const needsMixAfterFail = Boolean(window._crossShuffleNeedsFullMix);
            const storedAfterFail = JSON.parse(localStorage.getItem('yt_shuffle_state_v1'));

            const tailBefore = crossShuffleHistory.slice(1, 16).map(e => allDatabases[e.playlist][e.index].id);
            window.rebuildCrossShuffleDeck();
            const tailAfter = crossShuffleHistory.slice(1, 16).map(e => allDatabases[e.playlist][e.index].id);

            return {
                needsMixBeforeFail,
                needsMixAfterFail,
                savedDeckLen: storedAfterFail.scopes.cross.deck.length,
                tailBefore,
                tailAfter,
            };
        """, is_mobile=False, online=True)
        self.assertTrue(data["needsMixBeforeFail"])
        self.assertFalse(data["needsMixAfterFail"])
        self.assertEqual(data["savedDeckLen"], 79)
        self.assertEqual(data["tailBefore"], data["tailAfter"])


if __name__ == "__main__":
    unittest.main()
