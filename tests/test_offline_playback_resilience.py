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
from pathlib import Path

BROWSER_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\EdgeCore\154.0.4258.53\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\EdgeCore\152.0.4191.66\msedge.exe",
    shutil.which("google-chrome"),
    shutil.which("msedge"),
    shutil.which("chromium"),
    shutil.which("chromium-browser"),
    os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
]
BROWSER_PATH = next((p for p in BROWSER_CANDIDATES if p and os.path.exists(p)), None)

YOUTUBE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = YOUTUBE_DIR.parent


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class TestOfflinePlaybackResilience(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dom_content = read_text(YOUTUBE_DIR / "js" / "dom.js")
        cls.main_content = read_text(YOUTUBE_DIR / "js" / "main.js")
        cls.playback_content = read_text(YOUTUBE_DIR / "js" / "playback.js")
        cls.utils_content = read_text(YOUTUBE_DIR / "js" / "utils.js")
        cls.sw_content = read_text(YOUTUBE_DIR / "sw.js")

    def test_zero_emojis_and_unix_lf(self):
        emoji_pattern = re.compile(
            r"[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]",
            flags=re.UNICODE,
        )
        files = [
            YOUTUBE_DIR / "js" / "dom.js",
            YOUTUBE_DIR / "js" / "main.js",
            YOUTUBE_DIR / "js" / "playback.js",
            YOUTUBE_DIR / "js" / "utils.js",
            YOUTUBE_DIR / "sw.js",
            YOUTUBE_DIR / "tests" / "test_mobile_keyboard_offline_art_and_scoped_scroll.py",
            Path(__file__),
        ]
        for p in files:
            raw_bytes = p.read_bytes()
            self.assertEqual(raw_bytes.count(b"\r\n"), 0, f"Found CRLF in {p}")
            text = raw_bytes.decode("utf-8")
            self.assertEqual(emoji_pattern.findall(text), [], f"Found emojis in {p}")

    def test_static_contracts_decoupled_metadata_and_cache_first_lookup(self):
        # 1. Decouple Metadata from Connectivity State
        self.assertNotIn("Offline - playback stopped", self.main_content)
        self.assertNotIn("Offline - Error loading file", self.main_content)
        self.assertNotIn("Connect to internet or play offline downloads", self.main_content)

        # 2. Position & Partial Cache Preservation contracts
        self.assertIn("resumePosition > 0", self.dom_content)
        self.assertIn("cache.match(url, { ignoreSearch: true })", self.dom_content)
        self.assertIn("cache.match(cacheKeyUrl.href, { ignoreSearch: true })", self.sw_content)
        self.assertIn("await saveProgress(false);", self.dom_content)
        self.assertIn("cleanupInitialOnlineListener", self.dom_content)

        # 3. Cache-first lookup + offline track-advancement stripping contracts
        self.assertIn("window.markTrackAudioCached = markTrackAudioCached;", self.utils_content)
        self.assertIn("window.isTrackAudioCachedAsync = isTrackAudioCachedAsync;", self.utils_content)
        self.assertNotIn("findNextPlayableOfflineIndex", self.playback_content)
        self.assertNotIn("findNextPlayableOfflineIndex", self.main_content)
        self.assertNotIn("Offline: Connect to internet to play tracks", self.main_content)
        self.assertNotIn("Offline: Connect to internet to play tracks", self.playback_content)

    @unittest.skipUnless(BROWSER_PATH, "Chromium/Edge browser binary not available")
    def test_headless_offline_resilience_all_four_requirements(self):
        done_event = threading.Event()
        result_holder = {}

        # Real 160KB deterministic audio payload served over HTTP with Range support
        total_audio_bytes = 163840
        audio_payload = bytes((i * 31 + 7) & 0xFF for i in range(total_audio_bytes))
        chunk_first_limit = 65536
        drop_stream_event = threading.Event()
        state = {
            "drop_after_first_chunk": True,
            "allow_recovery": False,
            "audio_requests": [],
        }

        sample_db = [
            {
                "id": "trackOffline01",
                "title": "Track Alpha",
                "channel": "Artist One",
                "duration": 180,
                "file_path": "audio/track_one.webm",
            },
            {
                "id": "trackOffline02",
                "title": "Track Beta",
                "channel": "Artist Two",
                "duration": 210,
                "file_path": "audio/track_two.webm",
            },
            {
                "id": "trackOffline03",
                "title": "Track Gamma",
                "channel": "Artist Three",
                "duration": 25,
                "file_path": "audio/track_three.webm",
            },
            {
                "id": "trackOffline04",
                "title": "Track Delta ColdStart",
                "channel": "Artist Four",
                "duration": 30,
                "file_path": "audio/cold_start.webm",
            },
        ]

        class ResilienceHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_POST(self):
                if self.path == "/__done":
                    length = int(self.headers.get("Content-Length", "0"))
                    result_holder["json"] = self.rfile.read(length).decode("utf-8")
                    self.send_response(200)
                    self.end_headers()
                    done_event.set()
                    return
                if self.path == "/__enable_recovery":
                    state["allow_recovery"] = True
                    self.send_response(200)
                    self.end_headers()
                    return
                if self.path == "/__trigger_drop":
                    drop_stream_event.set()
                    self.send_response(200)
                    self.end_headers()
                    return
                self.send_response(404)
                self.end_headers()

            def do_GET(self):
                clean_path = self.path.split("?", 1)[0]
                if clean_path == "/test.html":
                    body = test_html.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if clean_path == "/audio/partial_stream.webm":
                    range_hdr = self.headers.get("Range")
                    state["audio_requests"].append({"path": self.path, "range": range_hdr or ""})
                    if state["drop_after_first_chunk"] and not range_hdr:
                        # Stream 64KB of 160KB, then close TCP mid-stream on trigger
                        state["drop_after_first_chunk"] = False
                        self.send_response(200)
                        self.send_header("Content-Type", "audio/webm")
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("Content-Length", str(total_audio_bytes))
                        self.end_headers()
                        try:
                            self.wfile.write(audio_payload[:chunk_first_limit])
                            self.wfile.flush()
                            drop_stream_event.wait(timeout=5.0)
                            self.connection.close()
                        except Exception:
                            pass
                        return
                    if not state["allow_recovery"]:
                        try:
                            self.connection.close()
                        except Exception:
                            pass
                        return
                    if range_hdr and range_hdr.startswith("bytes="):
                        start_str = range_hdr.split("=", 1)[1].split("-", 1)[0]
                        start = int(start_str) if start_str else 0
                        if start >= total_audio_bytes:
                            self.send_response(416)
                            self.send_header("Content-Range", f"bytes */{total_audio_bytes}")
                            self.end_headers()
                            return
                        slice_bytes = audio_payload[start:]
                        self.send_response(206)
                        self.send_header("Content-Type", "audio/webm")
                        self.send_header("Content-Length", str(len(slice_bytes)))
                        self.send_header("Content-Range", f"bytes {start}-{total_audio_bytes - 1}/{total_audio_bytes}")
                        self.end_headers()
                        self.wfile.write(slice_bytes)
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/webm")
                    self.send_header("Content-Length", str(total_audio_bytes))
                    self.end_headers()
                    self.wfile.write(audio_payload)
                    return
                if clean_path.endswith("/_Playlist_Database.json") or clean_path.endswith("_Playlist_Database.json"):
                    body = json.dumps(sample_db).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if clean_path in ("/audio/track_three.webm", "/audio/cold_start.webm"):
                    state["audio_requests"].append({"path": self.path, "range": self.headers.get("Range") or ""})
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/webm")
                    self.send_header("Content-Length", str(total_audio_bytes))
                    self.end_headers()
                    self.wfile.write(audio_payload)
                    return
                if clean_path.endswith(".webm"):
                    stub = audio_payload[:8192]
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/webm")
                    self.send_header("Content-Length", str(len(stub)))
                    self.end_headers()
                    self.wfile.write(stub)
                    return
                rel = clean_path.lstrip("/")
                if rel in ("manifest.json", "sw.js", "favicon.ico") or rel.startswith("assets/"):
                    data = b"{}" if rel.endswith(".json") else b""
                    ctype = "application/json" if rel.endswith(".json") else "application/octet-stream"
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if rel.startswith(("js/", "css/")):
                    fp = YOUTUBE_DIR / rel
                    if fp.is_file():
                        data = fp.read_bytes()
                        if rel == "js/state.js":
                            txt = data.decode("utf-8")
                            txt = txt.replace(
                                "let thumbsDisabled = getStoredSetting('yt_thumbs_disabled', isMobileDevice);",
                                "let thumbsDisabled = true;",
                            )
                            data = txt.encode("utf-8")
                        elif rel == "js/utils.js":
                            txt = data.decode("utf-8").replace(
                                "__API_GATEWAY_URL__",
                                f"http://127.0.0.1:{self.server.server_address[1]}",
                            )
                            txt = txt.replace(
                                "function getAudioUrl(track) {",
                                "function getAudioUrl(track) { if (track && track.file_path && !track.file_path.startsWith('http')) return `${window.location.origin}/${track.file_path}`;",
                            )
                            data = txt.encode("utf-8")
                        ctype = "text/css" if rel.endswith(".css") else "application/javascript"
                        self.send_response(200)
                        self.send_header("Content-Type", ctype + "; charset=utf-8")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", "0")
                self.end_headers()

        index_html = read_text(YOUTUBE_DIR / "index.html")
        pre_script = """
        <script>
        (function() {
            window.__mockOnline = true;
            try {
                Object.defineProperty(navigator, 'onLine', {
                    configurable: true,
                    get: function() { return window.__mockOnline; }
                });
            } catch (e) {}

            const origFetch = window.fetch.bind(window);
            window.fetch = function(input, init) {
                const reqUrl = typeof input === 'string' ? input : (input && input.url ? input.url : '');
                if (!window.__mockOnline && !reqUrl.includes('/__')) {
                    return Promise.reject(new TypeError('Failed to fetch'));
                }
                return origFetch.apply(window, arguments);
            };

            // Deterministic in-page MediaSource / SourceBuffer harness for byte-accurate Range tests
            function FakeSourceBuffer(ms) {
                this._ms = ms;
                this.updating = false;
                this._listeners = {};
                this._appendedBytes = 0;
                this._bufferedEnd = 0;
                this.buffered = {
                    length: 0,
                    start: function() { return 0; },
                    end: () => this._bufferedEnd
                };
            }
            FakeSourceBuffer.prototype.addEventListener = function(t, fn) {
                (this._listeners[t] = this._listeners[t] || []).push(fn);
            };
            FakeSourceBuffer.prototype.removeEventListener = function(t, fn) {
                const a = this._listeners[t];
                if (!a) return;
                const i = a.indexOf(fn);
                if (i >= 0) a.splice(i, 1);
            };
            FakeSourceBuffer.prototype._emit = function(t) {
                const a = (this._listeners[t] || []).slice();
                for (let i = 0; i < a.length; i++) a[i]({ type: t });
            };
            FakeSourceBuffer.prototype.appendBuffer = function(buf) {
                this.updating = true;
                this._appendedBytes += (buf ? buf.byteLength : 0);
                this._bufferedEnd = Math.max(this._bufferedEnd, Math.round((this._appendedBytes / 1000) * 10) / 10);
                this.buffered.length = this._appendedBytes > 0 ? 1 : 0;
                queueMicrotask(() => {
                    this.updating = false;
                    this._emit('updateend');
                });
            };
            FakeSourceBuffer.prototype.abort = function() {
                this.updating = false;
            };
            FakeSourceBuffer.prototype.remove = function() {
                this.updating = true;
                this._appendedBytes = 0;
                this._bufferedEnd = 0;
                this.buffered.length = 0;
                queueMicrotask(() => {
                    this.updating = false;
                    this._emit('updateend');
                });
            };

            function FakeMediaSource() {
                this.readyState = 'closed';
                this.sourceBuffers = [];
                this._listeners = {};
                this.duration = 180;
            }
            FakeMediaSource.isTypeSupported = function() { return true; };
            FakeMediaSource.prototype.addEventListener = function(t, fn) {
                (this._listeners[t] = this._listeners[t] || []).push(fn);
            };
            FakeMediaSource.prototype.addSourceBuffer = function() {
                const sb = new FakeSourceBuffer(this);
                this.sourceBuffers.push(sb);
                return sb;
            };
            FakeMediaSource.prototype.endOfStream = function() {
                this.readyState = 'ended';
            };
            FakeMediaSource.prototype._openNow = function() {
                if (this.readyState === 'open') return;
                this.readyState = 'open';
                const a = (this._listeners['sourceopen'] || []).slice();
                for (let i = 0; i < a.length; i++) a[i]({ type: 'sourceopen' });
            };
            window.MediaSource = FakeMediaSource;
            const origCreateObjUrl = URL.createObjectURL.bind(URL);
            URL.createObjectURL = function(obj) {
                if (obj instanceof FakeMediaSource) {
                    const fakeUrl = 'blob:fake-ms-' + Math.random().toString(36).slice(2);
                    window.__lastFakeMediaSource = obj;
                    return fakeUrl;
                }
                return origCreateObjUrl(obj);
            };
        })();
        </script>
        </head>
        """
        test_html = index_html.replace("</head>", pre_script)

        harness_script = """
        <script>
        window.__runOfflineResilienceTests = async function() {
            const out = { errors: [] };
            try {
                for (let i = 0; i < 200; i++) {
                    if (allDatabases['Gym'] && allDatabases['Gym'].length >= 4 && typeof audioPlayer !== 'undefined') break;
                    await new Promise(r => setTimeout(r, 50));
                }

                await caches.delete('yt-player-media');

                const activeEl = audioPlayer.active;
                if (activeEl) {
                    activeEl.play = () => Promise.resolve();
                    activeEl.pause = () => {};
                    let _src = '';
                    let _fakeCt = 0;
                    Object.defineProperty(activeEl, 'src', {
                        configurable: true,
                        get: () => _src,
                        set: (v) => {
                            _src = v || '';
                            if (_src.startsWith('blob:fake-ms-') && window.__lastFakeMediaSource) {
                                const ms = window.__lastFakeMediaSource;
                                queueMicrotask(() => ms._openNow());
                            }
                        }
                    });
                    Object.defineProperty(activeEl, 'currentTime', {
                        configurable: true,
                        get: () => _fakeCt,
                        set: (v) => { _fakeCt = Number(v) || 0; }
                    });
                    Object.defineProperty(activeEl, 'readyState', {
                        configurable: true,
                        get: () => (_src ? 4 : 0)
                    });
                    Object.defineProperty(activeEl, 'paused', {
                        configurable: true,
                        get: () => false
                    });
                }

                // --- REQUIREMENT 1: Decoupled Metadata from Connectivity State ---
                document.getElementById('current-title').textContent = 'Track Alpha';
                document.getElementById('current-title').style.color = '#ffffff';
                document.getElementById('current-channel').textContent = 'Artist One';
                if ('mediaSession' in navigator && typeof MediaMetadata !== 'undefined') {
                    navigator.mediaSession.metadata = new MediaMetadata({
                        title: 'Track Alpha',
                        artist: 'Artist One',
                        album: 'Gym'
                    });
                }
                audioPlayer.currentTime = 42.5;
                window.stopPlaybackOnNetworkFailure(true, false);
                out.req1TitleAfterStop = document.getElementById('current-title').textContent;
                out.req1ChannelAfterStop = document.getElementById('current-channel').textContent;
                out.req1TitleColor = document.getElementById('current-title').style.color;
                out.req1MediaSessionTitle = (navigator.mediaSession && navigator.mediaSession.metadata)
                    ? navigator.mediaSession.metadata.title : null;
                out.req1ToastText = document.getElementById('download-toast-text').textContent;
                out.req1ToastVisible = (document.getElementById('download-toast').style.display === 'flex');

                window.stopPlaybackOnNetworkFailure(true, true);
                out.req1ExplicitToastText = document.getElementById('download-toast-text').textContent;
                out.req1SeekPreservedOnStop = audioPlayer.currentTime;

                // --- REQUIREMENT 2 & 4: Mid-stream abrupt disconnect preserves position & resumes via HTTP Range ---
                const partialUrl = `${window.location.origin}/audio/partial_stream.webm`;
                let switchTrackCalls = 0;
                let clearSourceBufferCalls = 0;
                const origSwitchTrack = audioPlayer.switchTrack.bind(audioPlayer);
                audioPlayer.switchTrack = function() {
                    switchTrackCalls++;
                    return origSwitchTrack.apply(this, arguments);
                };
                const origClearSb = audioPlayer._clearSourceBuffer.bind(audioPlayer);
                audioPlayer._clearSourceBuffer = function() {
                    clearSourceBufferCalls++;
                    return origClearSb.apply(this, arguments);
                };

                await origSwitchTrack(partialUrl, false, 180, null);
                for (let w = 0; w < 40; w++) {
                    if (audioPlayer._sourceBuffer && audioPlayer._sourceBuffer._appendedBytes >= 65536) break;
                    await new Promise(r => setTimeout(r, 25));
                }

                // Active playback at 48.2s when abrupt mid-stream disconnect strikes
                audioPlayer.currentTime = 48.2;
                audioPlayer.lastKnownTime = 48.2;
                window.__mockOnline = false;
                window.dispatchEvent(new Event('offline'));
                await fetch('/__trigger_drop', { method: 'POST' });

                const mediaCache = await caches.open('yt-player-media');
                let midDisconnectCached = null;
                let midDisconnectBytes = 0;
                for (let w = 0; w < 40; w++) {
                    midDisconnectCached = await mediaCache.match(partialUrl, { ignoreSearch: true });
                    midDisconnectBytes = midDisconnectCached ? (await midDisconnectCached.clone().arrayBuffer()).byteLength : 0;
                    if (midDisconnectBytes >= 65536) break;
                    await new Promise(r => setTimeout(r, 50));
                }

                out.req2TimeWhileOffline = audioPlayer.currentTime;
                out.req4MidDisconnectBytes = midDisconnectBytes;
                out.req4MidPartialHeader = midDisconnectCached ? midDisconnectCached.headers.get('X-Partial-Cached') : null;

                const switchBeforeReconnect = switchTrackCalls;
                const clearBeforeReconnect = clearSourceBufferCalls;

                // Reconnect! Continues via Range: bytes=65536- without resetting playhead or clearing SourceBuffer
                await fetch('/__enable_recovery', { method: 'POST' });
                window.__mockOnline = true;
                window.dispatchEvent(new Event('online'));

                for (let i = 0; i < 60; i++) {
                    const m = await mediaCache.match(partialUrl, { ignoreSearch: true });
                    if (m && m.headers.get('X-Partial-Cached') === 'false') break;
                    await new Promise(r => setTimeout(r, 100));
                }
                const afterReconnectCached = await mediaCache.match(partialUrl, { ignoreSearch: true });
                const afterReconnectBytes = afterReconnectCached ? (await afterReconnectCached.clone().arrayBuffer()).byteLength : 0;

                out.req2TimeAfterReconnect = audioPlayer.currentTime;
                out.req2SwitchCallsOnReconnect = switchTrackCalls - switchBeforeReconnect;
                out.req2ClearSbCallsOnReconnect = clearSourceBufferCalls - clearBeforeReconnect;
                out.req4FinalBytes = afterReconnectBytes;
                out.req4FinalPartialHeader = afterReconnectCached ? afterReconnectCached.headers.get('X-Partial-Cached') : null;

                // --- REQUIREMENT 3: Permit Next/Prev offline for cached tracks; cache miss shows Track not available offline ---
                await mediaCache.put(`${window.location.origin}/audio/track_one.webm`, new Response(new Uint8Array(8192), {
                    status: 200,
                    headers: { 'Content-Type': 'audio/webm', 'Content-Length': '8192', 'X-Partial-Cached': 'false' }
                }));
                await mediaCache.put(`${window.location.origin}/audio/track_two.webm?bypass=true`, new Response(new Uint8Array(8192), {
                    status: 200,
                    headers: { 'Content-Type': 'audio/webm', 'Content-Length': '8192', 'X-Partial-Cached': 'false' }
                }));

                playlistSelect.value = 'Gym';
                window.__mockOnline = false;
                let offlineStops = 0;
                const origStop = window.stopPlaybackOnNetworkFailure;
                window.stopPlaybackOnNetworkFailure = function() {
                    offlineStops++;
                    return origStop.apply(this, arguments);
                };

                playFromPlaylist('Gym', 0, false);
                await new Promise(r => setTimeout(r, 150));

                out.req3HelpersRemoved = (typeof window.findNextPlayableOfflineIndex === 'undefined' && typeof window.findNextPlayableOfflineIndexAsync === 'undefined');

                // Clicking Next offline must advance cleanly to cached Track Beta and play without stopping
                document.getElementById('btn-next').click();
                for (let i = 0; i < 40; i++) {
                    if (document.getElementById('current-title').textContent === 'Track Beta') break;
                    await new Promise(r => setTimeout(r, 50));
                }
                out.req3TitleAfterOfflineNext = document.getElementById('current-title').textContent;
                out.req3OfflineStopsAfterCachedNext = offlineStops;

                // Clicking Prev offline must navigate back cleanly to cached Track Alpha
                document.getElementById('btn-prev').click();
                for (let i = 0; i < 40; i++) {
                    if (document.getElementById('current-title').textContent === 'Track Alpha') break;
                    await new Promise(r => setTimeout(r, 50));
                }
                out.req3TitleAfterOfflinePrev = document.getElementById('current-title').textContent;
                out.req3OfflineStopsAfterCachedPrev = offlineStops;

                // Advance via Next onto cached Track Beta, then Next onto uncached Track Gamma -> stops with Track not available offline
                document.getElementById('btn-next').click();
                for (let i = 0; i < 40; i++) {
                    if (document.getElementById('current-title').textContent === 'Track Beta') break;
                    await new Promise(r => setTimeout(r, 50));
                }
                document.getElementById('btn-next').click();
                for (let i = 0; i < 60; i++) {
                    if (
                        document.getElementById('current-title').textContent === 'Track Gamma'
                        && document.getElementById('download-toast-text').textContent === 'Track not available offline'
                        && audioPlayer._needsInitialBuffer
                    ) break;
                    await new Promise(r => setTimeout(r, 50));
                }
                out.req3TitleAfterUncachedNext = document.getElementById('current-title').textContent;
                out.req3PausedAfterUncached = Boolean(window.wasPausedByUser && audioPlayer._needsInitialBuffer);
                out.req3ToastWhenNoMoreCached = document.getElementById('download-toast-text').textContent;
                out.req3ToastVisibleAfterUncached = (document.getElementById('download-toast').style.display === 'flex');

                // --- REQUIREMENT 5A: Reconnect on failed offline track click/next starts initial buffer AND resumes ---
                let req5aPlayCalls = 0;
                const origActivePlayA = activeEl ? activeEl.play : null;
                if (activeEl) {
                    activeEl.play = function() {
                        req5aPlayCalls++;
                        return origActivePlayA.apply(this, arguments);
                    };
                }
                window.__mockOnline = true;
                window.dispatchEvent(new Event('online'));
                const trackThreeUrl = `${window.location.origin}/audio/track_three.webm`;
                for (let i = 0; i < 60; i++) {
                    const m3 = await mediaCache.match(trackThreeUrl, { ignoreSearch: true });
                    if (m3 && m3.headers.get('X-Partial-Cached') === 'false' && req5aPlayCalls > 0) break;
                    await new Promise(r => setTimeout(r, 50));
                }
                if (activeEl && origActivePlayA) activeEl.play = origActivePlayA;
                const t3Cached = await mediaCache.match(trackThreeUrl, { ignoreSearch: true });
                out.req5aAutoBufferedBytes = t3Cached ? (await t3Cached.clone().arrayBuffer()).byteLength : 0;
                out.req5aPartialHeader = t3Cached ? t3Cached.headers.get('X-Partial-Cached') : null;
                out.req5aAutoResumed = Boolean(!window.wasPausedByUser && !audioPlayer._preventAutoplay);
                out.req5aPlayCalls = req5aPlayCalls;

                // --- REQUIREMENT 5B: Cold-start offline restoreLastPlayedTrack rehydrates initial buffer & auto-resumes on online ---
                const coldStartUrl = `${window.location.origin}/audio/cold_start.webm`;
                await mediaCache.delete(coldStartUrl, { ignoreSearch: true }).catch(() => {});
                window.__mockOnline = false;
                document.getElementById('download-toast-text').textContent = '';
                document.getElementById('download-toast').style.display = 'none';
                restoreLastPlayedTrack({
                    playlist: 'Gym',
                    originalIndex: 3,
                    queueIndex: 3,
                    trackId: 'trackOffline04',
                    trackSnapshot: allDatabases['Gym'][3],
                    shuffleMode: 0,
                    repeatMode: 0
                });
                for (let i = 0; i < 60; i++) {
                    if (audioPlayer._needsInitialBuffer && !audioPlayer.switching) break;
                    await new Promise(r => setTimeout(r, 50));
                }
                out.req5bColdStartTitle = document.getElementById('current-title').textContent;
                out.req5bColdStartNeedsInitBuf = Boolean(audioPlayer._needsInitialBuffer);
                out.req5bColdStartWasPaused = Boolean(window.wasPausedByUser);
                out.req5bSilentBootToast = document.getElementById('download-toast-text').textContent;

                // Reconnect without clicking Play: cold-start rehydration must trigger buffering AND auto-resume song
                let req5bPlayCalls = 0;
                const origActivePlay = activeEl ? activeEl.play : null;
                if (activeEl) {
                    activeEl.play = function() {
                        req5bPlayCalls++;
                        return origActivePlay.apply(this, arguments);
                    };
                }
                window.__mockOnline = true;
                window.dispatchEvent(new Event('online'));
                for (let i = 0; i < 60; i++) {
                    const m4 = await mediaCache.match(coldStartUrl, { ignoreSearch: true });
                    if (m4 && m4.headers.get('X-Partial-Cached') === 'false' && req5bPlayCalls > 0) break;
                    await new Promise(r => setTimeout(r, 50));
                }
                if (activeEl && origActivePlay) activeEl.play = origActivePlay;
                const t4Cached = await mediaCache.match(coldStartUrl, { ignoreSearch: true });
                out.req5bAutoBufferedBytes = t4Cached ? (await t4Cached.clone().arrayBuffer()).byteLength : 0;
                out.req5bPartialHeader = t4Cached ? t4Cached.headers.get('X-Partial-Cached') : null;
                out.req5bAutoResumed = Boolean(!window.wasPausedByUser && !audioPlayer._preventAutoplay);
                out.req5bPlayCalls = req5bPlayCalls;

                // --- REQUIREMENT 5C: Explicit user Pause before reconnect keeps playback paused while buffering ---
                await mediaCache.delete(trackThreeUrl, { ignoreSearch: true }).catch(() => {});
                window.__mockOnline = false;
                await playTrackSelection('Gym', 2, false);
                for (let i = 0; i < 60; i++) {
                    if (audioPlayer._needsInitialBuffer && !audioPlayer.switching) break;
                    await new Promise(r => setTimeout(r, 50));
                }
                // Simulate explicit user pause via Play/Pause button while playing flag temporarily false
                window.wasPausedByUser = false;
                Object.defineProperty(activeEl, 'paused', { configurable: true, get: () => false });
                document.getElementById('btn-play-pause').click();
                let req5cPlayCalls = 0;
                const origActivePlayC = activeEl ? activeEl.play : null;
                if (activeEl) {
                    activeEl.play = function() {
                        req5cPlayCalls++;
                        return origActivePlayC.apply(this, arguments);
                    };
                }
                window.__mockOnline = true;
                window.dispatchEvent(new Event('online'));
                for (let i = 0; i < 60; i++) {
                    const m3c = await mediaCache.match(trackThreeUrl, { ignoreSearch: true });
                    if (m3c && m3c.headers.get('X-Partial-Cached') === 'false') break;
                    await new Promise(r => setTimeout(r, 50));
                }
                if (activeEl && origActivePlayC) activeEl.play = origActivePlayC;
                const t3cCached = await mediaCache.match(trackThreeUrl, { ignoreSearch: true });
                out.req5cAutoBufferedBytes = t3cCached ? (await t3cCached.clone().arrayBuffer()).byteLength : 0;
                out.req5cStayedPaused = Boolean(window.wasPausedByUser && audioPlayer._preventAutoplay);
                out.req5cPlayCalls = req5cPlayCalls;
            } catch (e) {
                out.errors.push(String(e && e.stack ? e.stack : e));
            }
            const payload = JSON.stringify(out);
            await fetch('/__done', { method: 'POST', body: payload });
        };
        window.addEventListener('load', () => setTimeout(window.__runOfflineResilienceTests, 350));
        </script>
        </body>
        """
        test_html = test_html.replace("</body>", harness_script)

        class ReusableTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        server = ReusableTCPServer(("127.0.0.1", 0), ResilienceHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}/test.html"
            test_html = test_html.replace("__API_GATEWAY_URL__", f"http://127.0.0.1:{server.server_address[1]}")
            with tempfile.TemporaryDirectory() as udir:
                proc = None
                try:
                    proc = subprocess.Popen(
                        [
                            BROWSER_PATH,
                            "--headless=new",
                            "--disable-gpu",
                            "--no-sandbox",
                            "--window-size=412,915",
                            f"--user-data-dir={udir}",
                            url,
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    finished = done_event.wait(timeout=30.0)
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

        self.assertTrue(finished, "Timed out waiting for offline resilience test harness /__done")
        res = json.loads(result_holder["json"])
        self.assertEqual(res.get("errors"), [], f"Runtime integration errors: {res}")

        # Verify Requirement 1: Metadata never mutated with offline text; bottom toast conveys status
        self.assertEqual(res["req1TitleAfterStop"], "Track Alpha", res)
        self.assertEqual(res["req1ChannelAfterStop"], "Artist One", res)
        self.assertEqual(res["req1MediaSessionTitle"], "Track Alpha", res)
        self.assertNotIn("255, 77, 77", str(res["req1TitleColor"]), res)
        self.assertEqual(res["req1ToastText"], "Track not available offline", res)
        self.assertTrue(res["req1ToastVisible"], res)
        self.assertEqual(res["req1ExplicitToastText"], "Track not available offline", res)
        self.assertEqual(res["req1SeekPreservedOnStop"], 42.5, res)

        # Verify Requirement 2: Disconnect / reconnect preserves currentTime and does NOT reinit player
        self.assertGreaterEqual(res["req2TimeWhileOffline"], 48.0, res)
        self.assertLess(res["req2TimeWhileOffline"], 55.0, res)
        self.assertGreaterEqual(res["req2TimeAfterReconnect"], 48.0, res)
        self.assertLess(res["req2TimeAfterReconnect"], 55.0, res)
        self.assertEqual(res["req2SwitchCallsOnReconnect"], 0, res)
        self.assertEqual(res["req2ClearSbCallsOnReconnect"], 0, res)

        # Verify Requirement 3: Next/Prev permitted offline for cached tracks; uncached target stops with Track not available offline
        self.assertTrue(res["req3HelpersRemoved"], res)
        self.assertEqual(res["req3TitleAfterOfflineNext"], "Track Beta", res)
        self.assertEqual(res["req3OfflineStopsAfterCachedNext"], 0, res)
        self.assertEqual(res["req3TitleAfterOfflinePrev"], "Track Alpha", res)
        self.assertEqual(res["req3OfflineStopsAfterCachedPrev"], 0, res)
        self.assertEqual(res["req3TitleAfterUncachedNext"], "Track Gamma", res)
        self.assertTrue(res["req3PausedAfterUncached"], res)
        self.assertEqual(res["req3ToastWhenNoMoreCached"], "Track not available offline", res)
        self.assertTrue(res["req3ToastVisibleAfterUncached"], res)

        # Verify Requirement 5: Reconnect triggers initial buffering + auto-resume on offline/cold-start, stays paused on manual pause
        self.assertEqual(res["req5aAutoBufferedBytes"], total_audio_bytes, res)
        self.assertEqual(res["req5aPartialHeader"], "false", res)
        self.assertTrue(res["req5aAutoResumed"], res)
        self.assertGreaterEqual(res["req5aPlayCalls"], 1, res)
        self.assertEqual(res["req5bColdStartTitle"], "Track Delta ColdStart", res)
        self.assertTrue(res["req5bColdStartNeedsInitBuf"], res)
        self.assertTrue(res["req5bColdStartWasPaused"], res)
        self.assertEqual(res["req5bSilentBootToast"], "", res)
        self.assertEqual(res["req5bAutoBufferedBytes"], total_audio_bytes, res)
        self.assertEqual(res["req5bPartialHeader"], "false", res)
        self.assertTrue(res["req5bAutoResumed"], res)
        self.assertGreaterEqual(res["req5bPlayCalls"], 1, res)
        self.assertEqual(res["req5cAutoBufferedBytes"], total_audio_bytes, res)
        self.assertTrue(res["req5cStayedPaused"], res)
        self.assertEqual(res["req5cPlayCalls"], 0, res)

        # Verify Requirement 4: Abrupt disconnect preserves partial cache and reconnects via HTTP Range
        self.assertEqual(res["req4MidDisconnectBytes"], chunk_first_limit, res)
        self.assertEqual(res["req4MidPartialHeader"], "true", res)
        self.assertEqual(res["req4FinalBytes"], total_audio_bytes, res)
        self.assertEqual(res["req4FinalPartialHeader"], "false", res)

        partial_reqs = [r for r in state["audio_requests"] if "partial_stream.webm" in r["path"]]
        self.assertGreaterEqual(len(partial_reqs), 2, partial_reqs)
        self.assertEqual(partial_reqs[0]["range"], "", partial_reqs)
        range_reqs = [r for r in partial_reqs if r["range"].startswith(f"bytes={chunk_first_limit}-")]
        self.assertGreaterEqual(
            len(range_reqs),
            1,
            f"Expected at least one Range resume from {chunk_first_limit}, got {partial_reqs}",
        )

    def test_offline_sticky_fault_static_contracts(self):
        self.assertIn("if (!this._isDirectAudio && !this._streamDone)", self.dom_content)
        self.assertIn("(!this._mseEnabled && !this._resolveMseReady)", self.dom_content)
        self.assertIn("cache.match(url).then(r => r || cache.match(url, { ignoreSearch: true }))", self.dom_content)
        self.assertIn("if (e && e.name === 'InvalidStateError')", self.dom_content)
        self.assertIn("recoveredOnFreshMse", self.dom_content)
        self.assertIn("this._streamDone = true;", self.dom_content)
        self.assertIn("window._offlineFailureUiActive = true;", self.main_content)
        direct_branch = self.dom_content.split("            } else {\n                this._isDirectAudio = true;", 1)[1].split("if (this._streamAbortController)", 1)[0]
        self.assertNotIn("_clearSourceBuffer", direct_branch)
        self.assertIn("this._sourceBuffer = null;", direct_branch)
        self.assertIn("this._mediaSource = null;", direct_branch)

    def test_playwright_direct_audio_and_mobile_mse_recovery(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright not installed")

        android_ua = (
            "Mozilla/5.0 (Linux; Android 15; 2311DRK48I) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Mobile Safari/537.36"
        )

        class Audio503Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=str(YOUTUBE_DIR), **kwargs)

            def do_GET(self):
                if self.path.startswith("/audio/"):
                    self.send_response(503)
                    self.end_headers()
                    return
                return super().do_GET()

            def log_message(self, format, *args):
                pass

        with socketserver.TCPServer(("127.0.0.1", 0), Audio503Handler) as httpd:
            port = httpd.server_address[1]
            srv = threading.Thread(target=httpd.serve_forever, daemon=True)
            srv.start()
            try:
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True, args=["--autoplay-policy=no-user-gesture-required"])
                    ctx = browser.new_context(
                        viewport={"width": 390, "height": 844},
                        has_touch=True,
                        is_mobile=True,
                        user_agent=android_ua,
                    )
                    page = ctx.new_page()
                    pageerrors = []
                    page.on("pageerror", lambda e: pageerrors.append(str(e)))
                    page.route(
                        "**/*",
                        lambda route: (
                            route.continue_()
                            if route.request.url.startswith(f"http://127.0.0.1:{port}/")
                            else route.abort("failed")
                        ),
                    )
                    page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="domcontentloaded")
                    page.wait_for_timeout(400)
                    result = page.evaluate("""async () => {
                        const htmlSb = getComputedStyle(document.documentElement).scrollbarWidth;
                        const bodySb = getComputedStyle(document.body).scrollbarWidth;

                        const actx = new AudioContext();
                        const osc = actx.createOscillator();
                        const dest = actx.createMediaStreamDestination();
                        osc.frequency.value = 440;
                        osc.connect(dest);
                        const rec = new MediaRecorder(dest.stream, { mimeType: 'audio/webm;codecs=opus' });
                        const chunks = [];
                        rec.ondataavailable = e => { if (e.data && e.data.size) chunks.push(e.data); };
                        osc.start(); rec.start();
                        await new Promise(r => setTimeout(r, 1200));
                        const webmBlob = await new Promise(res => {
                            rec.onstop = () => res(new Blob(chunks, { type: 'audio/webm; codecs=opus' }));
                            rec.stop();
                        });
                        osc.stop();
                        await actx.close();
                        const webmBuf = await webmBlob.arrayBuffer();

                        const mc = await caches.open('yt-player-media');
                        await mc.put(location.origin + '/audio/cached_b.webm', new Response(webmBuf.slice(0), {
                            status: 200,
                            headers: {
                                'Content-Type': 'audio/webm',
                                'Content-Length': String(webmBuf.byteLength),
                                'X-Partial-Cached': 'false',
                            }
                        }));

                        Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => false });
                        const origFetch = window.fetch.bind(window);
                        window.fetch = function(input) {
                            const u = typeof input === 'string' ? input : (input && input.url || '');
                            if (u.includes('/audio/')) return Promise.reject(new TypeError('Failed to fetch'));
                            return origFetch.apply(window, arguments);
                        };

                        let switchCalls = 0;
                        const origSwitch = audioPlayer.switchTrack.bind(audioPlayer);
                        audioPlayer.switchTrack = function(...args) {
                            switchCalls++;
                            return origSwitch(...args);
                        };

                        // 1. Offline uncached .webm -> offline uncached .opus must not loop or throw detached SourceBuffer errors
                        window.wasPausedByUser = false;
                        await audioPlayer.switchTrack(location.origin + '/audio/uncached_a.webm', false, 200);
                        await new Promise(r => setTimeout(r, 200));
                        switchCalls = 0;
                        window.wasPausedByUser = false;
                        await audioPlayer.switchTrack(location.origin + '/audio/uncached_a.opus', false, 200);
                        await new Promise(r => setTimeout(r, 350));
                        const opusSwitchCalls = switchCalls;

                        // 2. Switching from .opus offline back to cached .webm with simulated dirty-SourceBuffer append throw once
                        const errs = [];
                        audioPlayer.addEventListener('error', () => errs.push(audioPlayer._currentUrl));
                        const origAppend = audioPlayer._appendToSourceBuffer.bind(audioPlayer);
                        let throwOnce = true;
                        audioPlayer._appendToSourceBuffer = async function(...args) {
                            if (throwOnce) {
                                throwOnce = false;
                                throw new DOMException('Dirty SourceBuffer sim', 'InvalidStateError');
                            }
                            return origAppend(...args);
                        };
                        window.wasPausedByUser = false;
                        await audioPlayer.switchTrack(location.origin + '/audio/cached_b.webm', false, 1);
                        await new Promise(r => setTimeout(r, 400));

                        // 3. Detached SourceBuffer guard on _clearSourceBuffer returns false without throwing
                        const fakeDetachedSb = {
                            updating: false,
                            abort() {},
                            get buffered() { throw new DOMException('removed', 'InvalidStateError'); }
                        };
                        audioPlayer._sourceBuffer = fakeDetachedSb;
                        audioPlayer._mediaSource = { readyState: 'open' };
                        const detachedClearResult = await audioPlayer._clearSourceBuffer();

                        return {
                            isMobileDevice,
                            htmlSb,
                            bodySb,
                            opusSwitchCalls,
                            errs,
                            wp: window.wasPausedByUser,
                            streamDone: audioPlayer._streamDone,
                            direct: audioPlayer._isDirectAudio,
                            mseEn: audioPlayer._mseEnabled,
                            detachedClearResult,
                        };
                    }""")
                    ctx.close()
                    browser.close()
            finally:
                httpd.shutdown()

        detached_errors = [e for e in pageerrors if "SourceBuffer has been removed" in e]
        self.assertEqual(detached_errors, [], detached_errors)
        self.assertTrue(result["isMobileDevice"], result)
        self.assertEqual(result["htmlSb"], "none", result)
        self.assertEqual(result["bodySb"], "none", result)
        self.assertEqual(result["opusSwitchCalls"], 1, result)
        self.assertEqual(result["errs"], [], result)
        self.assertFalse(result["wp"], result)
        self.assertTrue(result["streamDone"], result)
        self.assertFalse(result["direct"], result)
        self.assertTrue(result["mseEn"], result)
        self.assertFalse(result["detachedClearResult"], result)

    def test_network_path_catch_total_bytes_appended_in_scope(self):
        """Throwing inside network-path try must not raise ReferenceError on totalBytesAppended in catch."""
        self.assertIn(
            "let totalBytesAppended = cachedPartialBytes;\n                try {",
            self.dom_content,
        )
        class_match = re.search(
            r"(class DualAudioPingPong extends EventTarget \{[\s\S]*?\n    \})\n\s*const audioPlayer",
            self.dom_content,
        )
        self.assertIsNotNone(class_match, "Could not extract DualAudioPingPong")
        class_src = class_match.group(1)

        node_script = f"""
const vm = require('vm');
class FakeEvent {{
  constructor(type) {{ this.type = type; }}
}}
class FakeTarget {{
  constructor() {{ this._listeners = new Map(); }}
  addEventListener(t, fn) {{
    if (!this._listeners.has(t)) this._listeners.set(t, []);
    this._listeners.get(t).push(fn);
  }}
  removeEventListener(t, fn) {{
    const arr = this._listeners.get(t);
    if (!arr) return;
    const i = arr.indexOf(fn);
    if (i >= 0) arr.splice(i, 1);
  }}
  dispatchEvent(ev) {{
    const arr = (this._listeners.get(ev.type) || []).slice();
    for (const fn of arr) fn.call(this, ev);
  }}
}}
class FakeMediaSource {{
  static isTypeSupported() {{ return true; }}
}}

async function runCase(isMobile) {{
  let errors = 0;
  const activeEl = new FakeTarget();
  activeEl.paused = true;
  activeEl.currentTime = 0;
  activeEl.duration = NaN;
  activeEl.volume = 1;
  activeEl.muted = false;
  activeEl.playbackRate = 1;
  activeEl.readyState = 0;
  activeEl.src = 'blob:permanent-mse';
  activeEl.buffered = {{ length: 0, start: () => 0, end: () => 0 }};
  activeEl.pause = () => {{ activeEl.paused = true; }};
  activeEl.play = () => {{ activeEl.paused = false; return Promise.resolve(); }};
  activeEl.load = () => {{}};

  const sandbox = {{
    EventTarget: FakeTarget,
    Event: FakeEvent,
    AbortController,
    URL,
    Uint8Array,
    console: {{ warn() {{}}, error() {{}}, log() {{}} }},
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    isMobileDevice: isMobile,
    hasMediaSession: true,
    MediaSource: FakeMediaSource,
    navigator: {{ onLine: true, mediaSession: {{ playbackState: 'none', setPositionState() {{}} }} }},
    caches: null,
    fetch: () => Promise.resolve({{
      ok: true,
      status: 200,
      headers: {{ get: () => null }},
      body: {{
        getReader: () => ({{
          read: () => Promise.resolve({{ value: undefined, done: true }}),
          cancel: () => Promise.resolve(),
        }}),
      }},
    }}),
    window: {{
      MediaSource: FakeMediaSource,
      wasPausedByUser: false,
      _wasExternallyInterrupted: false,
      isBtDisconnected: false,
      isCallActive: false,
      playbackMode: 'mode1',
      addEventListener() {{}},
      removeEventListener() {{}},
    }},
    document: {{
      hidden: false,
      getElementById: (id) => id === 'audio-player-1' ? activeEl : null,
      addEventListener() {{}},
    }},
  }};
  sandbox.window.navigator = sandbox.navigator;
  vm.createContext(sandbox);
  vm.runInContext({json.dumps(class_src)} + '; globalThis.DualAudioPingPong = DualAudioPingPong;', sandbox);

  const player = new sandbox.DualAudioPingPong();
  player._mseEnabled = true;
  player._mseInitialized = true;
  player._isDirectAudio = false;
  player._mediaSourceUrl = 'blob:permanent-mse';
  player._mediaSource = {{ readyState: 'open', duration: 180, endOfStream() {{}} }};
  player._sourceBuffer = {{
    updating: false,
    buffered: {{ length: 0, start: () => 0, end: () => 0 }},
    addEventListener() {{}},
    removeEventListener() {{}},
    abort() {{}},
    remove() {{}},
    appendBuffer() {{}},
  }};
  player._mseReady = Promise.resolve();
  player.addEventListener('error', () => {{ errors++; }});

  await player.switchTrack('https://example.invalid/empty.webm', false, 180, null, false);
  return {{
    errors,
    switching: player.switching,
    playPending: player._playPending,
    needsInitialBuffer: player._needsInitialBuffer,
    isDirectAudio: player._isDirectAudio,
    activeSrc: activeEl.src,
  }};
}}

(async () => {{
  const mobile = await runCase(true);
  const desktop = await runCase(false);
  console.log(JSON.stringify({{ mobile, desktop }}));
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = subprocess.run(
            ["node"],
            input=node_script,
            capture_output=True,
            text=True,
            timeout=15,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}")
        data = json.loads(proc.stdout.strip())

        self.assertEqual(data["mobile"]["errors"], 1)
        self.assertFalse(data["mobile"]["switching"])
        self.assertFalse(data["mobile"]["playPending"])
        self.assertTrue(data["mobile"]["needsInitialBuffer"])
        self.assertFalse(data["mobile"]["isDirectAudio"])
        self.assertEqual(data["mobile"]["activeSrc"], "blob:permanent-mse")

        self.assertEqual(data["desktop"]["errors"], 0)
        self.assertFalse(data["desktop"]["switching"])
        self.assertTrue(data["desktop"]["isDirectAudio"])
        self.assertEqual(data["desktop"]["activeSrc"], "https://example.invalid/empty.webm")


if __name__ == "__main__":
    unittest.main()
