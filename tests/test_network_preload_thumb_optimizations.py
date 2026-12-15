import http.server
import json
import os
import re
import shutil
import socketserver
import subprocess
import threading
import time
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


class TestNetworkPreloadThumbOptimizations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index_html = read_text(YOUTUBE_DIR / "index.html")
        cls.css_content = read_text(YOUTUBE_DIR / "css" / "style.css")
        cls.sw_content = read_text(YOUTUBE_DIR / "sw.js")
        cls.playback_content = read_text(YOUTUBE_DIR / "js" / "playback.js")
        cls.dom_content = read_text(YOUTUBE_DIR / "js" / "dom.js")
        cls.ui_content = read_text(YOUTUBE_DIR / "js" / "ui.js")
        cls.self_content = read_text(Path(__file__))

    def test_zero_emojis_and_unix_lf(self):
        emoji_pattern = re.compile(
            r"[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]",
            flags=re.UNICODE,
        )
        files = [
            YOUTUBE_DIR / "index.html",
            YOUTUBE_DIR / "css" / "style.css",
            YOUTUBE_DIR / "sw.js",
            YOUTUBE_DIR / "js" / "playback.js",
            YOUTUBE_DIR / "js" / "dom.js",
            YOUTUBE_DIR / "js" / "ui.js",
            Path(__file__),
        ]
        for p in files:
            raw = p.read_bytes()
            self.assertEqual(raw.count(b"\r\n"), 0, f"Found CRLF in {p}")
            text = raw.decode("utf-8")
            self.assertEqual(emoji_pattern.findall(text), [], f"Found emojis in {p}")

    def test_font_preload_removed_and_lightweight_woff2_bundled(self):
        old_font = YOUTUBE_DIR / "assets" / "fonts" / "GoogleSansFlex-Latin.woff2"
        new_font = YOUTUBE_DIR / "assets" / "fonts" / "PlusJakartaSans-Latin.woff2"
        self.assertFalse(old_font.exists(), "Old 51KB GoogleSansFlex-Latin.woff2 should be removed")
        self.assertTrue(new_font.exists(), "PlusJakartaSans-Latin.woff2 must exist")
        font_bytes = new_font.read_bytes()
        self.assertEqual(font_bytes[:4], b"wOF2", "Bundled font must be valid WOFF2")
        self.assertLess(len(font_bytes), 16384, f"Font should be <16KB, got {len(font_bytes)} bytes")

        self.assertIsNone(
            re.search(r'<link[^>]+rel=["\']preload["\'][^>]+as=["\']font["\']', self.index_html, re.IGNORECASE),
            "index.html must not eagerly preload font ahead of JSON/audio",
        )
        self.assertIn("PlusJakartaSans-Latin.woff2", self.css_content)
        self.assertIn("font-display: swap;", self.css_content)
        self.assertIn("./assets/fonts/PlusJakartaSans-Latin.woff2", self.sw_content)

    def test_playback_streaming_preload_and_dom_flush_barrier(self):
        self.assertIn("window.awaitPreloadFlush", self.playback_content)
        self.assertIn("response.body.getReader()", self.playback_content)
        self.assertIn("preloadFlushPromises", self.playback_content)
        self.assertIn("enqueueCacheWrite", self.playback_content)
        self.assertRegex(
            self.dom_content,
            r"awaitPreloadFlush\s*\(\s*url\s*\)\s*:\s*Promise\.resolve\(\)\)\s*\.then\(\s*\(\)\s*=>\s*caches\.open\('yt-player-media'\)\s*\)\s*\.then\(\s*cache\s*=>\s*cache\.match\(url\)",
        )
        self.assertIn("cachedResponse.headers.get('X-Partial-Cached') !== 'true'", self.sw_content)
        self.assertIn("event.request.signal", self.sw_content)

    def test_purple_note_uses_data_uri_first_and_thumbs_use_abortable_fetch(self):
        self.assertRegex(
            self.ui_content,
            r"function\s+getPurpleNoteArtwork\s*\(\s*\)\s*\{\s*return\s+PURPLE_NOTE_PNG_DATA_URI\s*\|\|\s*getPurpleNoteAssetUrl\(\)\s*;",
        )
        self.assertRegex(
            self.ui_content,
            r"function\s+getPurpleNoteArtworkList\s*\(\s*\)\s*\{\s*const\s+list\s*=\s*\[\s*\{\s*src:\s*PURPLE_NOTE_PNG_DATA_URI",
        )
        self.assertIn("fetch(thumbUrl, { signal: ctrl.signal, priority: 'low', cache: 'no-store' })", self.ui_content)
        self.assertIn("fetchOpts = { cache: 'no-store' }", self.sw_content)
        self.assertIn("fetchOpts.signal = event.request.signal", self.sw_content)

    def test_headless_browser_preload_range_resume_purple_note_and_thumb_abort(self):
        if not BROWSER_PATH:
            self.skipTest("No Chromium/Edge executable available")

        # 300KB synthetic audio payload for deterministic mid-stream preload + Range 206 resume test
        audio_total = 300 * 1024
        audio_payload = (b"\x1a\x45\xdf\xa3" + bytes((i % 251 for i in range(audio_total - 4))))
        recorded_requests = []
        req_lock = threading.Lock()
        preload_chunks_sent_event = threading.Event()
        thumb_aborted_event = threading.Event()
        preload_aborted_event = threading.Event()
        done_event = threading.Event()
        suite_result = {}

        class TestHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                clean_path = self.path.split("?")[0]
                if clean_path == "/__done":
                    length = int(self.headers.get("Content-Length") or "0")
                    body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                    suite_result["json"] = body
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", "2")
                    self.end_headers()
                    self.wfile.write(b"ok")
                    done_event.set()
                    return
                self.send_response(404)
                self.end_headers()

            def do_GET(self):
                clean_path = self.path.split("?")[0]
                with req_lock:
                    recorded_requests.append({
                        "path": self.path,
                        "range": self.headers.get("Range"),
                    })

                if clean_path in ("/", "/test-harness.html"):
                    html_src = read_text(YOUTUBE_DIR / "index.html")
                    html_src = html_src.replace("__API_GATEWAY_URL__", f"http://127.0.0.1:{self.server.server_address[1]}")
                    harness_script = """
<script>
window.__runSuite = async function() {
  const out = {};
  const mark = (s) => { document.body.dataset.optStep = s; out.lastStep = s; };
  try {
    mark('init-wait');
    for (let i = 0; i < 40; i++) {
      if (typeof window.triggerPreloads === 'function' && typeof window.requestThumbLoad === 'function' && typeof window.getPurpleNoteArtworkList === 'function') break;
      await new Promise(r => setTimeout(r, 25));
    }

    // 0. Check no eager font preload link exists in DOM
    mark('step0-font');
    out.preloadFontLinks = document.querySelectorAll('link[rel="preload"][as="font"]').length;

    // 1. Purple Note artwork must use inline data: URI without triggering HTTP fetch
    mark('step1-purple');
    window.thumbsDisabled = true;
    out.purpleSingle = window.getPurpleNoteArtwork();
    out.purpleList = window.getPurpleNoteArtworkList();
    if (typeof window.publishTrackMetadata === 'function') {
      window.publishTrackMetadata(window.__optState.getDb()['Driving'][1], '', 1);
    } else if (navigator.mediaSession) {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: 'Next Track',
        artist: 'Chan 2',
        artwork: window.getPurpleNoteArtworkList()
      });
    }
    out.mediaArtSrc = (navigator.mediaSession && navigator.mediaSession.metadata && navigator.mediaSession.metadata.artwork && navigator.mediaSession.metadata.artwork[0])
      ? navigator.mediaSession.metadata.artwork[0].src
      : '';

    // 2. Clean thumbnail abortable fetch + cancel via stripActiveThumbnailRequests
    mark('step2-thumb');
    window.thumbsDisabled = false;
    const thumbUrl = window.location.origin + '/Driving/thumbnails/slowthumb.webp?v=123';
    window.requestThumbLoad(thumbUrl, 'ht4O8iJTeTU');
    out.inFlightAfterStart = window.inFlightThumbUrls.size;
    out.abortCtrlsAfterStart = window.activeThumbAbortControllers.size;
    await fetch('/__wait_thumb_started');
    window.thumbsDisabled = true;
    window.stripActiveThumbnailRequests();
    await fetch('/__release_thumb');
    out.inFlightAfterStrip = window.inFlightThumbUrls.size;
    out.abortCtrlsAfterStrip = window.activeThumbAbortControllers.size;
    const tCache = await caches.open('yt-player-thumbs');
    out.thumbCachedAfterAbort = !!(await tCache.match(thumbUrl, { ignoreSearch: true }));

    // 3. Real Streaming preload partial flush -> abort -> dom.js switchTrack awaitPreloadFlush + Range resume (NO byte 0 re-download)
    mark('step3-setup-queue');
    await caches.delete('yt-player-media');
    window.__optState.setupQueue();

    const audioUrl = window.__optState.getNextUrl();
    mark('step3-trigger-preload');
    window.triggerPreloads();
    mark('step3-wait-server-chunk');
    await fetch('/__wait_preload_chunk');
    // Allow ReadableStream chunks microtasks to enqueue into chunks array
    await new Promise(r => setTimeout(r, 40));

    mark('step3-switch-track');
    const ap = window.__optState.getAudioPlayer();
    const origSwitch = ap.switchTrack.bind(ap);
    ap._sourceBuffer = { buffered: { length: 0 }, updating: false, abort: () => {}, timestampOffset: 0 };
    ap._mediaSource = { readyState: 'open', endOfStream: () => {} };
    ap._ensureMediaSource = () => Promise.resolve();
    ap._clearSourceBuffer = () => Promise.resolve();
    ap._appendToSourceBuffer = () => Promise.resolve();

    if (window.preloadedFetches && window.preloadedFetches.has(audioUrl)) {
      window.preloadedFetches.get(audioUrl).abort();
      window.preloadedFetches.delete(audioUrl);
    }
    await fetch('/__release_preload');

    await origSwitch(audioUrl, true, 0, null, 180).catch(() => {});

    mark('step3-check-cache');
    await window.awaitPreloadFlush(audioUrl);
    const mCache = await caches.open('yt-player-media');
    const cachedMatch = await mCache.match(audioUrl);
    out.partialCachedFlag = cachedMatch ? cachedMatch.headers.get('X-Partial-Cached') : null;
    out.cachedPartialBytes = cachedMatch ? (await cachedMatch.arrayBuffer()).byteLength : 0;

    mark('step3-req-log');
    const reqLogResp = await fetch('/__req_log');
    out.serverRequests = await reqLogResp.json();
    mark('done');
  } catch (e) {
    out.error = String(e && e.stack ? e.stack : e);
  }
  try {
    await fetch('/__done', { method: 'POST', body: JSON.stringify(out) });
  } catch (e) {}
};
window.addEventListener('load', () => { setTimeout(() => window.__runSuite(), 100); });
</script>
</body>"""
                    html_src = html_src.replace("</body>", harness_script)
                    data = html_src.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

                if clean_path == "/__wait_thumb_started":
                    time.sleep(0.03)
                    body = b'{"ok":true}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if clean_path == "/__release_thumb":
                    thumb_aborted_event.set()
                    body = b'{"ok":true}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if clean_path == "/__release_preload":
                    preload_aborted_event.set()
                    body = b'{"ok":true}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if clean_path == "/__wait_preload_chunk":
                    preload_chunks_sent_event.wait(timeout=3.0)
                    body = json.dumps({"sent": preload_chunks_sent_event.is_set()}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if clean_path == "/__req_log":
                    with req_lock:
                        body = json.dumps([r for r in recorded_requests if "/music/" in r["path"] or "purple-note" in r["path"]]).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if clean_path == "/Driving/_Playlist_Database.json":
                    data = json.dumps([
                        ["TRACK001", "Track One", "Chan 1", "PT3M00S", "TRACK001.webm", "#2a93cb"],
                        ["ht4O8iJTeTU", "Next Track", "Chan 2", "PT3M00S", "ht4O8iJTeTU.webm", "#8c73ff"]
                    ]).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

                if clean_path.endswith("_Playlist_Database.json") or clean_path.endswith("playlists.json"):
                    data = (b'{"folders": ["Driving"]}' if clean_path.endswith("playlists.json") else b"[]")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

                if clean_path.startswith("/js/") or clean_path.startswith("/css/") or clean_path.startswith("/assets/") or clean_path == "/manifest.json":
                    target_file = YOUTUBE_DIR / clean_path.lstrip("/")
                    if target_file.is_file():
                        data = target_file.read_bytes()
                        if clean_path == "/js/utils.js":
                            text = data.decode("utf-8").replace("__API_GATEWAY_URL__", f"http://127.0.0.1:{self.server.server_address[1]}")
                            data = text.encode("utf-8")
                        elif clean_path == "/js/ui.js":
                            text = data.decode("utf-8").replace(
                                "window.stripActiveThumbnailRequests = stripActiveThumbnailRequests;",
                                "window.stripActiveThumbnailRequests = stripActiveThumbnailRequests;\n        window.requestThumbLoad = requestThumbLoad;\n        window.getPurpleNoteArtwork = getPurpleNoteArtwork;\n        window.getPurpleNoteArtworkList = getPurpleNoteArtworkList;",
                            )
                            data = text.encode("utf-8")
                        elif clean_path == "/js/playback.js":
                            text = data.decode("utf-8")
                            helper = (
                                "window.downloadSingleTrack = downloadSingleTrack;\n"
                                "    window.triggerPreloads = triggerPreloads;\n"
                                "    window.preloadedFetches = preloadedFetches;\n"
                                "    window.__optState = {\n"
                                "        getDb: () => allDatabases,\n"
                                "        getAudioPlayer: () => audioPlayer,\n"
                                "        getNextUrl: () => getAudioUrl(allDatabases['Driving'][1]),\n"
                                "        setupQueue: () => {\n"
                                "            allDatabases['Driving'] = [\n"
                                "                { id: 'TRACK001', title: 'Track One', channel: 'Chan 1', file_path: 'Driving/music/TRACK001.webm', duration: 'PT3M00S' },\n"
                                "                { id: 'ht4O8iJTeTU', title: 'Next Track', channel: 'Chan 2', file_path: 'Driving/music/ht4O8iJTeTU.webm', duration: 'PT3M00S' }\n"
                                "            ];\n"
                                "            if (typeof playlistSelect !== 'undefined' && playlistSelect) playlistSelect.value = 'Driving';\n"
                                "            globalActivePlaylist = 'Driving';\n"
                                "            queueBasePlaylist = 'Driving';\n"
                                "            globalActiveOriginalIndex = 0;\n"
                                "            playQueue = [0, 1];\n"
                                "            queueIndex = 0;\n"
                                "            shuffleMode = 0;\n"
                                "            repeatMode = 0;\n"
                                "            currentPlaylistData = allDatabases['Driving'];\n"
                                "        }\n"
                                "    };"
                            )
                            text = text.replace("window.downloadSingleTrack = downloadSingleTrack;", helper)
                            data = text.encode("utf-8")
                        ctype = (
                            "text/css" if clean_path.endswith(".css")
                            else "application/javascript" if clean_path.endswith(".js")
                            else "font/woff2" if clean_path.endswith(".woff2")
                            else "application/json" if clean_path.endswith(".json")
                            else "image/png"
                        )
                        self.send_response(200)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return

                if "slowthumb.webp" in self.path:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/webp")
                    self.send_header("Content-Length", "60000")
                    self.end_headers()
                    try:
                        # Drip partial header then wait until aborted/released
                        self.wfile.write(b"RIFF\x00\x00\x00\x00WEBP")
                        self.wfile.flush()
                        thumb_aborted_event.wait(timeout=1.5)
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                    return

                if "/music/ht4O8iJTeTU.webm" in self.path:
                    rng = self.headers.get("Range")
                    if rng and rng.startswith("bytes="):
                        m = re.match(r"bytes=(\d+)-(\d*)", rng)
                        start = int(m.group(1))
                        end = int(m.group(2)) if m.group(2) else audio_total - 1
                        sliced = audio_payload[start : end + 1]
                        self.send_response(206)
                        self.send_header("Content-Type", "audio/webm")
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("Content-Range", f"bytes {start}-{end}/{audio_total}")
                        self.send_header("Content-Length", str(len(sliced)))
                        self.end_headers()
                        self.wfile.write(sliced)
                        return

                    # Full 200 GET stream (simulates initial preload): push first 160KB quickly then wait until client aborts
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/webm")
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Length", str(audio_total))
                    self.end_headers()
                    try:
                        self.wfile.write(audio_payload[: 160 * 1024])
                        self.wfile.flush()
                        preload_chunks_sent_event.set()
                        preload_aborted_event.wait(timeout=2.0)
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                    return

                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

        class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        server = ThreadingHTTPServer(("127.0.0.1", 0), TestHandler)
        port = server.server_address[1]
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()

        import tempfile
        with tempfile.TemporaryDirectory() as user_data_dir:
            proc = None
            try:
                proc = subprocess.Popen(
                    [
                        BROWSER_PATH,
                        "--headless=new",
                        "--disable-gpu",
                        "--no-sandbox",
                        f"--user-data-dir={user_data_dir}",
                        f"http://127.0.0.1:{port}/test-harness.html",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                finished = done_event.wait(timeout=15.0)
            finally:
                if proc is not None and proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                server.shutdown()
                server.server_close()

        self.assertTrue(finished, "Headless browser integration harness timed out waiting for /__done")
        res = json.loads(suite_result["json"])
        self.assertIsNone(res.get("error"), f"Browser test error: {res.get('error')}")

        # 0. Zero font preload link
        self.assertEqual(res["preloadFontLinks"], 0, res)

        # 1. Purple Note inline data:image/png + zero purple-note HTTP requests
        self.assertTrue(res["purpleSingle"].startswith("data:image/png;base64,"))
        self.assertTrue(res["purpleList"][0]["src"].startswith("data:image/png;base64,"))
        self.assertTrue(res["mediaArtSrc"].startswith("data:image/png;base64,"))
        purple_reqs = [r for r in res["serverRequests"] if "purple-note" in r["path"]]
        self.assertEqual(purple_reqs, [], f"Expected zero purple-note.png HTTP requests, got {purple_reqs}")

        # 2. Clean thumbnail abort via AbortController + zero partial writes in yt-player-thumbs
        self.assertEqual(res["inFlightAfterStart"], 1)
        self.assertEqual(res["abortCtrlsAfterStart"], 1)
        self.assertEqual(res["inFlightAfterStrip"], 0)
        self.assertEqual(res["abortCtrlsAfterStrip"], 0)
        self.assertFalse(res["thumbCachedAfterAbort"])

        # 3. Preload streaming partial persistence + REAL dom.js switchTrack Range 206 resume (no byte 0 redownload)
        self.assertEqual(res["partialCachedFlag"], "true", res)
        self.assertGreaterEqual(res["cachedPartialBytes"], 65536, res)
        self.assertLess(res["cachedPartialBytes"], audio_total, res)

        music_reqs = [r for r in res["serverRequests"] if "/music/ht4O8iJTeTU.webm" in r["path"]]
        self.assertGreaterEqual(len(music_reqs), 2, f"Expected initial preload + Range bypass request, got {music_reqs}")
        self.assertEqual(music_reqs[0]["path"], "/Driving/music/ht4O8iJTeTU.webm")
        self.assertIsNone(music_reqs[0]["range"])
        self.assertEqual(music_reqs[1]["path"], "/Driving/music/ht4O8iJTeTU.webm?bypass=true")
        self.assertEqual(music_reqs[1]["range"], f"bytes={res['cachedPartialBytes']}-")


if __name__ == "__main__":
    unittest.main()
