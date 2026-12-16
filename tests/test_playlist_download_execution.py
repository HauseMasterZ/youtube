import base64
import hashlib
import http.server
import json
import os
import re
import shutil
import socket
import socketserver
import struct
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.request
import zlib
from pathlib import Path

BROWSER_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\EdgeCore\154.0.4258.53\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\EdgeCore\152.0.4191.66\msedge.exe",
    shutil.which("google-chrome"),
    shutil.which("chromium"),
    shutil.which("chromium-browser"),
    shutil.which("msedge"),
    os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
]
BROWSER_PATH = next((p for p in BROWSER_CANDIDATES if p and os.path.exists(p)), None)

YOUTUBE_DIR = Path(__file__).resolve().parent.parent


def make_png_bytes(width: int, height: int) -> bytes:
    raw_row = b"\x00" + (b"\x40\x88\xdd" * width)
    raw = raw_row * height

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b"")


def cdp_eval(ws_url: str, expression: str, timeout: float = 15.0):
    """Evaluate an async JS expression over CDP using stdlib TCP/RFC6455 WebSocket."""
    m = re.match(r"^ws://([^:/]+):(\d+)(/.*)$", ws_url)
    if not m:
        raise RuntimeError(f"Unexpected ws_url: {ws_url}")
    host, port, path = m.group(1), int(m.group(2)), m.group(3)

    sock = socket.create_connection((host, port), timeout=timeout)
    try:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        sock.sendall(req)

        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket handshake closed")
            buf += chunk
        hdr_end = buf.index(b"\r\n\r\n") + 4
        extra = buf[hdr_end:]

        def send_text(text: str):
            data = text.encode("utf-8")
            mask = os.urandom(4)
            length = len(data)
            header = bytearray([0x81])
            if length < 126:
                header.append(0x80 | length)
            elif length < 65536:
                header.append(0x80 | 126)
                header.extend(struct.pack("!H", length))
            else:
                header.append(0x80 | 127)
                header.extend(struct.pack("!Q", length))
            header.extend(mask)
            masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            sock.sendall(bytes(header) + masked)

        def recv_exact(n: int) -> bytes:
            nonlocal extra
            while len(extra) < n:
                chunk = sock.recv(65536)
                if not chunk:
                    raise RuntimeError("WebSocket EOF")
                extra += chunk
            out_b, extra = extra[:n], extra[n:]
            return out_b

        def recv_msg() -> str:
            fragments = []
            while True:
                b1, b2 = recv_exact(2)
                fin = (b1 & 0x80) != 0
                opcode = b1 & 0x0F
                masked = (b2 & 0x80) != 0
                length = b2 & 0x7F
                if length == 126:
                    length = struct.unpack("!H", recv_exact(2))[0]
                elif length == 127:
                    length = struct.unpack("!Q", recv_exact(8))[0]
                mask = recv_exact(4) if masked else b""
                payload = recv_exact(length)
                if masked:
                    payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
                if opcode == 0x8:
                    raise RuntimeError("WebSocket closed")
                if opcode == 0x9:
                    continue
                fragments.append(payload)
                if fin and opcode in (0x1, 0x0):
                    return b"".join(fragments).decode("utf-8")

        send_text(json.dumps({
            "id": 1,
            "method": "Runtime.evaluate",
            "params": {
                "expression": expression,
                "awaitPromise": True,
                "returnByValue": True,
            },
        }))
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = json.loads(recv_msg())
            if msg.get("id") == 1:
                return msg
        raise TimeoutError("Timed out waiting for CDP Runtime.evaluate")
    finally:
        sock.close()


class TestPlaylistDownloadExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playback_content = (YOUTUBE_DIR / "js" / "playback.js").read_text(encoding="utf-8")
        cls.main_content = (YOUTUBE_DIR / "js" / "main.js").read_text(encoding="utf-8")
        cls.test_content = Path(__file__).read_text(encoding="utf-8")

    def test_zero_emojis_and_lf(self):
        emoji_re = re.compile(
            r"[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]",
            flags=re.UNICODE,
        )
        for name, content in [
            ("playback.js", self.playback_content),
            ("main.js", self.main_content),
            ("test_playlist_download_execution.py", self.test_content),
        ]:
            self.assertEqual(emoji_re.findall(content), [], f"Found emojis in {name}")
        for p in [YOUTUBE_DIR / "js" / "playback.js", YOUTUBE_DIR / "js" / "main.js", Path(__file__)]:
            self.assertNotIn(b"\r\n", p.read_bytes(), f"Found CRLF in {p.name}")

    def test_download_active_playlist_declares_btn_and_validates_length(self):
        fn_match = re.search(r"async function downloadActivePlaylist\s*\(\)\s*\{([\s\S]*?)\n    \}", self.playback_content)
        self.assertIsNotNone(fn_match)
        fn_body = fn_match.group(1)
        self.assertRegex(
            fn_body,
            r'\bconst\s+btn\s*=\s*document\.getElementById\(\s*[\'"]btn-download-playlist[\'"]\s*\)',
            "downloadActivePlaylist must declare btn before updateDownloadProgressUI references it",
        )
        self.assertIn("Truncated audio response", fn_body)

    def test_chromium_download_button_downloads_all_tracks_into_cache(self):
        if not BROWSER_PATH:
            self.skipTest("No Chromium binary available for browser integration test")

        png_480 = make_png_bytes(480, 480)
        audio_payload = b"OggS" + (b"\x01\x02\x03\x04" * 2048)
        tracks = [
            ["DL000000001", "First Download Song", "Artist One", "PT0M1S", "DL000000001.webm", "#2a93cb"],
            ["DL000000002", "Second Download Song", "Artist Two", "PT0M1S", "DL000000002.webm", "#446688"],
            ["DL000000003", "Third Download Song", "Artist Three", "PT0M1S", "DL000000003.webm", "#884466"],
        ]
        attempt_counts = {}
        concurrency_lock = threading.Lock()
        concurrency_state = {"active": 0, "max_active": 0}

        class MockHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_GET(self):
                path = self.path.split("?")[0]
                is_media_asset = path.endswith((".webm", ".opus", ".webp", ".png", ".lrc")) and not path.startswith("/assets/")
                if is_media_asset:
                    with concurrency_lock:
                        concurrency_state["active"] += 1
                        if concurrency_state["active"] > concurrency_state["max_active"]:
                            concurrency_state["max_active"] = concurrency_state["active"]
                try:
                    if path == "/test.html":
                        body = test_html.encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    if path == "/Driving/_Playlist_Database.json":
                        body = json.dumps(tracks).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    if path.endswith("/_Playlist_Database.json"):
                        body = json.dumps([]).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    if path.endswith(".webm") or path.endswith(".opus"):
                        attempt_counts[path] = attempt_counts.get(path, 0) + 1
                        if "DL000000002" in path and attempt_counts[path] == 1:
                            self.send_response(503)
                            self.end_headers()
                            return
                        time.sleep(0.08)
                        self.send_response(200)
                        self.send_header("Content-Type", "audio/webm")
                        self.send_header("Content-Length", str(len(audio_payload)))
                        self.end_headers()
                        self.wfile.write(audio_payload)
                        return
                    if path.endswith(".webp") or path.endswith(".png"):
                        if not path.startswith("/assets/"):
                            time.sleep(0.08)
                        self.send_response(200)
                        self.send_header("Content-Type", "image/png")
                        self.send_header("Content-Length", str(len(png_480)))
                        self.end_headers()
                        self.wfile.write(png_480)
                        return
                    if path.endswith(".lrc"):
                        time.sleep(0.08)
                        lrc = b"[00:00.10] Sample lyric line\n"
                        self.send_response(200)
                        self.send_header("Content-Type", "text/plain; charset=utf-8")
                        self.send_header("Content-Length", str(len(lrc)))
                        self.end_headers()
                        self.wfile.write(lrc)
                        return
                    if path.startswith("/css/") or path.startswith("/js/") or path.startswith("/assets/"):
                        rel = path.lstrip("/")
                        fp = YOUTUBE_DIR / rel
                        if fp.is_file():
                            data = fp.read_bytes()
                            if rel == "js/utils.js":
                                text = data.decode("utf-8").replace(
                                    "__API_GATEWAY_URL__",
                                    f"http://127.0.0.1:{server.server_address[1]}",
                                )
                                data = text.encode("utf-8")
                            elif rel == "js/state.js":
                                text = data.decode("utf-8").replace(
                                    "let thumbsDisabled = getStoredSetting('yt_thumbs_disabled', isMobileDevice);",
                                    "let thumbsDisabled = false;",
                                )
                                data = text.encode("utf-8")
                            ctype = (
                                "text/css" if rel.endswith(".css")
                                else ("application/javascript" if rel.endswith(".js") else "image/png")
                            )
                            self.send_response(200)
                            self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") or "javascript" in ctype else ""))
                            self.send_header("Content-Length", str(len(data)))
                            self.end_headers()
                            self.wfile.write(data)
                            return
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                finally:
                    if is_media_asset:
                        with concurrency_lock:
                            concurrency_state["active"] -= 1

        index_html = (YOUTUBE_DIR / "index.html").read_text(encoding="utf-8")
        harness = """
        <script>
        window.__pageErrors = [];
        window.__consoleWarns = [];
        const _origWarn = console.warn;
        console.warn = (...args) => { window.__consoleWarns.push(args.map(String).join(' ')); return _origWarn.apply(console, args); };
        window.addEventListener('error', (e) => {
            window.__pageErrors.push(String((e.error && e.error.message) || e.message || e));
        });
        window.addEventListener('unhandledrejection', (e) => {
            window.__pageErrors.push(String((e.reason && (e.reason.stack || e.reason.message)) || e.reason || e));
        });
        window.__runDownloadIntegration = async function() {
            const out = { errors: [], pageErrors: window.__pageErrors, consoleWarns: window.__consoleWarns };
            try {
                for (let i = 0; i < 60; i++) {
                    if (typeof allDatabases !== 'undefined' && allDatabases['Driving'] && allDatabases['Driving'].length > 0 && typeof loadPlaylist === 'function') break;
                    await new Promise(r => setTimeout(r, 50));
                }
                const plSel = document.getElementById('playlist-select');
                plSel.value = 'Driving';
                if (typeof loadPlaylist === 'function') {
                    await loadPlaylist('Driving');
                }
                await new Promise(r => setTimeout(r, 150));

                const btn = document.getElementById('btn-download-playlist');
                const toast = document.getElementById('download-toast');
                const toastText = document.getElementById('download-toast-text');
                btn.click();

                let sawVerified = false;
                let sawActive = false;
                let finalToast = '';
                const iconActive = document.getElementById('icon-download-active');
                for (let i = 0; i < 50; i++) {
                    await new Promise(r => setTimeout(r, 150));
                    const curTxt = toastText ? toastText.textContent : '';
                    if (curTxt) finalToast = curTxt;
                    const isActive = iconActive && iconActive.style.display === 'block';
                    if (isActive) sawActive = true;
                    if (curTxt.includes('verified')) {
                        sawVerified = true;
                        break;
                    }
                    if (sawActive && !isActive && toast && toast.style.display === 'none') {
                        break;
                    }
                    if (!isActive && curTxt.includes('failed')) {
                        break;
                    }
                }
                const mediaCache = await caches.open('yt-player-media');
                const thumbsCache = await caches.open('yt-player-thumbs');
                const mediaKeys = (await mediaCache.keys()).map(k => k.url);
                const thumbKeys = (await thumbsCache.keys()).map(k => k.url);

                out.sawVerified = sawVerified;
                out.sawActive = sawActive;
                out.finalToast = finalToast;
                out.toastVisible = toast ? (toast.style.display !== 'none') : false;
                out.audioKeysCount = mediaKeys.filter(u => u.endsWith('.webm')).length;
                out.lrcKeysCount = mediaKeys.filter(u => u.endsWith('.lrc')).length;
                out.thumbKeysCount = thumbKeys.length;
                out.cachedAudioSetSize = window.cachedAudioUrlSet ? window.cachedAudioUrlSet.size : 0;
                out.btnTitle = btn ? btn.title : null;
                out.iconDoneVisible = document.getElementById('icon-download-done')?.style.display;
            } catch (err) {
                out.errors.push(String(err && (err.stack || err.message || err)));
            }
            return out;
        };
        </script>
        </body>
        """
        test_html = index_html.replace("</body>", harness)

        class ReusableTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            allow_reuse_address = True

        server = ReusableTCPServer(("127.0.0.1", 0), MockHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            # Pick a free port for CDP remote debugging
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", 0))
                cdp_port = s.getsockname()[1]

            url = f"http://127.0.0.1:{server.server_address[1]}/test.html"
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as udir:
                proc = subprocess.Popen(
                    [
                        BROWSER_PATH,
                        "--headless=new",
                        "--disable-gpu",
                        "--no-sandbox",
                        "--disable-extensions",
                        "--window-size=412,915",
                        f"--remote-debugging-port={cdp_port}",
                        "--remote-allow-origins=*",
                        f"--user-data-dir={udir}",
                        url,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                try:
                    ws_url = None
                    deadline = time.time() + 10.0
                    while time.time() < deadline:
                        try:
                            targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=2).read())
                            page = next((t for t in targets if t.get("type") == "page" and "test.html" in t.get("url", "")), None)
                            if page and page.get("webSocketDebuggerUrl"):
                                ws_url = page["webSocketDebuggerUrl"]
                                break
                        except Exception:
                            pass
                        time.sleep(0.1)
                    self.assertIsNotNone(ws_url, "Timed out waiting for CDP page target")

                    # Wait until window.__runDownloadIntegration is defined
                    for _ in range(40):
                        ready = cdp_eval(ws_url, "typeof window.__runDownloadIntegration === 'function'")
                        if (ready.get("result") or {}).get("result", {}).get("value") is True:
                            break
                        time.sleep(0.1)

                    eval_msg = cdp_eval(ws_url, "window.__runDownloadIntegration()", timeout=20.0)
                    res = (eval_msg.get("result") or {}).get("result", {}).get("value")
                    if res is None:
                        self.fail(f"CDP eval did not return dict value: {eval_msg}")
                finally:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
        finally:
            server.shutdown()
            server.server_close()

        self.assertIsInstance(res, dict, f"Unexpected CDP result: {res}")
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["pageErrors"], [])
        self.assertEqual(res["consoleWarns"], [])
        self.assertTrue(res["sawVerified"], f"Download did not complete verification: {res}")
        self.assertEqual(res["audioKeysCount"], 3, f"Expected all 3 tracks downloaded: {res}")
        self.assertEqual(res["lrcKeysCount"], 3, f"Expected all 3 lyrics downloaded: {res}")
        self.assertEqual(res["thumbKeysCount"], 3, f"Expected all 3 thumbnails downloaded: {res}")
        self.assertGreater(res["cachedAudioSetSize"], 0)
        self.assertIn("3/3", res["finalToast"])
        self.assertGreaterEqual(concurrency_state["max_active"], 3, f"Expected parallel batch fetches, max_active={concurrency_state['max_active']}")
        self.assertLessEqual(concurrency_state["max_active"], 5, f"Concurrency exceeded bounded cap: {concurrency_state['max_active']}")

    def test_chromium_composite_completeness_delta_hydration_and_tombstones(self):
        """Enforces Audio && Thumbnail && LRC predicate, delta hydration on partial cache hits, 503 failure blocking false 'done', and 404/null tombstone idempotency."""
        if not BROWSER_PATH:
            self.skipTest("No Chromium binary available for browser integration test")

        png_480 = make_png_bytes(480, 480)
        audio_payload = b"OggS" + (b"\x05\x06\x07\x08" * 2048)
        db_items = [
            {
                "id": "CMP001",
                "title": "Partial Track One",
                "channel": "Artist One",
                "duration": "PT0M1S",
                "file_path": "Driving/CMP001.webm",
                "color": "#2a93cb",
                "thumbnail_path": "Driving/thumbs/CMP001.webp",
            },
            {
                "id": "CMP002",
                "title": "Tombstone Track Two",
                "channel": "Artist Two",
                "duration": "PT0M1S",
                "file_path": "Driving/CMP002.webm",
                "color": "#446688",
            },
        ]
        server_state = {"thumb_mode": "503", "req_counts": {}, "checkpoints": {}}
        state_lock = threading.Lock()

        class CompositeHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                if self.path == "/__set_thumb_ok":
                    with state_lock:
                        server_state["thumb_mode"] = "200"
                elif self.path.startswith("/__checkpoint/"):
                    tag = self.path.split("/__checkpoint/", 1)[1]
                    with state_lock:
                        server_state["checkpoints"][tag] = dict(server_state["req_counts"])
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/test.html":
                    body = test_html.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if path == "/Driving/_Playlist_Database.json":
                    body = json.dumps(db_items).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if path.endswith("/_Playlist_Database.json"):
                    body = json.dumps([]).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                with state_lock:
                    server_state["req_counts"][path] = server_state["req_counts"].get(path, 0) + 1
                    thumb_mode = server_state["thumb_mode"]

                if path.endswith("CMP001.webm") or path.endswith("CMP002.webm"):
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/webm")
                    self.send_header("Content-Length", str(len(audio_payload)))
                    self.end_headers()
                    self.wfile.write(audio_payload)
                    return
                if path.endswith("CMP001.webp"):
                    if thumb_mode == "503":
                        self.send_response(503)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(png_480)))
                    self.end_headers()
                    self.wfile.write(png_480)
                    return
                if path.endswith("CMP002.webp"):
                    # Upstream 404 thumbnail tombstone test
                    self.send_response(404)
                    self.end_headers()
                    return
                if path.endswith(".lrc"):
                    if "CMP001" in path:
                        lrc = b"[00:01.00] Composite lyric ok\n"
                        self.send_response(200)
                        self.send_header("Content-Type", "text/plain; charset=utf-8")
                        self.send_header("Content-Length", str(len(lrc)))
                        self.end_headers()
                        self.wfile.write(lrc)
                        return
                    self.send_response(404)
                    self.end_headers()
                    return
                if path.startswith("/css/") or path.startswith("/js/") or path.startswith("/assets/"):
                    rel = path.lstrip("/")
                    fp = YOUTUBE_DIR / rel
                    if fp.is_file():
                        data = fp.read_bytes()
                        if rel == "js/utils.js":
                            text = data.decode("utf-8").replace(
                                "__API_GATEWAY_URL__",
                                f"http://127.0.0.1:{server.server_address[1]}",
                            )
                            data = text.encode("utf-8")
                        elif rel == "js/state.js":
                            text = data.decode("utf-8").replace(
                                "let thumbsDisabled = getStoredSetting('yt_thumbs_disabled', isMobileDevice);",
                                "let thumbsDisabled = false;",
                            )
                            data = text.encode("utf-8")
                        ctype = (
                            "text/css" if rel.endswith(".css")
                            else ("application/javascript" if rel.endswith(".js") else "image/png")
                        )
                        self.send_response(200)
                        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") or "javascript" in ctype else ""))
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                self.send_response(404)
                self.end_headers()

        index_html = (YOUTUBE_DIR / "index.html").read_text(encoding="utf-8")
        harness = """
        <script>
        window.__runCompositeCheck = async function() {
            const out = { errors: [] };
            try {
                for (let i = 0; i < 60; i++) {
                    if (typeof allDatabases !== 'undefined' && allDatabases['Driving'] && allDatabases['Driving'].length === 2 && typeof downloadActivePlaylist === 'function') break;
                    await new Promise(r => setTimeout(r, 50));
                }
                const plSel = document.getElementById('playlist-select');
                plSel.value = 'Driving';
                if (typeof loadPlaylist === 'function') await loadPlaylist('Driving');
                await new Promise(r => setTimeout(r, 150));

                // Pre-cache ONLY Audio for CMP001 (partial cache hit: thumb & LRC unhydrated)
                const cmp1 = allDatabases['Driving'][0];
                const mediaCache = await caches.open('yt-player-media');
                const aUrl1 = getAudioUrl(cmp1);
                await mediaCache.put(aUrl1, new Response(new Uint8Array(8196), {
                    status: 200,
                    headers: { 'Content-Type': 'audio/webm', 'Content-Length': '8196', 'X-Partial-Cached': 'false' }
                }));

                const btn = document.getElementById('btn-download-playlist');
                const toastText = document.getElementById('download-toast-text');
                const iconDone = document.getElementById('icon-download-done');

                // Phase A: CMP001 thumb=503 blocks terminal 'done'; CMP002 webp=404 & lrc=404 tombstone cleanly
                await fetch('/__checkpoint/beforeA', { method: 'POST' });
                await downloadActivePlaylist();
                await fetch('/__checkpoint/afterA', { method: 'POST' });
                out.phaseAToast = toastText ? toastText.textContent : '';
                out.phaseABtnTitle = btn ? btn.title : '';
                out.phaseADoneDisplay = iconDone ? iconDone.style.display : '';
                out.phaseATombstones = localStorage.getItem('yt_asset_tombstones_v1') || '';

                // Phase B: Server heals CMP001 thumb to 200 OK -> second click executes delta hydration ONLY
                await fetch('/__set_thumb_ok', { method: 'POST' });
                await downloadActivePlaylist();
                await fetch('/__checkpoint/afterB', { method: 'POST' });
                out.phaseBToast = toastText ? toastText.textContent : '';
                out.phaseBDoneDisplay = iconDone ? iconDone.style.display : '';

                // Phase C: Third click is 100% idempotent (0 network requests for Audio, Thumb, or LRC)
                await downloadActivePlaylist();
                await fetch('/__checkpoint/afterC', { method: 'POST' });
                out.phaseCToast = toastText ? toastText.textContent : '';
                out.phaseCDoneDisplay = iconDone ? iconDone.style.display : '';

                // Phase D: Null-asset metadata (no thumbnail_path, no id -> null thumb & null LRC) resolves complete on cached Audio only
                allDatabases['Driving'] = [{
                    id: 'CMP001',
                    title: 'Partial Track One',
                    channel: 'Artist One',
                    duration: 'PT0M1S',
                    file_path: 'Driving/CMP001.webm',
                    color: '#2a93cb',
                    thumbnail_path: null
                }];
                await downloadActivePlaylist();
                out.phaseDToast = toastText ? toastText.textContent : '';
                out.phaseDDoneDisplay = iconDone ? iconDone.style.display : '';
            } catch (err) {
                out.errors.push(String(err && (err.stack || err.message || err)));
            }
            return out;
        };
        </script>
        </body>
        """
        test_html = index_html.replace("</body>", harness)

        class ReusableTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            allow_reuse_address = True

        server = ReusableTCPServer(("127.0.0.1", 0), CompositeHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", 0))
                cdp_port = s.getsockname()[1]

            url = f"http://127.0.0.1:{server.server_address[1]}/test.html"
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as udir:
                proc = subprocess.Popen(
                    [
                        BROWSER_PATH,
                        "--headless=new",
                        "--disable-gpu",
                        "--no-sandbox",
                        "--disable-extensions",
                        "--window-size=412,915",
                        f"--remote-debugging-port={cdp_port}",
                        "--remote-allow-origins=*",
                        f"--user-data-dir={udir}",
                        url,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                try:
                    ws_url = None
                    deadline = time.time() + 10.0
                    while time.time() < deadline:
                        try:
                            targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=2).read())
                            page = next((t for t in targets if t.get("type") == "page" and "test.html" in t.get("url", "")), None)
                            if page and page.get("webSocketDebuggerUrl"):
                                ws_url = page["webSocketDebuggerUrl"]
                                break
                        except Exception:
                            pass
                        time.sleep(0.1)
                    self.assertIsNotNone(ws_url)
                    for _ in range(40):
                        ready = cdp_eval(ws_url, "typeof window.__runCompositeCheck === 'function'")
                        if (ready.get("result") or {}).get("result", {}).get("value") is True:
                            break
                        time.sleep(0.1)
                    eval_msg = cdp_eval(ws_url, "window.__runCompositeCheck()", timeout=25.0)
                    res = (eval_msg.get("result") or {}).get("result", {}).get("value")
                finally:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
        finally:
            server.shutdown()
            server.server_close()

        self.assertIsInstance(res, dict, f"Unexpected CDP result: {res}")
        self.assertEqual(res["errors"], [])
        self.assertIn("incomplete", res["phaseAToast"], res)
        self.assertEqual(res["phaseADoneDisplay"], "none", f"Partial thumb 503 must NOT falsely mark done: {res}")
        self.assertIn("lrc:CMP002", res["phaseATombstones"], res)
        self.assertIn("CMP002.webp", res["phaseATombstones"], res)
        self.assertIn("2/2", res["phaseBToast"], res)
        self.assertEqual(res["phaseBDoneDisplay"], "block", res)
        self.assertIn("2/2", res["phaseCToast"], res)
        self.assertEqual(res["phaseCDoneDisplay"], "block", res)
        self.assertIn("1/1", res["phaseDToast"], res)
        self.assertEqual(res["phaseDDoneDisplay"], "block", res)

        ck = server_state["checkpoints"]
        before_a, after_a, after_b, after_c = ck["beforeA"], ck["afterA"], ck["afterB"], ck["afterC"]
        # Pre-cached audio never fetched across all phases; 404 assets fetched once without retry spam; Phase B->C strictly 0 fetches
        self.assertEqual(after_c.get("/Driving/CMP001.webm", 0), 0, f"Pre-cached CMP001 audio must never re-fetch: {after_c}")
        self.assertEqual(after_a.get("/Driving/CMP002.webm", 0), 1, after_a)
        self.assertEqual(after_a.get("/Driving/lyrics/CMP001.lrc", 0), 1, after_a)
        self.assertEqual(after_a.get("/Driving/lyrics/CMP002.lrc", 0) - before_a.get("/Driving/lyrics/CMP002.lrc", 0), 1, after_a)
        self.assertEqual(after_a.get("/Driving/thumbnails/CMP002.webp", 0) - before_a.get("/Driving/thumbnails/CMP002.webp", 0), 1, after_a)
        for p in ("/Driving/CMP001.webm", "/Driving/CMP002.webm", "/Driving/thumbnails/CMP001.webp", "/Driving/thumbnails/CMP002.webp", "/Driving/lyrics/CMP001.lrc", "/Driving/lyrics/CMP002.lrc"):
            self.assertEqual(after_c.get(p, 0) - after_b.get(p, 0), 0, f"Phase C must be 100% idempotent for {p}: B={after_b} C={after_c}")


if __name__ == "__main__":
    unittest.main()
