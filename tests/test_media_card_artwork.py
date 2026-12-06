import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest


YOUTUBE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


class TestMediaCardArtwork(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def _read(rel_path):
            with open(os.path.join(YOUTUBE_DIR, rel_path), "r", encoding="utf-8") as f:
                return f.read()

        cls.state_js = _read("js/state.js")
        cls.ui_js = _read("js/ui.js")
        cls.utils_js = _read("js/utils.js")
        cls.playback_js = _read("js/playback.js")
        cls.main_js = _read("js/main.js")
        cls.sw_js = _read("sw.js")

    def test_purple_note_artwork_uses_static_png_asset_and_offline_fallback(self):
        note_asset = os.path.join(YOUTUBE_DIR, "assets", "purple-note.png")
        self.assertTrue(os.path.isfile(note_asset), "Missing assets/purple-note.png")
        self.assertIn("'./assets/purple-note.png'", self.sw_js)

        match = re.search(
            r"function\s+getPurpleNoteArtwork\s*\(\s*\)\s*\{[\s\S]*?\n    \}",
            self.ui_js,
        )
        self.assertIsNotNone(match)
        self.assertIn("PURPLE_NOTE_PNG_DATA_URI", self.ui_js)
        self.assertIn("assets/purple-note.png", self.ui_js)
        self.assertIn("function getPurpleNoteArtworkList()", self.ui_js)
        self.assertIn("type: 'image/png'", self.ui_js)
        self.assertNotIn("canvas.toDataURL(", self.ui_js[self.ui_js.find("PURPLE_NOTE_PNG_DATA_URI"):])
        self.assertNotIn("{ src: sqCached, sizes: '512x512'", self.playback_js)
        self.assertNotIn("{ src: currentSq, sizes: '512x512'", self.playback_js)
        self.assertNotIn("sizes: '512x512'", self.main_js)

    def test_cached_square_artwork_ignores_search_skips_opaque_and_avoids_canvas_readback(self):
        match = re.search(
            r"async\s+function\s+getCachedSquareArtwork\s*\([\s\S]*?\n    \}",
            self.utils_js,
        )
        self.assertIsNotNone(match)
        body = match.group(0)
        self.assertIn("{ ignoreSearch: true }", body)
        self.assertIn("cachedResp.type === 'opaque'", body)
        self.assertIn("blobToDataUrl", body)
        self.assertNotIn("renderBitmapSquareDataUrl", body)
        self.assertNotIn("canvas.toDataURL", body)
        self.assertNotIn("fetch(", body)
        self.assertNotIn("new Image", body)
        self.assertIn("cache.match(event.request.url, { ignoreSearch: true })", self.sw_js)

    def test_cached_thumbs_override_thumbs_disabled_while_uncached_stay_silent(self):
        self.assertIn("window.cachedThumbUrlSet = new Set();", self.state_js)
        self.assertIn("window.isTrackThumbCached = isTrackThumbCached;", self.utils_js)
        self.assertIn("window.refreshCachedThumbUrls = refreshCachedThumbUrls;", self.utils_js)
        self.assertIn("window.prewarmCachedSquareArtwork = prewarmCachedSquareArtwork;", self.utils_js)

        match = re.search(
            r"window\.publishTrackMetadata\s*=\s*function[\s\S]*?\n        \};",
            self.playback_js,
        )
        self.assertIsNotNone(match)
        body = match.group(0)
        self.assertIn("isTrackThumbCached(track)", body)
        self.assertIn("const canIncludeRemoteArtwork = Boolean((!thumbsDisabled || isThumbCached)", body)
        self.assertIn("const shouldAppendRemoteToInline = Boolean(!thumbsDisabled && canIncludeRemoteArtwork);", body)
        self.assertIn("else if (thumbsDisabled && thumbUrl)", body)
        self.assertIn("getCachedSquareArtwork(track.id, thumbUrl", body)
        self.assertNotIn("else if (!sqUrl && canIncludeRemoteArtwork", body)
        self.assertIn("buildArtworkPayload", body)

        # Front-end GUI strictly hides player album art and playlist thumbnails when thumbsDisabled is true (even if cached)
        self.assertNotIn("const isPlayerThumbCached =", self.playback_js)
        self.assertIn("if (!thumbsDisabled && thumbUrl)", self.playback_js)
        self.assertNotIn("if (thumbsDisabled && !isCachedThumb)", self.main_js)
        self.assertIn("window.syncCachedThumbUI = syncCachedThumbUI;", self.main_js)
        self.assertNotIn("(!thumbsDisabled || isCachedThumb) && thumbUrl", self.ui_js)
        self.assertIn("if (!thumbsDisabled && getThumbUrl(track))", self.ui_js)

        single_match = re.search(
            r"async function downloadSingleTrack\([\s\S]*?\n    \}",
            self.playback_js,
        )
        self.assertIsNotNone(single_match)
        single_body = single_match.group(0)
        self.assertIn("!thumbsDisabled && thumbsCache && thumbUrl", single_body)
        self.assertIn("if (!thumbsDisabled && track.file_path && track.id)", single_body)

    def test_download_caches_reject_opaque_thumbnail_responses(self):
        thumb_puts = [
            idx
            for idx, line in enumerate(self.playback_js.splitlines())
            if "thumbsCache.put(" in line
        ]
        self.assertGreaterEqual(len(thumb_puts), 3)
        lines = self.playback_js.splitlines()
        for idx in thumb_puts:
            guard_line = lines[idx - 1]
            self.assertIn("type !== 'opaque'", guard_line)
            self.assertNotIn("type === 'opaque'", guard_line)

    def test_runtime_chromium_cached_thumb_overrides_thumbs_disabled_preemptively(self):
        if not BROWSER_PATH:
            self.skipTest("No Chromium binary installed in environment")

        script_html = f"""<!DOCTYPE html><html><head><script>
        window.__errors = [];
        window.addEventListener('error', e => window.__errors.push(String(e && (e.message || e.error || e))));
        var playlistSelect = {{ value: 'Songs', blur() {{}} }};
        var lastValidPlaylist = 'Songs';
        var searchInput = {{ value: '', blur() {{}} }};
        var trackList = {{ style: {{}}, children: [], querySelector() {{ return null; }} }};
        var playlistContainer = {{ scrollTop: 0, clientHeight: 400, scrollHeight: 4000, scrollTo() {{}} }};
        var playlistMessage = {{ style: {{}}, innerHTML: '' }};
        var currentTitle = {{ textContent: '', style: {{}} }};
        var currentChannel = {{ textContent: '' }};
        var seekBar = {{ max: 0, value: 0 }};
        var totalTimeDisplay = {{ textContent: '0:00' }};
        var currentTimeDisplay = {{ textContent: '0:00' }};
        var albumArtContainer = {{ classList: {{ _s: new Set(['no-art']), add(c){{this._s.add(c);}}, remove(c){{this._s.delete(c);}}, contains(c){{return this._s.has(c);}} }} }};
        var albumArt = {{ style: {{ display: 'none' }}, src: '', attributes: {{}}, setAttribute(k,v){{this.attributes[k]=v;}}, removeAttribute(k){{delete this.attributes[k]; this.src='';}} }};
        var thumbToggleHint = {{ style: {{ display: 'none' }}, innerHTML: '' }};
        var nowPlaying = {{ style: {{ removeProperty() {{}} }} }};
        var audioPlayer = {{
            paused: false, switching: false, duration: 180, currentTime: 0, playbackRate: 1.0,
            _pendingSeek: null, src: 'stub', _streamDone: false,
            switchTrack() {{}}, play() {{ return Promise.resolve(); }}, pause() {{}}, instantPause() {{}}
        }};
        window.__thumbStore = new Map();
        window.__networkFetches = [];
        window.fetch = function(url) {{
            window.__networkFetches.push(String(url));
            return Promise.reject(new Error('unexpected network fetch when thumbsDisabled'));
        }};
        var __mockCaches = {{
            open(name) {{
                return Promise.resolve({{
                    keys() {{
                        if (name !== 'yt-player-thumbs') return Promise.resolve([]);
                        return Promise.resolve(Array.from(window.__thumbStore.keys()).map(u => ({{ url: u }})));
                    }},
                    match(req) {{
                        const reqUrl = (typeof req === 'string' ? req : req.url).split('?')[0];
                        for (const [k, v] of window.__thumbStore.entries()) {{
                            if (k.split('?')[0] === reqUrl) return Promise.resolve(v.clone());
                        }}
                        return Promise.resolve(null);
                    }},
                    put() {{ return Promise.resolve(); }}
                }});
            }},
            match(req) {{ return Promise.resolve(null); }}
        }};
        try {{
            Object.defineProperty(window, 'caches', {{ configurable: true, writable: true, value: __mockCaches }});
        }} catch (e) {{
            window.caches = __mockCaches;
        }}
        function updateTimeUI() {{}}
        function scrollToTrack() {{}}
        function renderVirtualTracks() {{}}
        function setPlayUI() {{}}
        function updateMediaSessionPosition() {{}}
        function loadLyrics() {{}}
        function showEphemeralToast() {{}}
        function startLiveAudioAnchor() {{}}
        function MediaMetadata(o) {{ this.title = o.title; this.artist = o.artist; this.artwork = o.artwork; }}
        try {{
            Object.defineProperty(navigator, 'mediaSession', {{
                configurable: true,
                value: {{ metadata: null, playbackState: 'paused', setActionHandler() {{}}, setPositionState() {{}} }}
            }});
        }} catch (e) {{
            navigator.mediaSession = {{ metadata: null, playbackState: 'paused' }};
        }}
        </script><script>
        {self.state_js}
        </script><script>
        {self.utils_js.replace('"__API_GATEWAY_URL__"', '"https://music.invalid"')}
        </script><script>
        function getPurpleNoteArtwork() {{ return 'data:image/png;base64,PURPLENOTE'; }}
        function getPurpleNoteArtworkList() {{ return [{{ src: 'data:image/png;base64,PURPLENOTE', sizes: '256x256', type: 'image/png' }}]; }}
        hasMediaSession = true;
        isMobileDevice = true;
        thumbsDisabled = true;
        {self.playback_js}
        </script></head><body><script>
        (async function() {{
            const cachedBytes = new Uint8Array([82, 73, 70, 70]);
            const cachedResp = new Response(cachedBytes, {{ status: 200, headers: {{ 'Content-Type': 'image/webp' }} }});
            window.__thumbStore.set('https://music.invalid/Songs/thumbnails/CACHED1.webp?v=112233', cachedResp);

            await refreshCachedThumbUrls();

            const cachedTrack = {{ id: 'CACHED1', title: 'Cached Track', channel: 'Ch', duration: 'PT3M', file_path: 'Songs/CACHED1.opus', thumbnail_path: 'Songs/thumbnails/CACHED1.webp', color: '#112233' }};
            const uncachedTrack = {{ id: 'UNCACHED2', title: 'Uncached Track', channel: 'Ch', duration: 'PT3M', file_path: 'Songs/UNCACHED2.opus', thumbnail_path: 'Songs/thumbnails/UNCACHED2.webp', color: '#445566' }};
            allDatabases['Songs'] = [cachedTrack, uncachedTrack];
            currentPlaylistData = allDatabases['Songs'];
            shuffleMode = 0;

            // 1. Prewarm cached track (as next track or boot) before playing -> artwork must be 0ms inline data URL
            await playTrackSelection('Songs', 1, false); // Start on uncached first
            const uncachedArt = navigator.mediaSession.metadata.artwork.slice();
            const uncachedPlayerDisplay = albumArt.style.display;
            const uncachedHint = thumbToggleHint.style.display;

            // Prewarm CACHED1 preemptively and switch back to CACHED1 with thumbsDisabled still true
            await new Promise(resolve => getCachedSquareArtwork(cachedTrack.id, getThumbUrl(cachedTrack), () => resolve()));
            await playTrackSelection('Songs', 0, false);
            const cachedPrewarmedArt = navigator.mediaSession.metadata.artwork.slice();
            const cachedPlayerDisplay = albumArt.style.display;
            const cachedPlayerHasNoArtClass = albumArtContainer.classList.contains('no-art');
            const cachedPlayerSrcPrefix = String(albumArt.src).slice(0, 16);
            const cachedHint = thumbToggleHint.style.display;

            // 2. Also test CACHED1 when NOT yet in artworkSquareCache (cold boot, only in yt-player-thumbs):
            // artwork[0] MUST immediately be cached thumbUrl ahead of fallbackIcon, NEVER purple note first
            artworkSquareCache.clear();
            await playTrackSelection('Songs', 0, false);
            const syncColdBootArt = navigator.mediaSession.metadata.artwork.slice();
            for (let t = 0; t < 30; t++) {{
                if (navigator.mediaSession.metadata && navigator.mediaSession.metadata.artwork[0] && navigator.mediaSession.metadata.artwork[0].src.startsWith('data:image/webp')) break;
                await new Promise(r => setTimeout(r, 15));
            }}
            const asyncResolvedColdBootArt = navigator.mediaSession.metadata.artwork.slice();

            return {{
                isCachedCheck1: isTrackThumbCached(cachedTrack),
                isCachedCheck2: isTrackThumbCached(uncachedTrack),
                uncachedArt,
                uncachedPlayerDisplay,
                uncachedHint,
                cachedPrewarmedArt,
                cachedPlayerDisplay,
                cachedPlayerHasNoArtClass,
                cachedPlayerSrcPrefix,
                cachedHint,
                syncColdBootArt,
                asyncResolvedColdBootArt,
                networkFetchCount: window.__networkFetches.length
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
        self.assertTrue(data["isCachedCheck1"])
        self.assertFalse(data["isCachedCheck2"])
        self.assertEqual(data["networkFetchCount"], 0)
        # Uncached track uses purple note fallback & keeps player art hidden
        self.assertIn("PURPLENOTE", data["uncachedArt"][0]["src"])
        self.assertEqual(data["uncachedPlayerDisplay"], "none")
        self.assertEqual(data["uncachedHint"], "inline-flex")
        # Pre-warmed cached track overrides thumbsDisabled ONLY in Media Card (inline data URL, zero purple note)
        # while strictly keeping front-end GUI album art hidden and "Show thumbnails" hint visible,
        # and omitting redundant 512x512 HTTP thumbUrl once inline data URL is in RAM
        self.assertEqual(len(data["cachedPrewarmedArt"]), 1)
        self.assertTrue(data["cachedPrewarmedArt"][0]["src"].startswith("data:image/webp;base64,"))
        self.assertNotIn("PURPLENOTE", json.dumps(data["cachedPrewarmedArt"]))
        self.assertNotIn("CACHED1.webp", json.dumps(data["cachedPrewarmedArt"]))
        self.assertEqual(data["cachedPlayerDisplay"], "none")
        self.assertTrue(data["cachedPlayerHasNoArtClass"])
        self.assertNotIn("data:image/", data["cachedPlayerSrcPrefix"])
        self.assertEqual(data["cachedHint"], "inline-flex")
        # Cold-boot cached track (before async decode) puts thumbUrl FIRST ahead of purple note in Media Card
        self.assertIn("CACHED1.webp", data["syncColdBootArt"][0]["src"])
        # After async FileReader decode, resolves directly to inline data URL ONLY (no secondary HTTP URL fetch)
        self.assertEqual(len(data["asyncResolvedColdBootArt"]), 1)
        self.assertTrue(data["asyncResolvedColdBootArt"][0]["src"].startswith("data:image/webp;base64,"))
        self.assertNotIn("CACHED1.webp", json.dumps(data["asyncResolvedColdBootArt"]))


if __name__ == "__main__":
    unittest.main()
