import http.server
import json
import os
import re
import shutil
import socketserver
import subprocess
import tempfile
import threading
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
        core_match = re.search(r"const CORE_ASSETS = \[([\s\S]*?)\];", self.sw_js)
        self.assertIsNotNone(core_match)
        self.assertNotIn("purple-note.png", core_match.group(1))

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

    def test_cached_square_artwork_ignores_search_skips_opaque_and_crops_non_square(self):
        match = re.search(
            r"async\s+function\s+getCachedSquareArtwork\s*\([\s\S]*?\n    \}",
            self.utils_js,
        )
        self.assertIsNotNone(match)
        body = match.group(0)
        self.assertIn("{ ignoreSearch: true }", body)
        self.assertIn("cachedResp.type === 'opaque'", body)
        self.assertIn("blobToSquareDataUrl", body)
        self.assertNotIn("renderBitmapSquareDataUrl", body)
        self.assertNotIn("canvas.toDataURL", body)
        self.assertNotIn("fetch(", body)
        self.assertNotIn("new Image", body)
        # Square images stay on zero-canvas blobToDataUrl inside blobToSquareDataUrl; non-square (e.g. 16:9) crop 1:1
        sq_match = re.search(
            r"async\s+function\s+blobToSquareDataUrl\s*\([\s\S]*?\n    \}",
            self.utils_js,
        )
        self.assertIsNotNone(sq_match)
        sq_body = sq_match.group(0)
        self.assertIn("isAlreadySquare", sq_body)
        self.assertIn("return blobToDataUrl(blob);", sq_body)
        self.assertIn("renderBitmapSquareDataUrl(bitmap, bitmap.width, bitmap.height)", sq_body)
        self.assertIn("loadImageFromBlob(blob)", sq_body)
        self.assertIn("loadImageFromSrc(rawDataUrl)", sq_body)
        self.assertIn("isCanvasRenderedNonBlank", self.utils_js)
        self.assertIn("img.decode()", self.utils_js)
        self.assertIn("willReadFrequently: true", self.utils_js)
        self.assertIn("cache.match(event.request.url, { ignoreSearch: true })", self.sw_js)

    def test_cached_thumbs_override_thumbs_disabled_while_uncached_stay_silent(self):
        self.assertIn("window.cachedThumbUrlSet = new Set();", self.state_js)
        self.assertIn("window.isTrackThumbCached = isTrackThumbCached;", self.utils_js)
        self.assertIn("window.refreshCachedThumbUrls = refreshCachedThumbUrls;", self.utils_js)
        self.assertIn("window.prewarmCachedSquareArtwork = prewarmCachedSquareArtwork;", self.utils_js)
        self.assertIn("window.stripActiveThumbnailRequests = stripActiveThumbnailRequests;", self.ui_js)
        self.assertIn("window.purgePartialCachedThumbs = purgePartialCachedThumbs;", self.utils_js)

        match = re.search(
            r"window\.publishTrackMetadata\s*=\s*function[\s\S]*?\n        \};",
            self.playback_js,
        )
        self.assertIsNotNone(match)
        body = match.group(0)
        self.assertIn("isTrackThumbCached(track)", body)
        self.assertIn("const hasVerifiedSq = Boolean(", body)
        self.assertIn("else if (thumbsDisabled && thumbUrl)", body)
        self.assertIn("getCachedSquareArtwork(track.id, thumbUrl", body)
        self.assertNotIn("sizes: '512x512'", body)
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
        self.assertGreaterEqual(len(thumb_puts), 2)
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
        const __origFetch = window.fetch.bind(window);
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
                    put() {{ return Promise.resolve(); }},
                    delete(req) {{
                        const reqUrl = (typeof req === 'string' ? req : req.url).split('?')[0];
                        for (const k of Array.from(window.__thumbStore.keys())) {{
                            if (k.split('?')[0] === reqUrl) window.__thumbStore.delete(k);
                        }}
                        return Promise.resolve(true);
                    }}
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
            // Minimal valid 1x1 WebP (RL) and truncated/corrupt WebP bytes for atomic validation tests
            const validWebpB64 = 'UklGRiQAAABXRUJQVlA4IBgAAAAwAQCdASoBAAEAAwA0JaQAA3AA/vuUAAA=';
            const validBin = atob(validWebpB64);
            const cachedBytes = new Uint8Array(validBin.length);
            for (let i = 0; i < validBin.length; i++) cachedBytes[i] = validBin.charCodeAt(i);
            const cachedResp = new Response(cachedBytes, {{ status: 200, headers: {{ 'Content-Type': 'image/webp', 'Content-Length': String(cachedBytes.length) }} }});
            window.__thumbStore.set('https://music.invalid/Songs/thumbnails/CACHED1.webp?v=112233', cachedResp);

            const partialBytes = new Uint8Array([82, 73, 70, 70, 200, 0, 0, 0, 87, 69, 66, 80, 86, 80, 56, 32]);
            const partialResp = new Response(partialBytes, {{ status: 200, headers: {{ 'Content-Type': 'image/webp', 'Content-Length': '208' }} }});
            window.__thumbStore.set('https://music.invalid/Songs/thumbnails/CORRUPT3.webp?v=778899', partialResp);

            await refreshCachedThumbUrls();

            const cachedTrack = {{ id: 'CACHED1', title: 'Cached Track', channel: 'Ch', duration: 'PT3M', file_path: 'Songs/CACHED1.opus', thumbnail_path: 'Songs/thumbnails/CACHED1.webp', color: '#112233' }};
            const uncachedTrack = {{ id: 'UNCACHED2', title: 'Uncached Track', channel: 'Ch', duration: 'PT3M', file_path: 'Songs/UNCACHED2.opus', thumbnail_path: 'Songs/thumbnails/UNCACHED2.webp', color: '#445566' }};
            const corruptTrack = {{ id: 'CORRUPT3', title: 'Corrupt Track', channel: 'Ch', duration: 'PT3M', file_path: 'Songs/CORRUPT3.opus', thumbnail_path: 'Songs/thumbnails/CORRUPT3.webp', color: '#778899' }};
            allDatabases['Songs'] = [cachedTrack, uncachedTrack, corruptTrack];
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

            // 2. Cold boot (not yet decoded in artworkSquareCache):
            // Must atomically pass ONLY Purple Note initially (never unverified HTTP thumbUrl), then swap to full verified data URL
            artworkSquareCache.clear();
            await playTrackSelection('Songs', 0, false);
            const syncColdBootArt = navigator.mediaSession.metadata.artwork.slice();
            for (let t = 0; t < 100; t++) {{
                if (navigator.mediaSession.metadata && navigator.mediaSession.metadata.artwork[0] && navigator.mediaSession.metadata.artwork[0].src.startsWith('data:image/webp')) break;
                await new Promise(r => setTimeout(r, 40));
            }}
            const asyncResolvedColdBootArt = navigator.mediaSession.metadata.artwork.slice();

            // 3. Corrupted/partial cached thumb must be rejected, purged from CacheStorage, marked uncached, and show Purple Note (never black)
            await playTrackSelection('Songs', 2, false);
            for (let t = 0; t < 50; t++) {{
                if (!window.__thumbStore.has('https://music.invalid/Songs/thumbnails/CORRUPT3.webp?v=778899')) break;
                await new Promise(r => setTimeout(r, 40));
            }}
            const corruptArt = navigator.mediaSession.metadata.artwork.slice();
            const corruptStillInStore = window.__thumbStore.has('https://music.invalid/Songs/thumbnails/CORRUPT3.webp?v=778899');
            const corruptStillMarked = isTrackThumbCached(corruptTrack);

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
                corruptArt,
                corruptStillInStore,
                corruptStillMarked,
                networkFetchCount: window.__networkFetches.length
            }};
        }})().catch(err => ({{ error: err && (err.stack || err.message || String(err)) }})).then(async res => {{
            const payload = JSON.stringify(res);
            const pre = document.createElement('pre');
            pre.id = 'test-result';
            pre.textContent = payload;
            document.body.appendChild(pre);
            await __origFetch('/__done', {{ method: 'POST', body: payload }});
        }});
        </script></body></html>"""

        done_event = threading.Event()
        result_holder = {"json": ""}
        html_bytes = script_html.encode("utf-8")

        class HarnessHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_GET(self):
                if self.path.split("?")[0] == "/test.html":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(html_bytes)))
                    self.end_headers()
                    self.wfile.write(html_bytes)
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                if self.path.split("?")[0] == "/__done":
                    length = int(self.headers.get("Content-Length") or "0")
                    result_holder["json"] = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", "2")
                    self.end_headers()
                    self.wfile.write(b"ok")
                    done_event.set()
                    return
                self.send_response(404)
                self.end_headers()

        class ReusableTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        server = ReusableTCPServer(("127.0.0.1", 0), HarnessHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}/test.html"
            with tempfile.TemporaryDirectory() as udir:
                proc = None
                try:
                    proc = subprocess.Popen(
                        [
                            BROWSER_PATH,
                            "--headless=new",
                            "--disable-gpu",
                            "--no-sandbox",
                            f"--user-data-dir={udir}",
                            url,
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    finished = done_event.wait(timeout=20.0)
                finally:
                    if proc is not None and proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            proc.kill()
        finally:
            server.shutdown()
            server.server_close()

        self.assertTrue(finished, "Timed out waiting for media card artwork harness /__done")
        data = json.loads(result_holder["json"])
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
        # Cold-boot cached track atomically starts on Purple Note (never unverified HTTP thumbUrl), then swaps to full verified data URL
        self.assertIn("PURPLENOTE", data["syncColdBootArt"][0]["src"])
        self.assertNotIn("CACHED1.webp", json.dumps(data["syncColdBootArt"]))
        # After async FileReader + byte/bitmap validation, resolves directly to inline data URL ONLY
        self.assertEqual(len(data["asyncResolvedColdBootArt"]), 1)
        self.assertTrue(data["asyncResolvedColdBootArt"][0]["src"].startswith("data:image/webp;base64,"))
        self.assertNotIn("CACHED1.webp", json.dumps(data["asyncResolvedColdBootArt"]))
        # Corrupted/partial cache entry is deleted, unmarked, and falls back atomically to Purple Note
        self.assertIn("PURPLENOTE", data["corruptArt"][0]["src"])
        self.assertFalse(data["corruptStillInStore"])
        self.assertFalse(data["corruptStillMarked"])


    def test_runtime_chromium_thumbs_disabled_toggle_strips_inflight_and_purges_partial(self):
        if not BROWSER_PATH:
            self.skipTest("No Chromium binary installed in environment")

        script_html = f"""<!DOCTYPE html><html><head><script>
        var trackList = {{ children: [], querySelectorAll() {{ return []; }} }};
        var thumbToggleHint = {{ style: {{ display: 'none' }}, innerHTML: '' }};
        var albumArtContainer = {{ classList: {{ _s: new Set(), add(c){{this._s.add(c);}}, remove(c){{this._s.delete(c);}}, contains(c){{return this._s.has(c);}} }}, dataset: {{}} }};
        var albumArt = {{ style: {{ display: 'block' }}, src: 'https://music.invalid/Songs/thumbnails/INFLIGHT1.webp', complete: false, naturalWidth: 0, attributes: {{ src: 'https://music.invalid/Songs/thumbnails/INFLIGHT1.webp' }}, getAttribute(k){{return this.attributes[k];}}, removeAttribute(k){{delete this.attributes[k]; this.src='';}} }};
        var nowPlaying = {{ style: {{ removeProperty() {{}} }} }};
        window.__thumbStore = new Map();
        var __mockCaches = {{
            open() {{
                return Promise.resolve({{
                    keys() {{ return Promise.resolve(Array.from(window.__thumbStore.keys()).map(u => ({{ url: u }}))); }},
                    match(req) {{
                        const reqUrl = (typeof req === 'string' ? req : req.url).split('?')[0];
                        for (const [k, v] of window.__thumbStore.entries()) {{
                            if (k.split('?')[0] === reqUrl) return Promise.resolve(v.clone());
                        }}
                        return Promise.resolve(null);
                    }},
                    put(k, v) {{ window.__thumbStore.set(typeof k === 'string' ? k : k.url, v); return Promise.resolve(); }},
                    delete(req) {{
                        const reqUrl = (typeof req === 'string' ? req : req.url).split('?')[0];
                        for (const k of Array.from(window.__thumbStore.keys())) {{
                            if (k.split('?')[0] === reqUrl) window.__thumbStore.delete(k);
                        }}
                        return Promise.resolve(true);
                    }}
                }});
            }},
            match() {{ return Promise.resolve(null); }}
        }};
        try {{ Object.defineProperty(window, 'caches', {{ configurable: true, writable: true, value: __mockCaches }}); }} catch (e) {{ window.caches = __mockCaches; }}
        function applyShuffleUI() {{}}
        function applyRepeatUI() {{}}
        function applyAutoplayUI() {{}}
        </script><script>
        {self.state_js}
        isMobileDevice = false;
        hasMediaSession = false;
        thumbsDisabled = false;
        </script><script>
        {self.utils_js.replace('"__API_GATEWAY_URL__"', '"https://music.invalid"')}
        </script><script>
        {self.ui_js}
        </script></head><body><script>
        (async function() {{
            const __vtKeepAlive = setInterval(() => {{}}, 25);
            try {{
            const partialUrl = 'https://music.invalid/Songs/thumbnails/INFLIGHT1.webp?v=111111';
            const validWebpB64 = 'UklGRiQAAABXRUJQVlA4IBgAAAAwAQCdASoBAAEAAwA0JaQAA3AA/vuUAAA=';
            const bin = atob(validWebpB64);
            const validBytes = new Uint8Array(bin.length);
            for (let i = 0; i < bin.length; i++) validBytes[i] = bin.charCodeAt(i);
            const completeUrl = 'https://music.invalid/Songs/thumbnails/COMPLETE2.webp?v=222222';

            window.__thumbStore.set(partialUrl, new Response(new Uint8Array([82, 73, 70, 70, 200, 0, 0, 0, 87, 69, 66, 80]), {{ status: 200, headers: {{ 'Content-Type': 'image/webp', 'Content-Length': '208' }} }}));
            window.__thumbStore.set(completeUrl, new Response(validBytes, {{ status: 200, headers: {{ 'Content-Type': 'image/webp', 'Content-Length': String(validBytes.length) }} }}));
            await refreshCachedThumbUrls();

            // Simulate active abortable fetch + active list loader + pending retry timer + cached square entry for INFLIGHT1
            const ctrl = new AbortController();
            registerInFlightThumb(partialUrl, ctrl, 'INFLIGHT1');
            setCachedSquareArtwork('INFLIGHT1', 'data:image/webp;base64,PARTIAL');
            markTrackThumbCached(partialUrl);
            thumbsDisabled = false;
            requestThumbLoad(partialUrl, 'INFLIGHT1');
            scheduleThumbRetry(partialUrl);

            // Toggle thumbsDisabled ON and strip immediately
            thumbsDisabled = true;
            await stripActiveThumbnailRequests();

            return {{
                aborted: ctrl.signal.aborted,
                inFlightRemaining: window.inFlightThumbUrls.size,
                activeCtrlsRemaining: window.activeThumbAbortControllers.size,
                partialMarked: isTrackThumbCached({{ id: 'INFLIGHT1', thumbnail_path: 'Songs/thumbnails/INFLIGHT1.webp' }}),
                completeStillCached: isTrackThumbCached({{ id: 'COMPLETE2', thumbnail_path: 'Songs/thumbnails/COMPLETE2.webp' }}),
                partialInStore: window.__thumbStore.has(partialUrl),
                completeInStore: window.__thumbStore.has(completeUrl),
                playerSrc: albumArt.getAttribute('src') || null
            }};
            }} finally {{ clearInterval(__vtKeepAlive); }}
        }})().catch(e => ({{ error: String(e && (e.stack || e)) }})).then(r => {{
            const pre = document.createElement('pre');
            pre.id = 'strip-res';
            pre.textContent = JSON.stringify(r);
            document.body.appendChild(pre);
        }});
        </script></body></html>"""

        with tempfile.TemporaryDirectory() as udir:
            with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
                tf.write(script_html)
                tf_path = tf.name
            try:
                proc = subprocess.run(
                    [BROWSER_PATH, "--headless=new", "--disable-gpu", "--no-sandbox", "--virtual-time-budget=2000", f"--user-data-dir={udir}", "--dump-dom", tf_path],
                    capture_output=True, text=True, timeout=20, encoding="utf-8"
                )
            finally:
                if os.path.exists(tf_path):
                    os.remove(tf_path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        m = re.search(r'<pre id="strip-res">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(m, proc.stdout[-1000:])
        res = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&"))
        self.assertNotIn("error", res, res.get("error"))
        self.assertTrue(res["aborted"])
        self.assertEqual(res["inFlightRemaining"], 0)
        self.assertEqual(res["activeCtrlsRemaining"], 0)
        self.assertFalse(res["partialMarked"])
        self.assertTrue(res["completeStillCached"])
        self.assertFalse(res["partialInStore"])
        self.assertTrue(res["completeInStore"])
        self.assertIsNone(res["playerSrc"])


if __name__ == "__main__":
    unittest.main()
