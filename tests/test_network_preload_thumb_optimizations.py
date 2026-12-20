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
        cls.manifest_content = read_text(YOUTUBE_DIR / "manifest.json")
        cls.deploy_yaml = read_text(YOUTUBE_DIR / ".github" / "workflows" / "deploy.yaml")
        cls.state_content = read_text(YOUTUBE_DIR / "js" / "state.js")
        cls.playback_content = read_text(YOUTUBE_DIR / "js" / "playback.js")
        cls.dom_content = read_text(YOUTUBE_DIR / "js" / "dom.js")
        cls.utils_content = read_text(YOUTUBE_DIR / "js" / "utils.js")
        cls.ui_content = read_text(YOUTUBE_DIR / "js" / "ui.js")
        cls.main_content = read_text(YOUTUBE_DIR / "js" / "main.js")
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
            YOUTUBE_DIR / "manifest.json",
            YOUTUBE_DIR / "js" / "state.js",
            YOUTUBE_DIR / "js" / "playback.js",
            YOUTUBE_DIR / "js" / "dom.js",
            YOUTUBE_DIR / "js" / "utils.js",
            YOUTUBE_DIR / "js" / "ui.js",
            YOUTUBE_DIR / "js" / "main.js",
            Path(__file__),
        ]
        for p in files:
            raw = p.read_bytes()
            self.assertEqual(raw.count(b"\r\n"), 0, f"Found CRLF in {p}")
            text = raw.decode("utf-8")
            self.assertEqual(emoji_pattern.findall(text), [], f"Found emojis in {p}")

    def test_google_sans_desktop_only_and_plus_jakarta_removed(self):
        google_sans = YOUTUBE_DIR / "assets" / "fonts" / "GoogleSansFlex-Latin.woff2"
        plus_jakarta = YOUTUBE_DIR / "assets" / "fonts" / "PlusJakartaSans-Latin.woff2"
        self.assertTrue(google_sans.exists(), "GoogleSansFlex-Latin.woff2 must exist for desktop and >10Mbps mobile")
        self.assertFalse(plus_jakarta.exists(), "PlusJakartaSans-Latin.woff2 must be removed")
        self.assertEqual(google_sans.read_bytes()[:4], b"wOF2", "GoogleSansFlex-Latin.woff2 must be valid WOFF2")

        for label, txt in [
            ("css", self.css_content),
            ("index.html", self.index_html),
            ("sw.js", self.sw_content),
            ("state.js", self.state_content),
            ("main.js", self.main_content),
        ]:
            self.assertNotIn("PlusJakartaSans", txt, f"Found stale PlusJakartaSans in {label}")
            self.assertNotIn("Plus Jakarta Sans", txt, f"Found stale Plus Jakarta Sans in {label}")

        self.assertIsNone(
            re.search(r'<link[^>]+rel=["\']preload["\'][^>]+as=["\']font["\']', self.index_html, re.IGNORECASE),
            "index.html must not eagerly preload custom fonts",
        )
        self.assertNotIn("@font-face", self.css_content, "Static CSS must not expose unconditional @font-face")
        self.assertIn("html.use-google-sans body", self.css_content)
        self.assertIn("function loadGoogleSansFont()", self.state_content)
        self.assertIn("function evaluateMobileGoogleSansFont(", self.state_content)
        self.assertIn("if (!isMobileClient()) {", self.state_content)
        self.assertIn("if (bestMbps > 10)", self.state_content)

    def test_sw_core_assets_streamlined_and_desktop_toast_hidden(self):
        core_match = re.search(r"const CORE_ASSETS = \[([\s\S]*?)\];", self.sw_content)
        self.assertIsNotNone(core_match)
        core_body = core_match.group(1)
        for excluded in ("woff2", "icon.svg", "icon-192.png", "icon-512.png", "purple-note.png", "manifest.json", "index.html"):
            self.assertNotIn(excluded, core_body, f"CORE_ASSETS must exclude {excluded}")
        self.assertIn("activeCache.put('./index.html', rootRes.clone())", self.sw_content)
        self.assertNotIn("icon.svg", self.manifest_content)
        self.assertIn("./js/bundle.min.js?v=${buildVer}", self.deploy_yaml)
        self.assertIn("css\\/style\\.css", self.deploy_yaml)

        self.assertRegex(
            self.css_content,
            r"@media\s*\(\s*min-width:\s*801px\s*\)\s*\{\s*#download-toast\s*,\s*\.download-toast\s*\{\s*display:\s*none\s*!important;\s*\}",
        )
        self.assertRegex(
            self.playback_content,
            r"function showDownloadToast\([\s\S]*?window\.innerWidth\s*>\s*800[\s\S]*?toast\.style\.display\s*=\s*[\"']none[\"'];\s*return;",
        )
        self.assertRegex(
            self.main_content,
            r"function showEphemeralToast\([\s\S]*?window\.innerWidth\s*>\s*800[\s\S]*?toast\.style\.display\s*=\s*[\"']none[\"'];\s*return;",
        )

    def test_mobile_playlist_gating_and_soft_revalidate(self):
        self.assertIn("const isSelectedPlaylist = !playlistSelect || playlistSelect.value === folderName;", self.playback_content)
        self.assertIn("const shouldRevalidate = (!isMobile || isSelectedPlaylist) && hasNetwork;", self.playback_content)
        self.assertIn("const targetPlaylists = isMobile ? [currentPl] : ALL_PLAYLISTS;", self.main_content)
        self.assertIn("if (isStartupMobile && lastPlayed.playlist !== 'Gym'", self.main_content)

    def test_playback_streaming_preload_and_dom_flush_barrier(self):
        self.assertIn("window.awaitPreloadFlush", self.playback_content)
        self.assertIn("response.body.getReader()", self.playback_content)
        self.assertIn("preloadFlushPromises", self.playback_content)
        self.assertIn("enqueueCacheWrite", self.playback_content)
        self.assertRegex(
            self.playback_content,
            r"const\s+fetchUrl\s*=\s*audioUrl\s*\+\s*\(audioUrl\.includes\('\?'\)\s*\?\s*'&'\s*:\s*'\?'\)\s*\+\s*'bypass=true';",
        )
        self.assertRegex(
            self.dom_content,
            r"awaitPreloadFlush\s*\(\s*url\s*\)\s*:\s*Promise\.resolve\(\)\)\s*\.then\(\s*\(\)\s*=>\s*caches\.open\('yt-player-media'\)\s*\)\s*\.then\(\s*cache\s*=>\s*cache\.match\(url\)",
        )
        self.assertIn("cachedResponse.headers.get('X-Partial-Cached') !== 'true'", self.sw_content)
        self.assertIn("event.request.signal", self.sw_content)
        self.assertIn("if (cloned.body && typeof cloned.body.getReader === 'function')", self.sw_content)
        self.assertIn("try { reader.cancel().catch(() => {}); } catch (e) {}", self.sw_content)

    def test_purple_note_uses_data_uri_first_and_thumbs_use_abortable_fetch(self):
        self.assertRegex(
            self.ui_content,
            r"function\s+getPurpleNoteArtwork\s*\(\s*\)\s*\{\s*return\s+PURPLE_NOTE_PNG_DATA_URI\s*\|\|\s*getPurpleNoteAssetUrl\(\)\s*;",
        )
        self.assertRegex(
            self.ui_content,
            r"function\s+getPurpleNoteArtworkList\s*\(\s*\)\s*\{\s*const\s+list\s*=\s*\[\s*\{\s*src:\s*PURPLE_NOTE_PNG_DATA_URI",
        )
        self.assertIn("fetch(fetchUrl, { signal: ctrl.signal, priority: 'low' })", self.ui_content)
        self.assertIn("`${thumbUrl}?bypass=true`", self.ui_content)
        self.assertIn("`${thumbUrl}?bypass=true`", self.utils_content)
        self.assertIn("window.abortInFlightThumbUrl = abortInFlightThumbUrl;", self.utils_content)
        self.assertRegex(
            self.sw_content,
            r"event\.request\.url\.includes\('/thumbnails/'\)[\s\S]*?if\s*\(\s*event\.request\.url\.includes\('bypass=true'\)\s*\)\s*return;",
        )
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
        self.assertEqual(music_reqs[0]["path"], "/Driving/music/ht4O8iJTeTU.webm?bypass=true")
        self.assertIsNone(music_reqs[0]["range"])
        self.assertEqual(music_reqs[1]["path"], "/Driving/music/ht4O8iJTeTU.webm?bypass=true")
        self.assertEqual(music_reqs[1]["range"], f"bytes={res['cachedPartialBytes']}-")

    def test_headless_desktop_and_mobile_font_toast_and_playlist_gating(self):
        if not BROWSER_PATH:
            self.skipTest("No Chromium/Edge executable available")

        import tempfile
        base_html = read_text(YOUTUBE_DIR / "index.html")
        playlists = {
            "Gym": [["G01", "Gym Track One", "Gym Artist", "PT1M0S", "G01.webm", "#2a93cb"]],
            "Driving": [["D01", "Driving Track One", "Drive Artist", "PT1M0S", "D01.webm", "#446688"]],
            "Songs": [["S01", "Song Track One", "Song Artist", "PT1M0S", "S01.webm", "#884466"]],
        }
        font_bytes = (YOUTUBE_DIR / "assets" / "fonts" / "GoogleSansFlex-Latin.woff2").read_bytes()

        def run_mode(mode_name, window_size):
            req_paths = []
            req_lock = threading.Lock()
            done_event = threading.Event()
            out_holder = {}

            pre_setup = ""
            if mode_name == "mobile":
                pre_setup = """
                window._mockConn = { downlink: 2, effectiveType: '4g', saveData: false };
                try {
                    Object.defineProperty(navigator, 'connection', { configurable: true, get: () => window._mockConn });
                } catch (_) {}
                window._mockOnline = true;
                try {
                    Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => window._mockOnline });
                } catch (_) {}
                try {
                    localStorage.setItem('yt_last_played_v1', JSON.stringify({
                        playlist: 'Driving',
                        originalIndex: 0,
                        trackSnapshot: ['D01', 'Driving Track One', 'Drive Artist', 'PT1M0S', 'D01.webm', '#446688']
                    }));
                } catch (_) {}
                """

            harness = f"""
            <script>
            {pre_setup}
            window.addEventListener('load', async () => {{
                const result = {{ error: null }};
                try {{
                    const waitMs = (ms) => new Promise(r => setTimeout(r, ms));
                    const waitUntil = async (fn, timeoutMs = 4000) => {{
                        const t0 = Date.now();
                        while (Date.now() - t0 < timeoutMs) {{
                            if (fn()) return true;
                            await waitMs(50);
                        }}
                        return false;
                    }};

                    if ({json.dumps(mode_name)} === 'desktop') {{
                        await (window._googleSansLoadPromise || Promise.resolve());
                        await waitUntil(() => (typeof allDatabases !== 'undefined' && Array.isArray(allDatabases.Gym) && allDatabases.Gym.length > 0));
                        const sInput = document.getElementById('search-input');
                        sInput.dispatchEvent(new Event('focus'));
                        await waitUntil(() => Array.isArray(allDatabases.Driving) && Array.isArray(allDatabases.Songs));

                        if (typeof showDownloadToast === 'function') {{
                            showDownloadToast('Gym - 1 / 10');
                        }}
                        const toast = document.getElementById('download-toast');
                        const toastStyle = getComputedStyle(toast);
                        result.toastComputedDisplay = toastStyle.display;
                        result.toastOffsetHeight = toast.offsetHeight;
                        result.hasGoogleSansClass = document.documentElement.classList.contains('use-google-sans');
                        result.googleSansLoaded = Boolean(window._googleSansLoaded);
                    }} else {{
                        await waitUntil(() => (typeof allDatabases !== 'undefined' && Array.isArray(allDatabases.Gym) && allDatabases.Gym.length > 0));
                        await waitMs(150);
                        result.initialSelectVal = document.getElementById('playlist-select').value;
                        result.slowHasGoogleSansClass = document.documentElement.classList.contains('use-google-sans');
                        result.slowGoogleSansLoaded = Boolean(window._googleSansLoaded);

                        const sInput = document.getElementById('search-input');
                        sInput.dispatchEvent(new Event('focus'));
                        await waitMs(250);
                        result.reqsAfterSlowWarm = {json.dumps([])};
                        result.drivingLoadedAfterFocus = Boolean(allDatabases.Driving);
                        result.songsLoadedAfterFocus = Boolean(allDatabases.Songs);

                        // Offline cached Driving display test (0 network requests)
                        const dbCache = await caches.open('yt-player-databases');
                        await dbCache.put(
                            location.origin + '/Driving/_Playlist_Database.json',
                            new Response(JSON.stringify([['D99', 'Cached Driving Track', 'Drive Offline', 'PT1M0S', 'D99.webm', '#112233']]), {{
                                headers: {{ 'Content-Type': 'application/json' }}
                            }})
                        );
                        window._mockOnline = false;
                        document.getElementById('playlist-select').value = 'Driving';
                        loadPlaylist('Driving');
                        await waitUntil(() => Array.isArray(allDatabases.Driving) && allDatabases.Driving.length > 0);
                        result.offlineDrivingFirstTitle = allDatabases.Driving[0].title;

                        // Fast >10Mbps mobile check enables Google Sans
                        window._mockOnline = true;
                        window._mockConn.downlink = 10;
                        const upgraded = await window.evaluateMobileGoogleSansFont({{ bytes: 65536, durationMs: 5 }});
                        result.fastMobileUpgraded = Boolean(upgraded);
                        result.fastHasGoogleSansClass = document.documentElement.classList.contains('use-google-sans');
                    }}
                }} catch (e) {{
                    result.error = String(e && (e.stack || e.message || e));
                }}
                await fetch('/__done', {{ method: 'POST', body: JSON.stringify(result) }});
            }});
            </script>
            """
            html_page = (
                base_html
                .replace('__API_GATEWAY_URL__', '')
                .replace('</head>', f'<script>{pre_setup}</script></head>' if pre_setup else '</head>')
                .replace('</body>', harness.replace(pre_setup, '') + '</body>')
            )

            class ModeHandler(http.server.BaseHTTPRequestHandler):
                def log_message(self, fmt, *args):
                    return

                def do_POST(self):
                    if self.path.split('?')[0] == '/__done':
                        n = int(self.headers.get('Content-Length') or '0')
                        out_holder['json'] = self.rfile.read(n).decode('utf-8') if n else '{}'
                        self.send_response(200)
                        self.end_headers()
                        self.wfile.write(b'ok')
                        done_event.set()
                        return
                    self.send_response(404)
                    self.end_headers()

                def do_GET(self):
                    clean = self.path.split('?')[0]
                    with req_lock:
                        req_paths.append(clean)
                    if clean in ('/', '/harness.html'):
                        raw = html_page.encode('utf-8')
                        self.send_response(200)
                        self.send_header('Content-Type', 'text/html; charset=utf-8')
                        self.send_header('Content-Length', str(len(raw)))
                        self.end_headers()
                        self.wfile.write(raw)
                        return
                    if clean == '/assets/fonts/GoogleSansFlex-Latin.woff2':
                        self.send_response(200)
                        self.send_header('Content-Type', 'font/woff2')
                        self.send_header('Content-Length', str(len(font_bytes)))
                        self.end_headers()
                        self.wfile.write(font_bytes)
                        return
                    m = re.match(r'^/(Gym|Driving|Songs)/_Playlist_Database\.json$', clean)
                    if m:
                        pl_name = m.group(1)
                        raw = json.dumps(playlists[pl_name]).encode('utf-8')
                        self.send_response(200)
                        self.send_header('Content-Type', 'application/json')
                        self.send_header('Content-Length', str(len(raw)))
                        self.end_headers()
                        self.wfile.write(raw)
                        return
                    file_path = YOUTUBE_DIR / clean.lstrip('/')
                    if file_path.is_file():
                        data = file_path.read_bytes()
                        if clean.endswith('.js'):
                            data = data.replace(b'__API_GATEWAY_URL__', b'')
                        ctype = (
                            'application/javascript' if clean.endswith('.js')
                            else 'text/css' if clean.endswith('.css')
                            else 'application/json' if clean.endswith('.json')
                            else 'image/png' if clean.endswith('.png')
                            else 'image/svg+xml' if clean.endswith('.svg')
                            else 'application/octet-stream'
                        )
                        self.send_response(200)
                        self.send_header('Content-Type', ctype)
                        self.send_header('Content-Length', str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                    self.send_response(404)
                    self.end_headers()

            class ThreadedServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
                daemon_threads = True
                allow_reuse_address = True

            srv = ThreadedServer(('127.0.0.1', 0), ModeHandler)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            with tempfile.TemporaryDirectory() as udir:
                proc = None
                try:
                    proc = subprocess.Popen(
                        [
                            BROWSER_PATH,
                            '--headless=new',
                            '--disable-gpu',
                            '--no-sandbox',
                            f'--window-size={window_size}',
                            f'--user-data-dir={udir}',
                            f'http://127.0.0.1:{port}/harness.html',
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    ok = done_event.wait(timeout=15.0)
                finally:
                    if proc is not None and proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                    srv.shutdown()
                    srv.server_close()

            self.assertTrue(ok, f"Timed out in {mode_name} browser test")
            return json.loads(out_holder['json']), list(req_paths)

        desk_res, desk_reqs = run_mode('desktop', '1280,800')
        self.assertIsNone(desk_res.get('error'), desk_res)
        self.assertEqual(desk_res['toastComputedDisplay'], 'none', desk_res)
        self.assertEqual(desk_res['toastOffsetHeight'], 0, desk_res)
        self.assertTrue(desk_res['hasGoogleSansClass'], desk_res)
        self.assertTrue(desk_res['googleSansLoaded'], desk_res)
        self.assertIn('/assets/fonts/GoogleSansFlex-Latin.woff2', desk_reqs)
        for pl in ('Gym', 'Driving', 'Songs'):
            self.assertIn(f'/{pl}/_Playlist_Database.json', desk_reqs)

        mob_res, mob_reqs = run_mode('mobile', '412,915')
        self.assertIsNone(mob_res.get('error'), mob_res)
        self.assertEqual(mob_res['initialSelectVal'], 'Gym', mob_res)
        self.assertFalse(mob_res['slowHasGoogleSansClass'], mob_res)
        self.assertFalse(mob_res['slowGoogleSansLoaded'], mob_res)
        self.assertFalse(mob_res['drivingLoadedAfterFocus'], mob_res)
        self.assertFalse(mob_res['songsLoadedAfterFocus'], mob_res)
        self.assertEqual(mob_res['offlineDrivingFirstTitle'], 'Cached Driving Track', mob_res)
        self.assertTrue(mob_res['fastMobileUpgraded'], mob_res)
        self.assertTrue(mob_res['fastHasGoogleSansClass'], mob_res)
        self.assertIn('/Gym/_Playlist_Database.json', mob_reqs)
        self.assertNotIn('/Driving/_Playlist_Database.json', mob_reqs)
        self.assertNotIn('/Songs/_Playlist_Database.json', mob_reqs)
        # Font was only fetched once after the >10Mbps fast upgrade at the end
        font_reqs = [p for p in mob_reqs if 'GoogleSansFlex-Latin.woff2' in p]
        self.assertEqual(len(font_reqs), 1, mob_reqs)

    def test_headless_95_threshold_and_shuffle_preload_switching(self):
        if not BROWSER_PATH:
            self.skipTest("No Chromium/Edge executable available")

        import tempfile
        base_html = read_text(YOUTUBE_DIR / "index.html")
        playlists = {
            "Gym": [
                ["G01", "Gym Track One", "Chan G", "PT2M0S", "Gym/music/G01.webm", "#2a93cb"],
                ["G02", "Gym Track Two", "Chan G", "PT2M0S", "Gym/music/G02.webm", "#2a93cb"],
                ["G03", "Gym Track Three", "Chan G", "PT2M0S", "Gym/music/G03.webm", "#2a93cb"],
                ["G04", "Gym Track Four", "Chan G", "PT2M0S", "Gym/music/G04.webm", "#2a93cb"],
                ["G05", "Gym Track Five", "Chan G", "PT2M0S", "Gym/music/G05.webm", "#2a93cb"],
            ],
            "Driving": [
                ["D01", "Driving Track One", "Chan D", "PT2M0S", "Driving/music/D01.webm", "#446688"],
                ["D02", "Driving Track Two", "Chan D", "PT2M0S", "Driving/music/D02.webm", "#446688"],
            ],
            "Songs": [
                ["S01", "Song Track One", "Chan S", "PT2M0S", "Songs/music/S01.webm", "#884466"],
            ],
        }
        font_bytes = (YOUTUBE_DIR / "assets" / "fonts" / "GoogleSansFlex-Latin.woff2").read_bytes()
        audio_total = 256 * 1024
        audio_payload = b"\x1a\x45\xdf\xa3" + bytes((i % 251 for i in range(audio_total - 4)))
        started_tracks = {}
        aborted_tracks = {}
        release_event = threading.Event()
        done_event = threading.Event()
        result_holder = {}
        lock = threading.Lock()

        harness = """
        <script>
        try {
            Object.defineProperty(navigator, 'connection', {
                configurable: true,
                get: () => ({ saveData: false, effectiveType: '4g', downlink: 10 })
            });
            localStorage.setItem('yt_shuffle_state_v1', JSON.stringify({
                recent: [],
                scopes: {
                    'cross': { played: [], deck: ['D01', 'D02', 'S01', 'G03', 'G04', 'G05', 'G02'] },
                    'pl:Gym': { played: [], deck: ['G04', 'G05', 'G03', 'G02'] }
                }
            }));
            localStorage.removeItem('yt_last_played_v1');
        } catch (_) {}
        </script>
        """
        post_harness = """
        <script>
        window.addEventListener('load', async () => {
            const out = { error: null };
            try {
                const waitMs = (ms) => new Promise(r => setTimeout(r, ms));
                const waitUntil = async (fn, ms = 4000) => {
                    const t0 = Date.now();
                    while (Date.now() - t0 < ms) {
                        if (fn()) return true;
                        await waitMs(25);
                    }
                    return false;
                };
                await waitUntil(() => typeof allDatabases !== 'undefined' && Array.isArray(allDatabases.Gym) && Array.isArray(allDatabases.Driving) && Array.isArray(allDatabases.Songs));

                // Anchor active playing track at Gym[0] ('G01'), unbuffered at 0s -> 85s
                globalActivePlaylist = 'Gym';
                queueBasePlaylist = 'Gym';
                globalActiveOriginalIndex = 0;
                playQueue = [0, 1, 2, 3];
                queueIndex = 0;
                shuffleMode = 0;
                repeatMode = 0;

                // Mock buffered progress helper cleanly via defineProperty on audioPlayer.active
                let mockDuration = 100;
                let mockBuffEnd = 85;
                Object.defineProperty(audioPlayer, 'duration', { configurable: true, get: () => mockDuration });
                Object.defineProperty(audioPlayer, 'buffered', {
                    configurable: true,
                    get: () => ({ length: 1, start: () => 0, end: () => mockBuffEnd })
                });
                audioPlayer._streamDone = false;

                // 1. At 85% (< 95%), progress must NOT trigger next-song audio buffer
                audioPlayer.dispatchEvent(new Event('progress'));
                await waitMs(120);
                out.preloadsAt85Pct = preloadedFetches.size;

                // Stale thumb controller on G02 must abort immediately when shuffle toggles before 95%
                allDatabases.Gym[1].thumbnail_path = 'Gym/thumbnails/G02.webp';
                const g02ThumbCtrl = new AbortController();
                const g02ThumbUrl = getThumbUrl(allDatabases.Gym[1]);
                if (typeof registerInFlightThumb === 'function') {
                    registerInFlightThumb(g02ThumbUrl, g02ThumbCtrl, 'G02');
                }

                // 2. Toggle Shuffle ON (0 -> 1 Shuffle All) BEFORE 95% threshold:
                // must clear stale thumb request and stay un-preloaded until 95% is reached
                const btnShuf = document.getElementById('btn-shuffle');
                btnShuf.click();
                await waitMs(80);
                out.modeAfterClick1 = shuffleMode;
                out.g02ThumbAbortedBefore95 = g02ThumbCtrl.signal.aborted;
                out.preloadsRightAfterShuffleBefore95 = preloadedFetches.size;

                const crossNextTrack = window.getNextQueuedTrackForPreload();
                out.crossNextId = crossNextTrack ? crossNextTrack.id : null;

                // 3. Raise buffer to 95% -> triggers correct Shuffle All next track preload ('D01', held open mid-flight by server)
                mockBuffEnd = 95;
                audioPlayer.dispatchEvent(new Event('progress'));
                await waitUntil(() => preloadedFetches.size === 1 && Array.from(preloadedFetches.keys())[0].includes(out.crossNextId));
                await waitMs(80);
                out.preloadsAt95Pct = Array.from(preloadedFetches.keys());

                // 4. Toggle Shuffle to Shuffle Once (1 -> 2) WHILE 'D01' is actively mid-flight:
                // must strip 'D01' immediately and start buffering 'G04' (Shuffle Once's next track)
                btnShuf.click();
                await waitUntil(() => preloadedFetches.size === 1 && Array.from(preloadedFetches.keys())[0].includes('G04'));
                await waitMs(80);
                const onceNextInitial = window.getNextQueuedTrackForPreload();
                out.modeAfterClick2 = shuffleMode;
                out.oncePreloadActive = preloadedFetches.size === 1;
                out.oncePreloadUrl = Array.from(preloadedFetches.keys())[0] || null;
                out.onceExpectedId = onceNextInitial ? onceNextInitial.id : null;
                out.crossCleared = !Array.from(preloadedFetches.keys()).some(u => u.includes(out.crossNextId));

                // 5. Toggle Shuffle OFF (2 -> 0) WHILE Shuffle Once preload is mid-flight, with stale forward playbackHistory
                playbackHistory = [{ playlist: 'Gym', index: 0 }, { playlist: 'Driving', index: 1 }];
                playbackHistoryIndex = 0;
                btnShuf.click();
                await waitUntil(() => preloadedFetches.size === 1 && Array.from(preloadedFetches.keys())[0].includes('G02'));
                await waitMs(80);
                out.modeAfterClick3 = shuffleMode;
                out.crossHistoryClearedOnOff = crossShuffleHistory.length === 0 && crossShufflePos === -1;
                out.playbackHistoryTrimmedOnOff = playbackHistory.length === 1;
                out.sequentialQueueBase = queueBasePlaylist;
                out.sequentialQueueIndex = queueIndex;
                out.offNextTrackId = window.getNextQueuedTrackForPreload() ? window.getNextQueuedTrackForPreload().id : null;
                out.offPreloadUrl = Array.from(preloadedFetches.keys())[0] || null;
            } catch (e) {
                out.error = String(e && (e.stack || e.message || e));
            }
            await fetch('/__done', { method: 'POST', body: JSON.stringify(out) });
        });
        </script>
        """
        html_page = (
            base_html
            .replace('__API_GATEWAY_URL__', '')
            .replace('</head>', harness + '</head>')
            .replace('</body>', post_harness + '</body>')
        )

        class TestSrvHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def do_POST(self):
                if self.path.split('?')[0] == '/__done':
                    n = int(self.headers.get('Content-Length') or '0')
                    result_holder['json'] = self.rfile.read(n).decode('utf-8') if n else '{}'
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'ok')
                    done_event.set()
                    return
                self.send_response(404)
                self.end_headers()

            def do_GET(self):
                clean = self.path.split('?')[0]
                if clean in ('/', '/shuf-harness.html'):
                    raw = html_page.encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                if clean == '/assets/fonts/GoogleSansFlex-Latin.woff2':
                    self.send_response(200)
                    self.send_header('Content-Type', 'font/woff2')
                    self.send_header('Content-Length', str(len(font_bytes)))
                    self.end_headers()
                    self.wfile.write(font_bytes)
                    return
                m = re.match(r'^/(Gym|Driving|Songs)/_Playlist_Database\.json$', clean)
                if m:
                    raw = json.dumps(playlists[m.group(1)]).encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                if '/music/' in clean and clean.endswith('.webm'):
                    tid = os.path.basename(clean).replace('.webm', '')
                    with lock:
                        started_tracks[tid] = started_tracks.get(tid, 0) + 1
                    self.send_response(200)
                    self.send_header('Content-Type', 'audio/webm')
                    self.send_header('Accept-Ranges', 'bytes')
                    self.send_header('Content-Length', str(audio_total))
                    self.end_headers()
                    try:
                        # Drip chunks periodically so client socket abort triggers immediate BrokenPipeError/ConnectionResetError
                        for c_idx in range(60):
                            off = (c_idx * 4096) % (len(audio_payload) - 4096)
                            self.wfile.write(audio_payload[off : off + 4096])
                            self.wfile.flush()
                            if release_event.wait(timeout=0.05):
                                break
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        with lock:
                            aborted_tracks[tid] = aborted_tracks.get(tid, 0) + 1
                    return
                file_path = YOUTUBE_DIR / clean.lstrip('/')
                if file_path.is_file():
                    data = file_path.read_bytes()
                    if clean.endswith('.js'):
                        data = data.replace(b'__API_GATEWAY_URL__', b'')
                    ctype = 'application/javascript' if clean.endswith('.js') else 'text/css' if clean.endswith('.css') else 'application/octet-stream'
                    self.send_response(200)
                    self.send_header('Content-Type', ctype)
                    self.send_header('Content-Length', str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response(404)
                self.end_headers()

        class ThreadedSrv(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        srv = ThreadedSrv(('127.0.0.1', 0), TestSrvHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as udir:
            proc = None
            try:
                proc = subprocess.Popen(
                    [
                        BROWSER_PATH,
                        '--headless=new',
                        '--disable-gpu',
                        '--no-sandbox',
                        '--window-size=1280,800',
                        f'--user-data-dir={udir}',
                        f'http://127.0.0.1:{port}/shuf-harness.html',
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                ok = done_event.wait(timeout=15.0)
            finally:
                release_event.set()
                if proc is not None and proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                srv.shutdown()
                srv.server_close()

        self.assertTrue(ok, 'Timed out waiting for shuffle preload Chromium test')
        res = json.loads(result_holder['json'])
        self.assertIsNone(res.get('error'), res)
        self.assertEqual(res['preloadsAt85Pct'], 0, res)
        self.assertEqual(res['modeAfterClick1'], 1, res)
        self.assertTrue(res['g02ThumbAbortedBefore95'], res)
        self.assertEqual(res['preloadsRightAfterShuffleBefore95'], 0, res)
        self.assertEqual(len(res['preloadsAt95Pct']), 1, res)
        self.assertIn(res['crossNextId'], res['preloadsAt95Pct'][0], res)
        self.assertEqual(res['modeAfterClick2'], 2, res)
        self.assertTrue(res['crossCleared'], res)
        self.assertTrue(res['oncePreloadActive'], res)
        self.assertIn(res['onceExpectedId'], res['oncePreloadUrl'], res)
        self.assertEqual(res['modeAfterClick3'], 0, res)
        self.assertTrue(res['crossHistoryClearedOnOff'], res)
        self.assertTrue(res['playbackHistoryTrimmedOnOff'], res)
        self.assertEqual(res['sequentialQueueBase'], 'Gym', res)
        self.assertEqual(res['sequentialQueueIndex'], 0, res)
        self.assertEqual(res['offNextTrackId'], 'G02', res)
        self.assertIn('G02.webm', res['offPreloadUrl'], res)
        # Server must have actually started streaming each switched next track and received socket aborts for stale tracks
        self.assertIn('G02', started_tracks, started_tracks)
        self.assertIn(res['onceExpectedId'], started_tracks, started_tracks)
        self.assertIn(res['crossNextId'], aborted_tracks, (started_tracks, aborted_tracks))

    def test_thumbnail_deduplication_single_flight_and_cache_reuse(self):
        self.assertIn("function resolveOrFetchThumbAsset", self.utils_content)
        self.assertIn("inFlightThumbAssetPromises", self.utils_content)
        self.assertIn("cacheSquareArtworkFromBytes", self.utils_content)
        self.assertIn("window.resolveOrFetchThumbAsset", self.ui_content)

        if not BROWSER_PATH:
            self.skipTest("No Chromium/Edge executable available")

        import base64
        import tempfile

        valid_webp = base64.b64decode("UklGRiQAAABXRUJQVlA4IBgAAAAwAQCdASoBAAEAAwA0JaQAA3AA/vuUAAA=")
        thumb_reqs = []
        done_event = threading.Event()
        result_holder = {}
        req_lock = threading.Lock()

        harness_html = """<!DOCTYPE html><html><head><title>Thumb Dedup</title>
<script src="/js/state.js"></script>
<script src="/js/utils.js"></script>
<script src="/js/ui.js"></script>
</head><body>
<div id="now-playing">
  <div id="album-art-container"><img id="album-art-image" alt="Album Art" /></div>
  <span id="thumb-toggle-hint"></span>
</div>
<ul id="track-list"></ul>
<div id="current-channel"></div>
<script>
const albumArtContainer = document.getElementById('album-art-container');
const albumArt = document.getElementById('album-art-image');
const thumbToggleHint = document.getElementById('thumb-toggle-hint');
const nowPlaying = document.getElementById('now-playing');
const trackList = document.getElementById('track-list');
thumbsDisabled = false;
window.syncArtWidth = function() {};
window.runDedupCheck = async function() {
    const out = {};
    try {
        await caches.delete('yt-player-thumbs');
        const thumbUrl = window.location.origin + '/Songs/thumbnails/DEDUP123456.webp?v=aabbcc';

        let sqResolve, artResolve;
        const sqPromise = new Promise(r => { sqResolve = r; });
        const artPromise = new Promise(r => { artResolve = r; });

        // Fire all three thumbnail consumers simultaneously before CacheStorage has anything
        window.requestThumbLoad(thumbUrl, 'DEDUP123456');
        window.getSquareArtwork(thumbUrl, 'DEDUP123456', (url) => sqResolve(url));
        window.setPlayerAlbumArtSource(thumbUrl, () => artResolve(albumArt.getAttribute('src')), false);
        out.duringFetchDisplay = albumArt.style.display;
        out.duringFetchHasSrc = albumArt.hasAttribute('src');

        out.sqUrl = await sqPromise;
        out.artSrc = await artPromise;
        out.artWidth = albumArt.naturalWidth;
        out.afterLoadDisplay = albumArt.style.display;

        // Switching to a second uncached track must immediately hide previous art without leaving broken empty <img> visible
        const nextUrl = window.location.origin + '/Songs/thumbnails/DEDUP_NEXT.webp?v=112233';
        let nextResolve;
        const nextPromise = new Promise(r => { nextResolve = r; });
        window.setPlayerAlbumArtSource(nextUrl, () => nextResolve(albumArt.getAttribute('src')), false);
        out.switchMidFlightDisplay = albumArt.style.display;
        out.switchMidFlightHasSrc = albumArt.hasAttribute('src');
        out.nextArtSrc = await nextPromise;
        out.afterSwitchDisplay = albumArt.style.display;

        // Clear in-memory square cache and re-invoke getSquareArtwork + fetchAndCacheValidThumb
        artworkSquareCache.delete('DEDUP123456');
        out.sqFromCacheOnly = await new Promise(r => window.getSquareArtwork(thumbUrl, 'DEDUP123456', r));
        const fetchedRes = await window.fetchAndCacheValidThumb(null, thumbUrl, null, 'DEDUP123456');
        out.fetchHelperOk = Boolean(fetchedRes && fetchedRes.ok);

        const tc = await caches.open('yt-player-thumbs');
        out.inCacheStorage = Boolean(await tc.match(thumbUrl, { ignoreSearch: true }));
    } catch (e) {
        out.error = String(e && (e.stack || e));
    }
    await fetch('/__done', { method: 'POST', body: JSON.stringify(out) });
};
setTimeout(() => window.runDedupCheck(), 20);
</script></body></html>"""

        class DedupHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                if self.path == '/__done':
                    length = int(self.headers.get('Content-Length') or '0')
                    result_holder['json'] = self.rfile.read(length).decode('utf-8') if length > 0 else '{}'
                    self.send_response(200)
                    self.send_header('Content-Length', '2')
                    self.end_headers()
                    self.wfile.write(b'ok')
                    done_event.set()
                    return
                self.send_response(404)
                self.end_headers()

            def do_GET(self):
                clean = self.path.split('?')[0]
                if self.path == '/dedup-harness.html':
                    b = harness_html.encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Content-Length', str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if clean.endswith('.webp'):
                    with req_lock:
                        thumb_reqs.append(self.path)
                    time.sleep(0.05)
                    self.send_response(200)
                    self.send_header('Content-Type', 'image/webp')
                    self.send_header('Content-Length', str(len(valid_webp)))
                    self.end_headers()
                    self.wfile.write(valid_webp)
                    return
                fp = YOUTUBE_DIR / clean.lstrip('/')
                if fp.is_file():
                    data = fp.read_bytes()
                    if clean.endswith('.js'):
                        data = data.replace(b'__API_GATEWAY_URL__', b'')
                    ctype = 'application/javascript' if clean.endswith('.js') else 'application/octet-stream'
                    self.send_response(200)
                    self.send_header('Content-Type', ctype)
                    self.send_header('Content-Length', str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response(404)
                self.end_headers()

        class ThreadedSrv(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        srv = ThreadedSrv(('127.0.0.1', 0), DedupHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as udir:
            proc = None
            try:
                proc = subprocess.Popen(
                    [
                        BROWSER_PATH,
                        '--headless=new',
                        '--disable-gpu',
                        '--no-sandbox',
                        f'--user-data-dir={udir}',
                        f'http://127.0.0.1:{port}/dedup-harness.html',
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                ok = done_event.wait(timeout=15.0)
            finally:
                if proc is not None and proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                srv.shutdown()
                srv.server_close()

        self.assertTrue(ok, 'Timed out waiting for thumbnail dedup Chromium test')
        res = json.loads(result_holder['json'])
        self.assertIsNone(res.get('error'), res)
        self.assertEqual(res.get('duringFetchDisplay'), 'none', res)
        self.assertFalse(res.get('duringFetchHasSrc'), res)
        self.assertEqual(res.get('afterLoadDisplay'), 'block', res)
        self.assertEqual(res.get('switchMidFlightDisplay'), 'none', res)
        self.assertFalse(res.get('switchMidFlightHasSrc'), res)
        self.assertEqual(res.get('afterSwitchDisplay'), 'block', res)
        self.assertEqual(len(thumb_reqs), 2, f'Expected 1 single-flight fetch per unique URL, got {thumb_reqs}')
        self.assertEqual(thumb_reqs[0], '/Songs/thumbnails/DEDUP123456.webp?v=aabbcc&bypass=true')
        self.assertEqual(thumb_reqs[1], '/Songs/thumbnails/DEDUP_NEXT.webp?v=112233&bypass=true')
        self.assertTrue(str(res['sqUrl']).startswith('data:image/'), res)
        self.assertTrue(str(res['sqFromCacheOnly']).startswith('data:image/'), res)
        self.assertTrue(str(res['artSrc']).startswith('blob:'), res)
        self.assertTrue(str(res['nextArtSrc']).startswith('blob:'), res)
        self.assertEqual(res['artWidth'], 1, res)
        self.assertTrue(res['fetchHelperOk'], res)
        self.assertTrue(res['inCacheStorage'], res)

    def test_active_album_art_priority_queue_bypass_and_toggle_persistence(self):
        if not BROWSER_PATH:
            self.skipTest("No Chromium/Edge executable available")

        import base64
        import tempfile

        valid_webp = base64.b64decode("UklGRiQAAABXRUJQVlA4IBgAAAAwAQCdASoBAAEAAwA0JaQAA3AA/vuUAAA=")
        fetch_events = []
        done_event = threading.Event()
        result_holder = {}
        ev_lock = threading.Lock()

        harness_html = """<!DOCTYPE html><html><head><title>Priority & Toggle</title>
<script src="/js/state.js"></script>
<script src="/js/utils.js"></script>
<script src="/js/ui.js"></script>
</head><body>
<div id="now-playing">
  <div id="album-art-container"><img id="album-art-image" alt="Album Art" /></div>
  <span id="thumb-toggle-hint"></span>
</div>
<ul id="track-list"></ul>
<div id="current-channel"></div>
<script>
const albumArtContainer = document.getElementById('album-art-container');
const albumArt = document.getElementById('album-art-image');
const thumbToggleHint = document.getElementById('thumb-toggle-hint');
const nowPlaying = document.getElementById('now-playing');
const trackList = document.getElementById('track-list');
thumbsDisabled = false;
window.syncArtWidth = function() {};
window.fetchLog = [];
const _origFetch = window.fetch.bind(window);
window.fetch = function(input, init) {
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    if (url.includes('/thumbnails/')) {
        window.fetchLog.push({
            url,
            priority: (init && init.priority) || 'default'
        });
    }
    return _origFetch(input, init);
};

window.runPriorityAndToggleCheck = async function() {
    const out = {};
    try {
        await caches.delete('yt-player-thumbs');

        // Saturate low-priority queue with 8 list thumbnail loads
        for (let i = 1; i <= 8; i++) {
            const qUrl = window.location.origin + `/Songs/thumbnails/Q0000${i}.webp?v=1`;
            window.requestThumbLoad(qUrl, `Q0000${i}`);
        }
        const activeUrl = window.location.origin + '/Songs/thumbnails/ACTIVE01.webp?v=1';
        const activeArtDone = new Promise(r => window.setPlayerAlbumArtSource(activeUrl, () => r(albumArt.getAttribute('src')), false));
        const sqDone = new Promise(r => window.getSquareArtwork(activeUrl, 'ACTIVE01', r));

        out.sqUrl = await sqDone;
        await activeArtDone;

        // Re-saturate low queue with Q00010..Q00017 plus Q00009 (low), then promote Q00009 via setPlayerAlbumArtSource
        for (let i = 10; i <= 17; i++) {
            const qUrl = window.location.origin + `/Songs/thumbnails/Q000${i}.webp?v=1`;
            window.requestThumbLoad(qUrl, `Q000${i}`);
        }
        const promoUrl = window.location.origin + '/Songs/thumbnails/Q00009.webp?v=1';
        window.requestThumbLoad(promoUrl, 'Q00009');
        const promoDone = new Promise(r => window.setPlayerAlbumArtSource(promoUrl, () => r(albumArt.getAttribute('src')), false));
        out.promoArtSrc = await promoDone;

        // Wait for remaining queued low-priority items to drain
        for (let t = 0; t < 100; t++) {
            if (window.fetchLog.length >= 18) break;
            await new Promise(r => setTimeout(r, 40));
        }

        // Verify background download helper still keeps priority 'low'
        const dlUrl = window.location.origin + '/Songs/thumbnails/DLD00001.webp?v=1';
        const dlRes = await window.fetchAndCacheValidThumb(null, dlUrl, null, 'DLD00001');
        out.dlOk = Boolean(dlRes && dlRes.ok);

        // Toggle persistence regression: set loaded art on activeUrl, then toggle disable -> enable + duplicate call
        await new Promise(r => window.setPlayerAlbumArtSource(activeUrl, r, false));
        thumbsDisabled = true;
        await window.stripActiveThumbnailRequests();
        thumbsDisabled = false;
        window.setPlayerAlbumArtSource(activeUrl, null, false);
        window.setPlayerAlbumArtSource(activeUrl, null, false);
        await new Promise(r => setTimeout(r, 150));

        out.postToggleDisplay = albumArt.style.display;
        out.postToggleWidth = albumArt.naturalWidth;
        out.postToggleNoArt = albumArtContainer.classList.contains('no-art');
        out.fetchLog = window.fetchLog;
    } catch (e) {
        out.error = String(e && (e.stack || e));
    }
    await _origFetch('/__done', { method: 'POST', body: JSON.stringify(out) });
};
setTimeout(() => window.runPriorityAndToggleCheck(), 20);
</script></body></html>"""

        in_flight_thumbs = 0
        max_concurrent_low = 0

        class PriHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                if self.path == '/__done':
                    length = int(self.headers.get('Content-Length') or '0')
                    result_holder['json'] = self.rfile.read(length).decode('utf-8') if length > 0 else '{}'
                    self.send_response(200)
                    self.send_header('Content-Length', '2')
                    self.end_headers()
                    self.wfile.write(b'ok')
                    done_event.set()
                    return
                self.send_response(404)
                self.end_headers()

            def do_GET(self):
                nonlocal in_flight_thumbs, max_concurrent_low
                clean = self.path.split('?')[0]
                if self.path == '/pri-harness.html':
                    b = harness_html.encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Content-Length', str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if clean.endswith('.webp'):
                    is_q = ('/Q0000' in clean or '/Q0001' in clean) and '/Q00009' not in clean
                    with ev_lock:
                        fetch_events.append(clean)
                        if is_q:
                            in_flight_thumbs += 1
                            if in_flight_thumbs > max_concurrent_low:
                                max_concurrent_low = in_flight_thumbs
                    try:
                        time.sleep(0.08 if is_q else 0.02)
                        self.send_response(200)
                        self.send_header('Content-Type', 'image/webp')
                        self.send_header('Content-Length', str(len(valid_webp)))
                        self.end_headers()
                        self.wfile.write(valid_webp)
                    finally:
                        if is_q:
                            with ev_lock:
                                in_flight_thumbs -= 1
                    return
                fp = YOUTUBE_DIR / clean.lstrip('/')
                if fp.is_file():
                    data = fp.read_bytes().replace(b'__API_GATEWAY_URL__', b'') if clean.endswith('.js') else fp.read_bytes()
                    ctype = 'application/javascript' if clean.endswith('.js') else 'application/octet-stream'
                    self.send_response(200)
                    self.send_header('Content-Type', ctype)
                    self.send_header('Content-Length', str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response(404)
                self.end_headers()

        class ThreadedSrv(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        srv = ThreadedSrv(('127.0.0.1', 0), PriHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as udir:
            proc = None
            try:
                proc = subprocess.Popen(
                    [
                        BROWSER_PATH,
                        '--headless=new',
                        '--disable-gpu',
                        '--no-sandbox',
                        f'--user-data-dir={udir}',
                        f'http://127.0.0.1:{port}/pri-harness.html',
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                ok = done_event.wait(timeout=15.0)
            finally:
                if proc is not None and proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                srv.shutdown()
                srv.server_close()

        self.assertTrue(ok, 'Timed out waiting for priority/toggle Chromium test')
        res = json.loads(result_holder['json'])
        self.assertIsNone(res.get('error'), res)
        by_name = {item['url'].split('/thumbnails/')[1].split('.')[0]: item['priority'] for item in res['fetchLog']}
        self.assertEqual(by_name.get('ACTIVE01'), 'auto', res['fetchLog'])
        self.assertEqual(by_name.get('DLD00001'), 'low', res['fetchLog'])
        for i in range(1, 9):
            self.assertEqual(by_name.get(f'Q0000{i}'), 'low', res['fetchLog'])
        self.assertLessEqual(max_concurrent_low, 4, f'Low queue exceeded concurrency cap: {max_concurrent_low}')
        # ACTIVE01 arrives before Q1..Q8 finish draining; promoted Q00009 arrives before Q10..Q17 drain
        active_pos = fetch_events.index('/Songs/thumbnails/ACTIVE01.webp')
        promo_pos = fetch_events.index('/Songs/thumbnails/Q00009.webp')
        q8_pos = fetch_events.index('/Songs/thumbnails/Q00008.webp')
        q17_pos = fetch_events.index('/Songs/thumbnails/Q00017.webp')
        self.assertLess(active_pos, q8_pos, fetch_events)
        self.assertLess(promo_pos, q17_pos, fetch_events)
        self.assertTrue(res.get('dlOk'), res)
        self.assertEqual(res.get('postToggleDisplay'), 'block', res)
        self.assertEqual(res.get('postToggleWidth'), 1, res)
        self.assertFalse(res.get('postToggleNoArt'), res)

    def test_chromium_lyrics_cache_first_zero_dots_and_rapid_swr(self):
        if not BROWSER_PATH:
            self.skipTest("No Chromium/Edge executable available")

        import tempfile
        lrc_reqs = []
        done_event = threading.Event()
        result_holder = {}
        req_lock = threading.Lock()

        stale_lrc = "[00:02.00] Old stale lyric line number one\n[00:10.00] Old stale lyric line number two\n"
        fresh_lrc = "[00:02.00] Fresh revalidated lyric line one\n[00:10.00] Fresh revalidated lyric line two\n"
        uncached_lrc = "[00:03.00] Fresh uncached lyric line one\n[00:12.00] Fresh uncached lyric line two\n"

        harness_html = """<!DOCTYPE html><html><head><title>Lyrics SWR</title>
<script src="/js/state.js"></script>
<script src="/js/utils.js"></script>
</head><body>
<div id="lyrics-content"></div>
<div id="lyrics-container"></div>
<div id="lyrics-toggle-hint"></div>
<script>
var lyricsContent = document.getElementById('lyrics-content');
var lyricsContainer = document.getElementById('lyrics-container');
var lyricsToggleHint = document.getElementById('lyrics-toggle-hint');
var audioPlayer = { currentTime: 2.5, duration: 180 };
currentPlaybackSequence = 1;
currentLyrics = [];
currentLyricsIsUnsynced = false;
fetchingLyrics = false;
window.lyricsActive = true;
</script>
<script src="/js/lyrics.js"></script>
<script>
window.runLyricsSwrCheck = async function() {
    const out = {};
    try {
        await caches.delete('yt-player-media');
        const track = { id: 'LYRSWR01', title: 'SWR Song', file_path: 'Songs/LYRSWR01.webm' };
        const cleanUrl = window.location.origin + '/Songs/lyrics/LYRSWR01.lrc';

        // Seed stale lyrics under legacy ?v=155 key to verify zero-dot instant load + canonical SWR overwrite
        const mediaCache = await caches.open('yt-player-media');
        await mediaCache.put(cleanUrl + '?v=155', new Response(""" + json.dumps(stale_lrc) + """, {
            status: 200,
            headers: { 'Content-Type': 'text/plain; charset=utf-8' }
        }));

        let seenPlaceholder = false;
        const obs = new MutationObserver(() => {
            if (lyricsContent.querySelector('.lyrics-placeholder')) {
                seenPlaceholder = true;
            }
        });
        obs.observe(lyricsContent, { childList: true, subtree: true });

        await loadLyrics(track);
        out.immediateText = lyricsContent.textContent || '';
        out.placeholderSeenCached = seenPlaceholder;

        // Wait for delayed background SWR response to hot-swap DOM and overwrite CacheStorage
        for (let i = 0; i < 30; i++) {
            if ((lyricsContent.textContent || '').includes('Fresh revalidated lyric line one')) break;
            await new Promise(r => setTimeout(r, 30));
        }
        out.swrUpdatedText = lyricsContent.textContent || '';
        out.placeholderSeenAfterSwr = seenPlaceholder;

        const keys = await mediaCache.keys();
        out.cacheKeys = keys.map(k => k.url);
        const postSwrCached = await mediaCache.match(cleanUrl, { ignoreSearch: true });
        out.postSwrCacheText = postSwrCached ? await postSwrCached.text() : null;

        // Verify resetLyricsForTrackSwitch keeps same-track DOM, clears on track switch, and loadLyrics clears stale DOM synchronously before awaiting
        window.resetLyricsForTrackSwitch(track);
        out.keptSameTrackDom = (lyricsContent.textContent || '').includes('Fresh revalidated lyric line one');
        const trackUncached = { id: 'LYRUNC02', title: 'Uncached Song', file_path: 'Songs/LYRUNC02.webm' };
        window.resetLyricsForTrackSwitch(trackUncached);
        out.clearedOnTrackSwitch = ((lyricsContent.textContent || '') === '' && lyricsContent.children.length === 0);

        // Re-populate with previous track via RAM hit, then call loadLyrics(trackUncached) directly without resetLyricsForTrackSwitch
        await loadLyrics(track);
        out.reloadedPrevTrack = (lyricsContent.textContent || '').includes('Fresh revalidated lyric line one');

        // Verify uncached track clears previous track synchronously and displays '...' placeholder until network finishes
        currentPlaybackSequence += 1;
        seenPlaceholder = false;
        const loadUncachedPromise = loadLyrics(trackUncached);
        out.syncTextRightAfterCall = lyricsContent.textContent || '';
        out.syncClearedBeforeAwait = !out.syncTextRightAfterCall.includes('Fresh revalidated lyric line one');
        await loadUncachedPromise;
        out.placeholderSeenUncached = seenPlaceholder;
        out.uncachedLoadedText = lyricsContent.textContent || '';

        // Populate 200+ cache entries across yt-player-media & yt-player-thumbs, index keys, and verify 0 ignoreSearch scans and <150ms placeholder render on uncached track
        const thumbsCache = await caches.open('yt-player-thumbs');
        await Promise.all([
            ...Array.from({ length: 120 }, (_, idx) => mediaCache.put(`${window.location.origin}/Songs/TRK_${idx}.opus`, new Response('x'))),
            ...Array.from({ length: 120 }, (_, idx) => thumbsCache.put(`${window.location.origin}/Songs/thumbs/TRK_${idx}.webp`, new Response('y')))
        ]);
        await window.refreshCachedAudioUrls();

        let globalCachesMatchCount = 0;
        let ignoreSearchMatchCount = 0;
        const origGlobalMatch = caches.match.bind(caches);
        caches.match = function(...args) {
            globalCachesMatchCount += 1;
            return origGlobalMatch(...args);
        };
        const origProtoMatch = Cache.prototype.match;
        Cache.prototype.match = function(req, opts) {
            if (opts && opts.ignoreSearch) ignoreSearchMatchCount += 1;
            return origProtoMatch.call(this, req, opts);
        };

        const populatedTrackUncached = { id: 'LYRPOP99', title: 'Populated Uncached', file_path: 'Songs/LYRPOP99.webm', lyrics_path: 'Songs/lyrics/LYRPOP99.lrc' };
        let placeholderTimeMs = -1;
        const tStart = performance.now();
        const obsTiming = new MutationObserver(() => {
            if (placeholderTimeMs < 0 && lyricsContent.querySelector('.lyrics-placeholder')) {
                placeholderTimeMs = performance.now() - tStart;
            }
        });
        obsTiming.observe(lyricsContent, { childList: true, subtree: true });
        await loadLyrics(populatedTrackUncached);
        obsTiming.disconnect();

        out.populatedGlobalMatchCount = globalCachesMatchCount;
        out.populatedIgnoreSearchCount = ignoreSearchMatchCount;
        out.populatedPlaceholderMs = placeholderTimeMs;
        out.populatedLoadedText = lyricsContent.textContent || '';
        obs.disconnect();
    } catch (e) {
        out.error = String(e && (e.stack || e));
    }
    await fetch('/__done', { method: 'POST', body: JSON.stringify(out) });
};
setTimeout(() => window.runLyricsSwrCheck(), 20);
</script></body></html>"""

        class LyricsSwrHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                if self.path == '/__done':
                    length = int(self.headers.get('Content-Length') or '0')
                    result_holder['json'] = self.rfile.read(length).decode('utf-8') if length > 0 else '{}'
                    self.send_response(200)
                    self.send_header('Content-Length', '2')
                    self.end_headers()
                    self.wfile.write(b'ok')
                    done_event.set()
                    return
                self.send_response(404)
                self.end_headers()

            def do_GET(self):
                clean = self.path.split('?')[0]
                if self.path == '/lyrics-swr.html':
                    b = harness_html.encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Content-Length', str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if clean.endswith('.lrc'):
                    with req_lock:
                        lrc_reqs.append(self.path)
                    time.sleep(0.12)
                    body = fresh_lrc if 'LYRSWR01' in clean else uncached_lrc
                    b = body.encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/plain; charset=utf-8')
                    self.send_header('Content-Length', str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                fp = YOUTUBE_DIR / clean.lstrip('/')
                if fp.is_file():
                    data = fp.read_bytes()
                    if clean.endswith('.js'):
                        data = data.replace(b'__API_GATEWAY_URL__', b'')
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/javascript')
                    self.send_header('Content-Length', str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response(404)
                self.end_headers()

        class ThreadedSrv(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        srv = ThreadedSrv(('127.0.0.1', 0), LyricsSwrHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as udir:
            proc = None
            try:
                proc = subprocess.Popen(
                    [
                        BROWSER_PATH,
                        '--headless=new',
                        '--disable-gpu',
                        '--no-sandbox',
                        f'--user-data-dir={udir}',
                        f'http://127.0.0.1:{port}/lyrics-swr.html',
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                ok = done_event.wait(timeout=15.0)
            finally:
                if proc is not None and proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                srv.shutdown()
                srv.server_close()

        self.assertTrue(ok, 'Timed out waiting for lyrics SWR Chromium test')
        res = json.loads(result_holder['json'])
        self.assertIsNone(res.get('error'), res)
        self.assertFalse(res['placeholderSeenCached'], res)
        self.assertFalse(res['placeholderSeenAfterSwr'], res)
        self.assertIn('Old stale lyric line number one', res['immediateText'])
        self.assertIn('Fresh revalidated lyric line one', res['swrUpdatedText'])
        self.assertEqual(res['postSwrCacheText'], fresh_lrc)
        self.assertTrue(any('LYRSWR01.lrc?v=155&t=' in p and 'bypass=true' in p for p in lrc_reqs), lrc_reqs)
        self.assertEqual(res['cacheKeys'], [f'http://127.0.0.1:{port}/Songs/lyrics/LYRSWR01.lrc'], res)
        self.assertTrue(res['keptSameTrackDom'], res)
        self.assertTrue(res['clearedOnTrackSwitch'], res)
        self.assertTrue(res['reloadedPrevTrack'], res)
        self.assertTrue(res['syncClearedBeforeAwait'], res)
        self.assertTrue(res['placeholderSeenUncached'], res)
        self.assertIn('Fresh uncached lyric line one', res['uncachedLoadedText'])
        self.assertEqual(res['populatedGlobalMatchCount'], 0, res)
        self.assertEqual(res['populatedIgnoreSearchCount'], 0, res)
        self.assertGreaterEqual(res['populatedPlaceholderMs'], 0, res)
        self.assertLess(res['populatedPlaceholderMs'], 200, res)
        self.assertIn('Fresh uncached lyric line one', res['populatedLoadedText'])

    def test_flash_free_track_switching_and_layout_stability(self):
        """Cached track switches swap in-memory blob URL without display:none blank flash, and uncached switches lock art box and --art-width to avoid layout snaps."""
        if not BROWSER_PATH:
            self.skipTest("Chromium/Edge binary not available")

        import struct
        import tempfile
        import zlib

        def make_solid_png(width=400, height=400, rgb=(48, 128, 210)):
            row = b"\x00" + bytes(rgb) * width
            idat = zlib.compress(row * height, 1)
            def chunk(tag, data):
                return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
            return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")

        png_bytes = make_solid_png(400, 400)
        tracks_db = [
            {
                "id": f"SWI_{i:03d}",
                "title": f"Switch Test Track {i}",
                "channel": f"Artist {i}",
                "duration": "PT3M0S",
                "file_path": f"Gym/SWI_{i:03d}.webm",
                "color": "#336699",
            }
            for i in range(30)
        ]

        def run_viewport_probe(viewport_args, test_mode):
            done_event = threading.Event()
            result_holder = {}

            harness_js = f"""
<script>
window.__testMode = {json.dumps(test_mode)};
window.__runSwitchLayoutProbe = async function() {{
    const out = {{ errors: [] }};
    try {{
        for (let i = 0; i < 80; i++) {{
            if (typeof allDatabases !== 'undefined' && allDatabases['Gym'] && allDatabases['Gym'].length >= 3 && typeof playTrackSelection === 'function') break;
            await new Promise(r => setTimeout(r, 40));
        }}

        const nowPlayingEl = document.getElementById('now-playing');
        const albumArt = document.getElementById('album-art-image');
        const albumArtContainer = document.getElementById('album-art-container');
        const currentTitleEl = document.getElementById('current-title');
        const controlsEl = document.querySelector('.playback-controls');

        if (window.__testMode === 'mobile_expanded' && nowPlayingEl && !nowPlayingEl.classList.contains('expanded')) {{
            nowPlayingEl.classList.add('expanded');
            if (typeof syncArtWidth === 'function') syncArtWidth();
            for (let i = 0; i < 30; i++) {{
                await new Promise(r => setTimeout(r, 30));
                if (Math.abs(nowPlayingEl.getBoundingClientRect().top) <= 1) break;
            }}
            await new Promise(r => setTimeout(r, 120));
            await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        }}

        const measure = () => {{
            const tRect = currentTitleEl ? currentTitleEl.getBoundingClientRect() : {{ y: 0, width: 0 }};
            const cRect = controlsEl ? controlsEl.getBoundingClientRect() : {{ y: 0 }};
            const aRect = albumArtContainer ? albumArtContainer.getBoundingClientRect() : {{ height: 0 }};
            return {{
                artDisp: albumArt ? albumArt.style.display : null,
                artHasSrc: Boolean(albumArt && albumArt.hasAttribute('src')),
                artNaturalW: albumArt ? albumArt.naturalWidth : 0,
                artHeight: aRect.height,
                inlineHeight: albumArtContainer ? albumArtContainer.style.height : '',
                inlineMinHeight: albumArtContainer ? albumArtContainer.style.minHeight : '',
                titleY: tRect.y,
                ctrlY: cRect.y,
                artVar: nowPlayingEl ? nowPlayingEl.style.getPropertyValue('--art-width') : ''
            }};
        }};

        const waitForArtReady = async (expectedSubstr) => {{
            for (let i = 0; i < 60; i++) {{
                if (
                    albumArt &&
                    albumArt.style.display === 'block' &&
                    albumArt.naturalWidth > 0 &&
                    currentTitleEl &&
                    currentTitleEl.textContent.includes(expectedSubstr) &&
                    (!albumArtContainer.style.minHeight)
                ) break;
                await new Promise(r => setTimeout(r, 30));
            }}
            await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        }};

        // Warm track 1 into thumbCache first, then return to track 0
        await playTrackSelection('Gym', 1, false);
        await waitForArtReady('Switch Test Track 1');
        await playTrackSelection('Gym', 0, false);
        await waitForArtReady('Switch Test Track 0');

        const beforeCached = measure();
        const cachedFlashFrames = [];
        const artObserver = new MutationObserver(() => {{
            cachedFlashFrames.push(measure());
        }});
        if (albumArt) {{
            artObserver.observe(albumArt, {{ attributes: true, attributeFilter: ['style', 'src'] }});
        }}

        document.getElementById('btn-next').click();
        const t0Cached = measure();
        await new Promise(r => requestAnimationFrame(r));
        const tRafCached = measure();
        await waitForArtReady('Switch Test Track 1');
        artObserver.disconnect();
        const tAfterCached = measure();

        out.beforeCached = beforeCached;
        out.t0Cached = t0Cached;
        out.tRafCached = tRafCached;
        out.tAfterCached = tAfterCached;
        out.cachedFlashFrames = cachedFlashFrames;

        // Now test switching to uncached off-viewport SWI_025 (server delays artwork response 220ms)
        const beforeUncached = measure();
        playTrackSelection('Gym', 25, false);
        const t0Uncached = measure();
        await new Promise(r => setTimeout(r, 60));
        const tMidUncached = measure();
        await waitForArtReady('Switch Test Track 25');
        const tAfterUncached = measure();

        out.beforeUncached = beforeUncached;
        out.t0Uncached = t0Uncached;
        out.tMidUncached = tMidUncached;
        out.tAfterUncached = tAfterUncached;

        if (window.__testMode === 'mobile_expanded') {{
            // Ensure clearing lock on collapse & thumbnails disabled works
            nowPlayingEl.classList.remove('expanded');
            if (typeof syncArtWidth === 'function') syncArtWidth();
            await new Promise(r => requestAnimationFrame(r));
            out.collapsedInlineMinHeight = albumArtContainer ? albumArtContainer.style.minHeight : null;
            out.collapsedArtVar = nowPlayingEl ? nowPlayingEl.style.getPropertyValue('--art-width') : null;
        }}
    }} catch (err) {{
        out.errors.push(String(err && (err.stack || err.message || err)));
    }}
    await fetch('/__done', {{ method: 'POST', body: JSON.stringify(out) }});
}};
window.addEventListener('load', () => setTimeout(window.__runSwitchLayoutProbe, 120));
</script>
</body>
"""

            index_html = (YOUTUBE_DIR / "index.html").read_text(encoding="utf-8").replace("</body>", harness_js)

            class SwitchProbeHandler(http.server.BaseHTTPRequestHandler):
                def log_message(self, format, *args):
                    return

                def do_POST(self):
                    if self.path == '/__done':
                        length = int(self.headers.get('Content-Length') or '0')
                        result_holder['json'] = self.rfile.read(length).decode('utf-8') if length > 0 else '{}'
                        self.send_response(200)
                        self.send_header('Content-Length', '2')
                        self.end_headers()
                        self.wfile.write(b'ok')
                        done_event.set()
                        return
                    self.send_response(404)
                    self.end_headers()

                def do_GET(self):
                    clean = self.path.split('?')[0]
                    if clean in ('/', '/index.html', '/switch-probe.html'):
                        b = index_html.encode('utf-8')
                        self.send_response(200)
                        self.send_header('Content-Type', 'text/html; charset=utf-8')
                        self.send_header('Content-Length', str(len(b)))
                        self.end_headers()
                        self.wfile.write(b)
                        return
                    if clean == '/sw.js':
                        b = b'self.addEventListener("fetch", () => {});'
                        self.send_response(200)
                        self.send_header('Content-Type', 'application/javascript')
                        self.send_header('Content-Length', str(len(b)))
                        self.end_headers()
                        self.wfile.write(b)
                        return
                    if clean == '/Gym/_Playlist_Database.json':
                        b = json.dumps(tracks_db).encode('utf-8')
                        self.send_response(200)
                        self.send_header('Content-Type', 'application/json')
                        self.send_header('Content-Length', str(len(b)))
                        self.end_headers()
                        self.wfile.write(b)
                        return
                    if clean.endswith('/_Playlist_Database.json'):
                        b = b'[]'
                        self.send_response(200)
                        self.send_header('Content-Type', 'application/json')
                        self.send_header('Content-Length', str(len(b)))
                        self.end_headers()
                        self.wfile.write(b)
                        return
                    if clean.endswith('.webp'):
                        if 'SWI_025' in clean:
                            time.sleep(0.22)
                        self.send_response(200)
                        self.send_header('Content-Type', 'image/png')
                        self.send_header('Content-Length', str(len(png_bytes)))
                        self.end_headers()
                        self.wfile.write(png_bytes)
                        return
                    if clean.endswith('.webm'):
                        done_event.wait(timeout=2.5)
                        self.send_response(200)
                        self.send_header('Content-Type', 'audio/webm')
                        self.send_header('Content-Length', '0')
                        self.end_headers()
                        return
                    fp = YOUTUBE_DIR / clean.lstrip('/')
                    if fp.is_file():
                        data = fp.read_bytes()
                        if clean.endswith('.js'):
                            data = data.replace(b'__API_GATEWAY_URL__', b'')
                        ctype = 'text/css' if clean.endswith('.css') else ('application/javascript' if clean.endswith('.js') else ('image/png' if clean.endswith('.png') else 'application/octet-stream'))
                        self.send_response(200)
                        self.send_header('Content-Type', ctype)
                        self.send_header('Content-Length', str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                    self.send_response(404)
                    self.end_headers()

            class ThreadedSrv(socketserver.ThreadingMixIn, http.server.HTTPServer):
                daemon_threads = True
                allow_reuse_address = True

            srv = ThreadedSrv(('127.0.0.1', 0), SwitchProbeHandler)
            port = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as udir:
                proc = None
                try:
                    proc = subprocess.Popen(
                        [
                            BROWSER_PATH,
                            '--headless=new',
                            '--disable-gpu',
                            '--no-sandbox',
                            *viewport_args,
                            f'--user-data-dir={udir}',
                            f'http://127.0.0.1:{port}/switch-probe.html',
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    ok = done_event.wait(timeout=25.0)
                finally:
                    if proc is not None and proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                    srv.shutdown()
                    srv.server_close()

            self.assertTrue(ok, f'Timed out waiting for switch layout probe ({test_mode})')
            res = json.loads(result_holder['json'])
            self.assertEqual(res.get('errors'), [], res)
            return res

        for vp_args, mode in [
            (['--window-size=1280,800'], 'desktop'),
            (['--window-size=412,915'], 'mobile_expanded'),
        ]:
            res = run_viewport_probe(vp_args, mode)
            # 1. Cached switch must NEVER blank out display or clear src across any mutation / rAF
            for snap_name in ('beforeCached', 't0Cached', 'tRafCached', 'tAfterCached'):
                self.assertEqual(res[snap_name]['artDisp'], 'block', (mode, snap_name, res[snap_name]))
                self.assertTrue(res[snap_name]['artHasSrc'], (mode, snap_name, res[snap_name]))
            for mut_snap in res['cachedFlashFrames']:
                self.assertEqual(mut_snap['artDisp'], 'block', (mode, 'mutation', mut_snap))
                self.assertTrue(mut_snap['artHasSrc'], (mode, 'mutation', mut_snap))
            self.assertLessEqual(abs(res['t0Cached']['titleY'] - res['beforeCached']['titleY']), 1.0, (mode, res))
            self.assertLessEqual(abs(res['tRafCached']['ctrlY'] - res['beforeCached']['ctrlY']), 1.0, (mode, res))
            self.assertEqual(res['t0Cached']['artVar'], res['beforeCached']['artVar'], (mode, res))

            # 2. Uncached switch hides img cleanly mid-flight while locking box height and --art-width (0px jump)
            self.assertEqual(res['tMidUncached']['artDisp'], 'none', (mode, res['tMidUncached']))
            self.assertFalse(res['tMidUncached']['artHasSrc'], (mode, res['tMidUncached']))
            self.assertGreaterEqual(res['tMidUncached']['artHeight'], res['beforeUncached']['artHeight'] - 1.0, (mode, res))
            self.assertLessEqual(abs(res['tMidUncached']['titleY'] - res['beforeUncached']['titleY']), 1.0, (mode, res))
            self.assertLessEqual(abs(res['tMidUncached']['ctrlY'] - res['beforeUncached']['ctrlY']), 1.0, (mode, res))
            self.assertEqual(res['tMidUncached']['artVar'], res['beforeUncached']['artVar'], (mode, res))

            # 3. Post-load clears inline height lock cleanly and maintains layout coordinates
            self.assertEqual(res['tAfterUncached']['artDisp'], 'block', (mode, res['tAfterUncached']))
            self.assertEqual(res['tAfterUncached']['inlineHeight'], '', (mode, res['tAfterUncached']))
            self.assertEqual(res['tAfterUncached']['inlineMinHeight'], '', (mode, res['tAfterUncached']))
            self.assertLessEqual(abs(res['tAfterUncached']['titleY'] - res['beforeUncached']['titleY']), 1.0, (mode, res))
            self.assertLessEqual(abs(res['tAfterUncached']['ctrlY'] - res['beforeUncached']['ctrlY']), 1.0, (mode, res))
            if mode == 'mobile_expanded':
                self.assertEqual(res['collapsedInlineMinHeight'], '', res)
                self.assertEqual(res['collapsedArtVar'], '', res)

    def test_cold_start_single_click_play_pause_synchronization(self):
        """Cold-start single click on #btn-play-pause deterministically triggers Pause without requiring a double-click across buffering, pending play() promises, and mount desync."""
        if not BROWSER_PATH:
            self.skipTest("Chromium/Edge binary not available")

        import tempfile

        done_event = threading.Event()
        result_holder = {}
        tracks_db = [
            {
                "id": "CS_000",
                "title": "Cold Start Song Zero",
                "channel": "Artist CS",
                "duration": "PT3M0S",
                "file_path": "Gym/CS_000.webm",
                "color": "#336699",
            },
            {
                "id": "CS_001",
                "title": "Cold Start Song One",
                "channel": "Artist CS2",
                "duration": "PT3M0S",
                "file_path": "Gym/CS_001.webm",
                "color": "#336699",
            },
        ]

        harness_js = """
<script>
window.__runColdStartPlayPauseCheck = async function() {
    const out = { errors: [] };
    try {
        for (let i = 0; i < 80; i++) {
            if (typeof allDatabases !== 'undefined' && allDatabases['Gym'] && allDatabases['Gym'].length >= 2 && typeof playTrackSelection === 'function') break;
            await new Promise(r => setTimeout(r, 40));
        }

        const btn = document.getElementById('btn-play-pause');
        const iconPlay = document.getElementById('icon-play');
        const iconPause = document.getElementById('icon-pause');
        const activeEl = audioPlayer.active || audioPlayer;

        // Case 1: Cold start starts buffering a track (`switching: true`, `activeEl.paused: true`, `wasPausedByUser: false`)
        // First single click on #btn-play-pause MUST trigger pause intent immediately.
        let playCallsCase1 = 0;
        const origPlay1 = activeEl.play.bind(activeEl);
        activeEl.play = function() {
            playCallsCase1++;
            return origPlay1();
        };

        playTrackSelection('Gym', 0, false);
        await new Promise(r => setTimeout(r, 20));
        out.case1BeforeClickSwitching = Boolean(audioPlayer.switching || audioPlayer._playPending);
        out.case1BeforeClickUiIsPause = Boolean(iconPause.style.display === 'block');

        btn.click();
        out.case1SingleClickPaused = Boolean(window.wasPausedByUser);
        out.case1SingleClickIconPlay = Boolean(iconPlay.style.display === 'block' && iconPause.style.display === 'none');
        await new Promise(r => setTimeout(r, 120));
        out.case1StayedPaused = Boolean(window.wasPausedByUser);
        out.case1PlayCalls = playCallsCase1;
        activeEl.play = origPlay1;

        // Case 2: Cold start pending active.play() Promise race (`active.paused === true` while play() Promise unresolved)
        let resolvePendingPlay = null;
        let rejectPendingPlay = null;
        let pauseCallsCase2 = 0;
        const origPlay2 = activeEl.play;
        const origPause2 = activeEl.pause;
        activeEl.play = function() {
            return new Promise((res, rej) => {
                resolvePendingPlay = res;
                rejectPendingPlay = rej;
            });
        };
        activeEl.pause = function() {
            pauseCallsCase2++;
            if (rejectPendingPlay) {
                const fn = rejectPendingPlay;
                rejectPendingPlay = null;
                resolvePendingPlay = null;
                const abortErr = new Error('The play() request was interrupted by a call to pause().');
                abortErr.name = 'AbortError';
                fn(abortErr);
            }
            return origPause2.apply(this, arguments);
        };

        audioPlayer._currentUrl = window.location.origin + '/Gym/CS_001.webm';
        audioPlayer.switching = false;
        audioPlayer._preventAutoplay = true;
        window.wasPausedByUser = true;
        window.reconcileInitialPlayPauseState();
        out.case2MountIconPlay = Boolean(iconPlay.style.display === 'block');

        // Click #1: Play -> starts pending promise (`activeEl.paused` still true)
        btn.click();
        out.case2AfterPlayClickIntent = Boolean(!window.wasPausedByUser && audioPlayer._playPending);
        out.case2AfterPlayClickIconPause = Boolean(iconPause.style.display === 'block');

        // Click #2 (single Pause click while promise STILL pending & activeEl.paused === true): MUST pause immediately
        btn.click();
        await new Promise(r => setTimeout(r, 20));
        out.case2AfterSinglePauseClick = Boolean(window.wasPausedByUser && !audioPlayer._playPending);
        out.case2PauseCalls = pauseCallsCase2;
        out.case2IconPlayVisible = Boolean(iconPlay.style.display === 'block');

        // Immediate re-play click after stale AbortError rejection MUST stay playing
        btn.click();
        await new Promise(r => setTimeout(r, 20));
        out.case2ReplayNotRolledBack = Boolean(!window.wasPausedByUser && iconPause.style.display === 'block');

        activeEl.play = origPlay2;
        activeEl.pause = origPause2;

        // Case 3: Mount reconciliation when active <audio> is playing despite stale wasPausedByUser=true
        let pauseCallsCase3 = 0;
        const origPause3 = activeEl.pause;
        let fakePaused = false;
        Object.defineProperty(activeEl, 'paused', {
            configurable: true,
            get: () => fakePaused
        });
        activeEl.pause = function() {
            pauseCallsCase3++;
            fakePaused = true;
            return origPause3.apply(this, arguments);
        };
        window.wasPausedByUser = true;
        window.reconcileInitialPlayPauseState();
        out.case3ReconciledPlaying = Boolean(!window.wasPausedByUser && iconPause.style.display === 'block');
        btn.click();
        out.case3FirstClickPaused = Boolean(window.wasPausedByUser && pauseCallsCase3 >= 1 && iconPlay.style.display === 'block');
        activeEl.pause = origPause3;
    } catch (err) {
        out.errors.push(String(err && (err.stack || err.message || err)));
    }
    await fetch('/__done', { method: 'POST', body: JSON.stringify(out) });
};
window.addEventListener('load', () => setTimeout(window.__runColdStartPlayPauseCheck, 120));
</script>
</body>
"""

        index_html = (YOUTUBE_DIR / "index.html").read_text(encoding="utf-8").replace("</body>", harness_js)

        class ColdStartHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                if self.path == '/__done':
                    length = int(self.headers.get('Content-Length') or '0')
                    result_holder['json'] = self.rfile.read(length).decode('utf-8') if length > 0 else '{}'
                    self.send_response(200)
                    self.send_header('Content-Length', '2')
                    self.end_headers()
                    self.wfile.write(b'ok')
                    done_event.set()
                    return
                self.send_response(404)
                self.end_headers()

            def do_GET(self):
                clean = self.path.split('?')[0]
                if clean == '/cold-start-pp.html':
                    b = index_html.encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Content-Length', str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if clean == '/sw.js':
                    b = b'self.addEventListener("fetch", () => {});'
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/javascript')
                    self.send_header('Content-Length', str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if clean == '/Gym/_Playlist_Database.json':
                    b = json.dumps(tracks_db).encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if clean.endswith('/_Playlist_Database.json'):
                    b = b'[]'
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if clean.endswith('.webm'):
                    time.sleep(0.08)
                    payload = b'\x1aE\xdf\xa3' + (b'\x00' * 1024)
                    self.send_response(200)
                    self.send_header('Content-Type', 'audio/webm')
                    self.send_header('Content-Length', str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                fp = YOUTUBE_DIR / clean.lstrip('/')
                if fp.is_file():
                    data = fp.read_bytes()
                    if clean.endswith('.js'):
                        data = data.replace(b'__API_GATEWAY_URL__', b'')
                    ctype = 'text/css' if clean.endswith('.css') else ('application/javascript' if clean.endswith('.js') else ('image/png' if clean.endswith('.png') else 'application/octet-stream'))
                    self.send_response(200)
                    self.send_header('Content-Type', ctype)
                    self.send_header('Content-Length', str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response(204)
                self.end_headers()

        class ThreadedSrv(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        srv = ThreadedSrv(('127.0.0.1', 0), ColdStartHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as udir:
            proc = None
            try:
                proc = subprocess.Popen(
                    [
                        BROWSER_PATH,
                        '--headless=new',
                        '--disable-gpu',
                        '--no-sandbox',
                        '--window-size=412,915',
                        f'--user-data-dir={udir}',
                        f'http://127.0.0.1:{port}/cold-start-pp.html',
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                ok = done_event.wait(timeout=20.0)
            finally:
                if proc is not None and proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                srv.shutdown()
                srv.server_close()

        self.assertTrue(ok, 'Timed out waiting for cold-start Play/Pause Chromium test')
        res = json.loads(result_holder['json'])
        self.assertEqual(res.get('errors'), [], res)
        self.assertTrue(res['case1BeforeClickSwitching'], res)
        self.assertTrue(res['case1BeforeClickUiIsPause'], res)
        self.assertTrue(res['case1SingleClickPaused'], res)
        self.assertTrue(res['case1SingleClickIconPlay'], res)
        self.assertTrue(res['case1StayedPaused'], res)
        self.assertEqual(res['case1PlayCalls'], 0, res)
        self.assertTrue(res['case2MountIconPlay'], res)
        self.assertTrue(res['case2AfterPlayClickIntent'], res)
        self.assertTrue(res['case2AfterPlayClickIconPause'], res)
        self.assertTrue(res['case2AfterSinglePauseClick'], res)
        self.assertGreaterEqual(res['case2PauseCalls'], 1, res)
        self.assertTrue(res['case2IconPlayVisible'], res)
        self.assertTrue(res['case2ReplayNotRolledBack'], res)
        self.assertTrue(res['case3ReconciledPlaying'], res)
        self.assertTrue(res['case3FirstClickPaused'], res)


if __name__ == "__main__":
    unittest.main()
