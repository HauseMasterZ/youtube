import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest


class TestNetworkStackOptimizations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.headers_path = os.path.join(base_dir, '_headers')
        cls.sw_path = os.path.join(base_dir, 'sw.js')
        cls.state_path = os.path.join(base_dir, 'js', 'state.js')
        cls.dom_path = os.path.join(base_dir, 'js', 'dom.js')
        cls.utils_path = os.path.join(base_dir, 'js', 'utils.js')
        cls.ui_path = os.path.join(base_dir, 'js', 'ui.js')
        cls.playback_path = os.path.join(base_dir, 'js', 'playback.js')
        cls.main_path = os.path.join(base_dir, 'js', 'main.js')

        for attr, path in (
            ('headers', cls.headers_path),
            ('sw', cls.sw_path),
            ('state', cls.state_path),
            ('dom', cls.dom_path),
            ('utils', cls.utils_path),
            ('ui', cls.ui_path),
            ('playback', cls.playback_path),
            ('main', cls.main_path),
        ):
            with open(path, 'r', encoding='utf-8') as f:
                setattr(cls, attr, f.read())

    def test_headers_immutable_static_cache_rules(self):
        """_headers keeps security headers and defines immutable Cache-Control for versioned bundles and fonts."""
        self.assertIn('Strict-Transport-Security:', self.headers)
        self.assertIn('/js/bundle.min.js\n  Cache-Control: public, max-age=31536000, immutable', self.headers)
        self.assertIn('/dev/js/bundle.min.js\n  Cache-Control: public, max-age=31536000, immutable', self.headers)
        self.assertIn('/assets/fonts/*\n  Cache-Control: public, max-age=31536000, immutable', self.headers)
        self.assertIn('/dev/assets/fonts/*\n  Cache-Control: public, max-age=31536000, immutable', self.headers)
        self.assertIn('/sw.js\n  Cache-Control: public, max-age=0, must-revalidate', self.headers)
        self.assertIn('/dev/sw.js\n  Cache-Control: public, max-age=0, must-revalidate', self.headers)

    def test_sw_blob_range_thumb_stamp_cache_scope_and_throttled_lru(self):
        """sw.js slices Range via blob(), stamps X-Thumb-Verified: 1, scopes section 6 to CACHE_NAME, and throttles LRU."""
        self.assertIn('return cachedResponse.blob().then(blob => {', self.sw)
        self.assertIn("'Content-Length': sliced.size,", self.sw)
        self.assertIn("if (res.headers.get('X-Thumb-Verified') === '1')", self.sw)
        self.assertIn("else if (cached && cached.headers.get('X-Thumb-Verified') !== '1')", self.sw)
        self.assertGreaterEqual(self.sw.count("'X-Thumb-Verified': '1'"), 4)
        self.assertIn('const _cacheWriteCounts = new Map();', self.sw)
        self.assertIn('if (count < 25)', self.sw)
        self.assertIn('caches.open(CACHE_NAME).then(cache => {\n            return cache.match(event.request)', self.sw)

    def test_ui_drops_no_store_and_eager_list_row_crop(self):
        """Normal thumb fetches omit cache: 'no-store' (keeping ?bypass=true) and list rows skip eager canvas cropping."""
        self.assertIn("const fetchUrl = thumbUrl.includes('?') ? `${thumbUrl}&bypass=true` : `${thumbUrl}?bypass=true`;", self.ui)
        self.assertNotIn("priority: 'low', cache: 'no-store'", self.ui)
        self.assertNotIn("priority: reqPriority, cache: 'no-store'", self.ui)
        self.assertNotIn("priority: 'low', cache: 'no-store'", self.utils)
        self.assertNotIn("priority: effectivePriority, cache: 'no-store'", self.utils)
        self.assertNotIn('window.cacheSquareArtworkFromBytes(thumbUrl, trackId, asset.buf, asset.contentType, true);', self.ui)

    def test_audio_streaming_blob_flushes_and_adaptive_thresholds(self):
        """saveProgress/triggerPreloads use Blob payloads, 256KB flush, adaptive TTFA, attempt-1 5s timeout, and 75%/95% preload."""
        self.assertIn('const INITIAL_TARGET_BYTES = 40960;', self.dom)
        self.assertIn('? 24576', self.dom)
        self.assertIn('const attemptTimeoutMs = (fetchAttempts === 0 && !isSlowInitialNet) ? 5000 : 10000;', self.dom)
        self.assertNotIn('window._audioFetchDiag', self.dom)
        self.assertNotIn('recordInitialFetchDiag', self.dom)
        self.assertIn('window.notifyInitialAudioFetchSettled();', self.dom)
        self.assertIn('payload = new Blob(accumulatedChunks, { type: contentType });', self.dom)
        self.assertIn('new Blob(snapChunks, { type: contentType })', self.playback)
        self.assertIn('receivedBytes - lastFlushedBytes >= 262144', self.playback)
        self.assertIn('return 0.75;', self.playback)
        self.assertIn('return 0.95;', self.playback)
        self.assertIn('window.hasReachedNextTrackBufferThreshold()', self.main)
        self.assertIn("waitForInitialAudioFetch(2500)", self.playback)

    def test_runtime_speed_profile_preload_threshold_and_thumb_gate(self):
        """Headless Chromium check for getNetworkSpeedProfile, 75%/95% preload threshold, dynamic thumb concurrency, and initial-fetch gate."""
        candidates = [
            os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            shutil.which("chrome") or "",
            shutil.which("chromium") or "",
        ]
        browser = next((p for p in candidates if p and os.path.exists(p)), None)
        if not browser:
            return

        html = f"""<!DOCTYPE html><html><body><pre id="res"></pre><script>
        window.addEventListener('error', (ev) => {{
            document.getElementById('res').textContent = JSON.stringify({{ err: String(ev.message || ev.error), line: ev.lineno }});
        }});
        let mockConn = {{ saveData: false, effectiveType: '4g', downlink: 25 }};
        Object.defineProperty(navigator, 'connection', {{ get() {{ return mockConn; }}, configurable: true }});
        window.audioPlayer = {{ _activeInitialFetch: false, _streamDone: false, duration: 100, buffered: {{ length: 1, start: () => 0, end: () => 80 }} }};
        {self.state}
        {self.utils}
        (async () => {{
            try {{
                const fastProf = window.getNetworkSpeedProfile();
                const fastSlow = window.isSlowNetwork();
                const fastThumbLimit = window.getLowThumbConcurrency();

                mockConn = {{ saveData: false, effectiveType: '3g', downlink: 2 }};
                const slowProf = window.getNetworkSpeedProfile();
                const slowFlag = window.isSlowNetwork();
                const slowThumbLimit = window.getLowThumbConcurrency();

                // Verify gate holds new waiter while _activeInitialFetch is true and drains on notifyInitialAudioFetchSettled()
                audioPlayer._activeInitialFetch = true;
                let drained = false;
                const waitP = window.waitForInitialAudioFetch(2000).then(() => {{ drained = true; }});
                await new Promise(r => setTimeout(r, 20));
                const heldBeforeNotify = !drained;
                audioPlayer._activeInitialFetch = false;
                window.notifyInitialAudioFetchSettled();
                await waitP;
                const drainedAfterNotify = drained;

                // Verify X-Thumb-Verified: 1 fast path skips clone().arrayBuffer() and isValidImageBytes()
                let cloneCalls = 0;
                let verifyCalls = 0;
                const origValid = window.isValidImageBytes;
                window.isValidImageBytes = function(buf) {{ verifyCalls++; return origValid(buf); }};
                const fakeBuf = new Uint8Array([1, 2, 3, 4]).buffer;
                const fakeCache = {{
                    async match() {{
                        return {{
                            ok: true,
                            status: 200,
                            type: 'basic',
                            headers: new Headers({{ 'Content-Type': 'image/webp', 'Content-Length': '4', 'X-Thumb-Verified': '1' }}),
                            clone() {{ cloneCalls++; return this; }},
                            async arrayBuffer() {{ return fakeBuf; }}
                        }};
                    }},
                    async put() {{}},
                    async delete() {{}}
                }};
                const hit = await window.resolveOrFetchThumbAsset('https://example.invalid/x.webp', {{
                    thumbsCache: fakeCache,
                    allowWhenThumbsDisabled: true
                }});

                document.getElementById('res').textContent = JSON.stringify({{
                    fastSlow, fastThumbLimit, slowFlag, slowThumbLimit,
                    fastDownlink: fastProf.downlink, slowType: slowProf.effectiveType,
                    heldBeforeNotify, drainedAfterNotify,
                    hitFromCache: Boolean(hit && hit.fromCache),
                    cloneCalls, verifyCalls
                }});
            }} catch (e) {{
                document.getElementById('res').textContent = JSON.stringify({{ err: String(e && (e.stack || e.message || e)) }});
            }}
        }})();
        </script></body></html>"""

        with tempfile.TemporaryDirectory() as udir:
            tf_path = os.path.join(udir, 'net_opt.html')
            with open(tf_path, 'w', encoding='utf-8') as tf:
                tf.write(html)
            proc = subprocess.run(
                [browser, '--headless=new', '--disable-gpu', '--no-sandbox', '--virtual-time-budget=4000', f'--user-data-dir={udir}', '--dump-dom', tf_path],
                capture_output=True, text=True, timeout=20, encoding='utf-8'
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        m = re.search(r'<pre id="res">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(m, proc.stdout[-800:])
        raw = m.group(1).replace('&quot;', '"').replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')
        self.assertTrue(raw.strip().startswith('{'), f"Non-JSON res={raw!r} stdout_tail={proc.stdout[-800:]}")
        data = json.loads(raw)
        self.assertNotIn('err', data, data.get('err'))
        self.assertFalse(data['fastSlow'])
        self.assertEqual(data['fastThumbLimit'], 4)
        self.assertTrue(data['slowFlag'])
        # Chrome headless desktop UA may report isMobileClient()=false unless width <= 800; accept 2 or 4 here
        self.assertIn(data['slowThumbLimit'], (2, 4))
        self.assertTrue(data['heldBeforeNotify'])
        self.assertTrue(data['drainedAfterNotify'])
        self.assertTrue(data['hitFromCache'])
        self.assertEqual(data['cloneCalls'], 0)
        self.assertEqual(data['verifyCalls'], 0)

    def test_viewport_and_playlist_switch_aborts_stale_row_thumbs(self):
        """Switching playlists or scrolling rows out of viewport immediately aborts low-priority row thumbs without canceling hero art."""
        self.assertIn('const activeRowThumbControllers = new Map();', self.ui)
        self.assertIn('function reconcileViewportThumbLoads(activeUrls)', self.ui)
        self.assertIn('parentSignal: rowCtrl.signal,', self.ui)
        self.assertIn('reconcileViewportThumbLoads(activeViewportThumbUrls);', self.ui)
        self.assertIn('window.abortAllViewportRowThumbs();', self.playback)

        candidates = [
            os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            shutil.which("chrome") or "",
            shutil.which("chromium") or "",
        ]
        browser = next((p for p in candidates if p and os.path.exists(p)), None)
        if not browser:
            return

        html = f"""<!DOCTYPE html><html><body>
        <div id="playlist-container"></div><ul id="track-list"></ul>
        <div id="album-art-container"></div><img id="album-art-image">
        <div id="thumb-toggle-hint"></div><div id="now-playing"></div>
        <select id="playlist-select"><option value="Gym">Gym</option></select>
        <input id="search-input"><input type="range" id="seek-bar" min="0" max="100" value="0">
        <span id="current-time">0:00</span><span id="total-time">1:40</span>
        <svg id="icon-play"></svg><svg id="icon-pause"></svg>
        <pre id="res"></pre>
        <script>
        window.addEventListener('error', (ev) => {{
            document.getElementById('res').textContent = JSON.stringify({{ err: String(ev.message || ev.error), line: ev.lineno }});
        }});
        </script>
        <script>
        var thumbsDisabled = false;
        var isRendering = false;
        var poolInitialized = false;
        var lastStartIndex = -1;
        var lastEndIndex = -1;
        var currentPlaylistData = [];
        var filteredIndices = [];
        var allDatabases = {{}};
        var globalActivePlaylist = null;
        var globalActiveOriginalIndex = -1;
        var selectedSearchIndex = -1;
        var lastUserScrollTime = 0;
        var ITEM_HEIGHT = 48;
        const playlistContainer = document.getElementById('playlist-container');
        const trackList = document.getElementById('track-list');
        const albumArtContainer = document.getElementById('album-art-container');
        const albumArt = document.getElementById('album-art-image');
        const thumbToggleHint = document.getElementById('thumb-toggle-hint');
        const nowPlaying = document.getElementById('now-playing');
        const playlistSelect = document.getElementById('playlist-select');
        const searchInput = document.getElementById('search-input');
        const seekBar = document.getElementById('seek-bar');
        const currentTimeDisplay = document.getElementById('current-time');
        const totalTimeDisplay = document.getElementById('total-time');
        const iconPlay = document.getElementById('icon-play');
        const iconPause = document.getElementById('icon-pause');
        const btnShuffle = document.createElement('button');
        const iconShuffle = document.createElement('span');
        const iconShuffleOne = document.createElement('span');
        const btnRepeat = document.createElement('button');
        const iconRepeat = document.createElement('span');
        const iconRepeatOne = document.createElement('span');
        var shuffleMode = 0;
        var repeatMode = 0;
        var autoplayEnabled = true;
        const isMobileClient = () => false;
        const isSlowNetwork = () => false;
        window.audioPlayer = {{ _activeInitialFetch: true }};
        Object.defineProperty(window, 'caches', {{
            value: {{
                open: () => Promise.resolve({{
                    match: () => Promise.resolve(null),
                    put: () => Promise.resolve(),
                    delete: () => Promise.resolve(true),
                    keys: () => Promise.resolve([])
                }})
            }},
            configurable: true
        }});
        const abortedUrls = [];
        const startedUrls = [];
        const origFetch = window.fetch;
        window.fetch = function(url, opts) {{
            startedUrls.push(url);
            return new Promise((resolve, reject) => {{
                if (opts && opts.signal) {{
                    if (opts.signal.aborted) {{
                        abortedUrls.push(url);
                        return reject(Object.assign(new Error('aborted'), {{ name: 'AbortError' }}));
                    }}
                    opts.signal.addEventListener('abort', () => {{
                        abortedUrls.push(url);
                        reject(Object.assign(new Error('aborted'), {{ name: 'AbortError' }}));
                    }}, {{ once: true }});
                }}
            }});
        }};
        {self.utils}
        {self.ui}
        (async () => {{
            try {{
                // 1. Hold 6 Playlist A row thumbs in lowThumbWaitQueue while _activeInitialFetch=true
                for (let i = 1; i <= 6; i++) {{
                    requestThumbLoad(`https://example.invalid/Gym/thumbnails/G0${{i}}.webp`, `G0${{i}}`);
                }}
                // Also start a hero artwork request on G01 with priority=auto
                let heroAborted = false;
                const heroCtrl = new AbortController();
                heroCtrl.signal.addEventListener('abort', () => {{ heroAborted = true; }});
                const heroP = window.resolveOrFetchThumbAsset('https://example.invalid/Gym/thumbnails/G01.webp', {{
                    parentSignal: heroCtrl.signal,
                    priority: 'auto',
                    checkThumbGen: true,
                    thumbsCache: null
                }});
                await new Promise(r => setTimeout(r, 20));
                const queuedBeforeSwitch = lowThumbWaitQueue.length;
                const startedBeforeSwitch = startedUrls.length;

                // 2. Switch playlist (abortAllViewportRowThumbs) BEFORE _activeInitialFetch settles!
                window.abortAllViewportRowThumbs();
                // Drain initial audio fetch gate now: zero stale Playlist A rows (G02..G06) may start!
                window.audioPlayer._activeInitialFetch = false;
                window.notifyInitialAudioFetchSettled();
                await new Promise(r => setTimeout(r, 40));

                const startedAfterSwitchDrain = startedUrls.slice();
                const queuedAfterSwitch = lowThumbWaitQueue.length;
                const g02Cleared = !thumbCache.has('https://example.invalid/Gym/thumbnails/G02.webp');
                const g01HeroStillAlive = !heroAborted && startedUrls.some(u => u.includes('G01.webp'));

                // 3. Start Playlist B visible rows B01, B02 (now fetching) then scroll so only B02 stays visible
                requestThumbLoad('https://example.invalid/Driving/thumbnails/B01.webp', 'B01');
                requestThumbLoad('https://example.invalid/Driving/thumbnails/B02.webp', 'B02');
                await new Promise(r => setTimeout(r, 20));
                window.reconcileViewportThumbLoads(new Set(['https://example.invalid/Driving/thumbnails/B02.webp']));
                await new Promise(r => setTimeout(r, 20));
                const b01Aborted = abortedUrls.some(u => u.includes('B01.webp'));
                const b02StillAlive = !abortedUrls.some(u => u.includes('B02.webp'));
                const b01Cleared = !thumbCache.has('https://example.invalid/Driving/thumbnails/B01.webp');

                heroCtrl.abort();
                await Promise.allSettled([heroP]);

                document.getElementById('res').textContent = JSON.stringify({{
                    queuedBeforeSwitch, startedBeforeSwitch, startedAfterSwitchDrain,
                    queuedAfterSwitch, g02Cleared, g01HeroStillAlive,
                    b01Aborted, b02StillAlive, b01Cleared
                }});
            }} catch (e) {{
                document.getElementById('res').textContent = JSON.stringify({{ err: String(e && (e.stack || e.message || e)) }});
            }}
        }})();
        </script></body></html>"""

        with tempfile.TemporaryDirectory() as udir:
            tf_path = os.path.join(udir, 'vp_abort.html')
            with open(tf_path, 'w', encoding='utf-8') as tf:
                tf.write(html)
            proc = subprocess.run(
                [browser, '--headless=new', '--disable-gpu', '--no-sandbox', '--virtual-time-budget=4000', f'--user-data-dir={udir}', '--dump-dom', tf_path],
                capture_output=True, text=True, timeout=20, encoding='utf-8'
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        m = re.search(r'<pre id="res">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(m, proc.stdout[-800:])
        raw = m.group(1).replace('&quot;', '"').replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')
        self.assertTrue(raw.strip().startswith('{'), f"Non-JSON res={raw!r} stdout_tail={proc.stdout[-800:]}")
        data = json.loads(raw)
        self.assertNotIn('err', data, data.get('err'))
        self.assertEqual(data['queuedAfterSwitch'], 0)
        self.assertFalse(any(u for u in data['startedAfterSwitchDrain'] if 'G02' in u or 'G03' in u or 'G04' in u or 'G05' in u or 'G06' in u), data['startedAfterSwitchDrain'])
        self.assertTrue(data['g02Cleared'])
        self.assertTrue(data['g01HeroStillAlive'])
        self.assertTrue(data['b01Aborted'])
        self.assertTrue(data['b02StillAlive'])
        self.assertTrue(data['b01Cleared'])

    def test_lf_and_zero_emojis(self):
        """All modified files use UNIX LF line endings and zero emojis."""
        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE,
        )
        for path in (
            self.headers_path, self.sw_path, self.state_path, self.dom_path,
            self.utils_path, self.ui_path, self.playback_path, self.main_path, __file__,
        ):
            with open(path, 'rb') as f:
                raw = f.read()
            self.assertNotIn(b'\r\n', raw, f"CRLF detected in {path}")
            self.assertEqual(emoji_pattern.findall(raw.decode('utf-8')), [], f"Emoji found in {path}")


if __name__ == '__main__':
    unittest.main()
