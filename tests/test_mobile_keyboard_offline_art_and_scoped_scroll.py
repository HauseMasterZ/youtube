import base64
import functools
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
    os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\EdgeCore\154.0.4258.53\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\EdgeCore\152.0.4191.66\msedge.exe",
    shutil.which("google-chrome"),
    shutil.which("chromium"),
    shutil.which("chromium-browser"),
    shutil.which("msedge"),
]
BROWSER_PATH = next((p for p in BROWSER_CANDIDATES if p and os.path.exists(p)), None)

YOUTUBE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = YOUTUBE_DIR.parent

# Minimal valid 270x270 lossless WebP bytes generated purely in Python via uncompressed VP8L?
# Even simpler: serve an inline 270x270 lossless WebP or valid PNG bytes with image/png or image/webp!
# Construct a real 270x270 solid PNG dynamically using stdlib zlib + struct (0 third-party deps).
def make_png_bytes(width: int, height: int) -> bytes:
    import struct
    import zlib

    raw_row = b"\x00" + (b"\x2a\x93\xcb" * width)
    raw = raw_row * height

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b"")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class TestMobileKeyboardOfflineArtAndScopedScroll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css_content = read_text(YOUTUBE_DIR / "css" / "style.css")
        cls.main_content = read_text(YOUTUBE_DIR / "js" / "main.js")
        cls.ui_content = read_text(YOUTUBE_DIR / "js" / "ui.js")
        cls.playback_content = read_text(YOUTUBE_DIR / "js" / "playback.js")
        cls.yt_gemini = read_text(YOUTUBE_DIR / "GEMINI.md")
        root_gemini_path = ROOT_DIR / "GEMINI.md"
        cls.root_gemini = read_text(root_gemini_path) if root_gemini_path.is_file() else None
        cls.self_content = read_text(Path(__file__))

    def test_zero_emojis_and_unix_lf_in_modified_files(self):
        emoji_pattern = re.compile(
            r"[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]",
            flags=re.UNICODE,
        )
        files = [
            YOUTUBE_DIR / "css" / "style.css",
            YOUTUBE_DIR / "js" / "main.js",
            YOUTUBE_DIR / "js" / "ui.js",
            YOUTUBE_DIR / "js" / "playback.js",
            YOUTUBE_DIR / "GEMINI.md",
            Path(__file__),
        ]
        if (ROOT_DIR / "GEMINI.md").is_file():
            files.append(ROOT_DIR / "GEMINI.md")
        for p in files:
            raw_bytes = p.read_bytes()
            self.assertEqual(raw_bytes.count(b"\r\n"), 0, f"Found CRLF in {p}")
            text = raw_bytes.decode("utf-8")
            self.assertEqual(emoji_pattern.findall(text), [], f"Found emojis in {p}")

    def test_css_scoped_root_scroll_and_expanded_art_rules(self):
        index_html = read_text(YOUTUBE_DIR / "index.html")
        vp_m = re.search(r'<meta\s+name="viewport"\s+content="([^"]+)"', index_html)
        self.assertIsNotNone(vp_m)
        vp_content = vp_m.group(1).lower()
        self.assertNotIn("user-scalable=no", vp_content)
        self.assertNotIn("maximum-scale=1", vp_content)

        self.assertNotRegex(
            self.css_content,
            r"touch-action:\s*none\b",
            "No element in style.css should use touch-action: none, which blocks mobile pinch-to-zoom",
        )
        self.assertNotRegex(
            self.css_content,
            r"touch-action:\s*(?:pan-x|pan-y)\s*;",
            "All pan-x / pan-y touch-action rules must pair with pinch-zoom",
        )

        portrait_start = self.css_content.find("@media (max-width: 750px) and (orientation: portrait)")
        self.assertNotEqual(portrait_start, -1)
        portrait_css = self.css_content[portrait_start:]

        cont_m = re.search(r"\.playlist-container\s*\{([^}]+)\}", portrait_css)
        self.assertIsNotNone(cont_m)
        self.assertIn("touch-action: pan-y pinch-zoom;", cont_m.group(1))

        hdr_m = re.search(r"\.header\s*\{([^}]+)\}", portrait_css)
        self.assertIsNotNone(hdr_m)
        self.assertIn("touch-action: pinch-zoom;", hdr_m.group(1))
        self.assertIn("overscroll-behavior: none;", hdr_m.group(1))

        self.assertRegex(portrait_css, r"\.header\s+#search-input\s*\{[^}]*touch-action:\s*pan-x\s+pinch-zoom;")
        self.assertRegex(portrait_css, r"\.player-container\s*\{[^}]*touch-action:\s*pinch-zoom;")
        self.assertRegex(portrait_css, r"\.fast-scroller\s*\{[^}]*touch-action:\s*pinch-zoom;")
        self.assertRegex(portrait_css, r"\.playlist-scroll-arrow\s*\{[^}]*touch-action:\s*pinch-zoom;")
        self.assertRegex(portrait_css, r"#lyrics-container\s*\{[^}]*touch-action:\s*pinch-zoom;")
        self.assertRegex(portrait_css, r"#lyrics-content\s*\{[^}]*touch-action:\s*pan-y\s+pinch-zoom;")
        self.assertRegex(portrait_css, r"\.settings-header\s*\{[^}]*touch-action:\s*pinch-zoom;")

        art_img_m = re.search(r"\.now-playing\.expanded\s+#album-art-image\s*\{([^}]+)\}", portrait_css)
        self.assertIsNotNone(art_img_m)
        self.assertIn("width: 100%;", art_img_m.group(1))
        self.assertIn("height: auto;", art_img_m.group(1))
        self.assertIn("max-width: 100%;", art_img_m.group(1))
        self.assertIn("max-height: 48vh;", art_img_m.group(1))

    def test_chromium_keyboard_offline_recovery_small_art_and_scoped_root_scroll(self):
        if not BROWSER_PATH:
            self.skipTest("No Chromium binary available for integration test")

        png_270 = make_png_bytes(270, 270)
        tracks = [
            ["7ze0VNqAoI4", "Sitara", "Various Artists - Topic", "PT4M37S", "7ze0VNqAoI4.opus", "#2a93cb"]
        ] + [
            [f"TRK{i:04d}", f"Track {i}", "Artist", "PT3M00S", f"TRK{i:04d}.opus", "#446688"]
            for i in range(1, 65)
        ]

        test_state = {"thumb_online": True}
        done_event = threading.Event()
        result_holder = {}

        class MockHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                path = self.path.split("?")[0]
                if path == "/__done":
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
                if path.endswith(".webp") or path.endswith(".png"):
                    if not test_state["thumb_online"]:
                        self.send_response(503)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(png_270)))
                    self.end_headers()
                    self.wfile.write(png_270)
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
                            text = data.decode("utf-8")
                            # Force thumbsDisabled = false on mobile for the Sitara art + offline thumb tests
                            text = text.replace("let thumbsDisabled = getStoredSetting('yt_thumbs_disabled', isMobileDevice);", "let thumbsDisabled = false;")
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

        index_html = read_text(YOUTUBE_DIR / "index.html")
        # Inject mobile viewport & test harness right after <head> and before </body>
        harness_script = """
        <script>
        window.__runMobileIntegration = async function() {
            const out = { errors: [] };
            try {
                // Select and load Driving explicitly (mobile defaults startup fetch to Gym)
                for (let i = 0; i < 200; i++) {
                    if (allDatabases['Gym'] && allDatabases['Gym'].length > 0 && typeof loadPlaylist === 'function') break;
                    await new Promise(r => setTimeout(r, 50));
                }
                if (typeof playlistSelect !== 'undefined') {
                    playlistSelect.value = 'Driving';
                }
                if (typeof loadPlaylist === 'function') {
                    await loadPlaylist('Driving');
                    for (let i = 0; i < 200; i++) {
                        if (allDatabases['Driving'] && allDatabases['Driving'].length > 0) break;
                        await new Promise(r => setTimeout(r, 50));
                    }
                    await new Promise(r => setTimeout(r, 120));
                }
                // 1. Mobile Keyboard overlay fix: focus searchInput -> expand miniplayer -> blur, then focus -> seekBar pointerdown -> blur
                const sInput = document.getElementById('search-input');
                const nowPl = document.getElementById('now-playing');
                const seek = document.getElementById('seek-bar');
                sInput.focus();
                out.focusedInitially = (document.activeElement === sInput);
                nowPl.click();
                await new Promise(r => setTimeout(r, 320));
                out.expandedAfterClick = nowPl.classList.contains('expanded');
                out.blurredOnExpand = (document.activeElement !== sInput);

                sInput.focus();
                out.refocusedBeforeSeek = (document.activeElement === sInput);
                seek.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, clientX: 120 }));
                out.blurredOnSeekPointerdown = (document.activeElement !== sInput);

                // 3. Sitara 270x270 thumbnail scaling inside expanded miniplayer & cleanup on collapse
                const sitaraTrack = allDatabases['Driving'][0];
                allDatabases['Driving'] = [sitaraTrack].concat(allDatabases['Driving'].slice(1));
                playFromPlaylist('Driving', 0, false);
                await new Promise(r => setTimeout(r, 250));
                const artImg = document.getElementById('album-art-image');
                const artRect = artImg.getBoundingClientRect();
                const artCont = document.getElementById('album-art-container');
                out.artContainerWidth = artCont.clientWidth;
                out.artMaxHeight = parseFloat(getComputedStyle(artImg).maxHeight) || 0;
                out.sitaraNatural = { w: artImg.naturalWidth, h: artImg.naturalHeight };
                out.sitaraRendered = { w: Math.round(artRect.width), h: Math.round(artRect.height) };

                // Collapse miniplayer and confirm inline width/height reset for 44x44 circle pill
                nowPl.classList.remove('expanded');
                if (typeof window.syncArtWidth === 'function') window.syncArtWidth();
                await new Promise(r => setTimeout(r, 320));
                out.collapsedInlineWidth = artImg.style.width;
                out.collapsedInlineHeight = artImg.style.height;

                // 2. Offline load error -> come online -> metadata preserved (toast shown) + artwork recovery
                if (typeof window.stopPlaybackOnNetworkFailure === 'function') {
                    window.stopPlaybackOnNetworkFailure(true, true);
                }
                artImg.onerror();
                out.offlineTitle = document.getElementById('current-title').textContent;
                out.offlineChannel = document.getElementById('current-channel').textContent;
                out.offlineToastText = document.getElementById('download-toast-text').textContent;
                out.offlineToastVisible = !document.getElementById('download-toast').classList.contains('hidden');
                out.offlineNoArt = artCont.classList.contains('no-art');
                out.offlineFailedFlag = artCont.dataset.thumbLoadFailed;

                window.dispatchEvent(new Event('online'));
                audioPlayer.dispatchEvent(new Event('playing'));
                await new Promise(r => setTimeout(r, 250));
                out.onlineRestoredTitle = document.getElementById('current-title').textContent;
                out.onlineRestoredChannel = document.getElementById('current-channel').textContent;
                out.onlineRestoredNoArt = artCont.classList.contains('no-art');
                out.onlineRestoredArtVisible = (artImg.style.display === 'block' && !!artImg.getAttribute('src') && artImg.naturalWidth === 270);
                out.onlineMediaTitle = (navigator.mediaSession && navigator.mediaSession.metadata) ? navigator.mediaSession.metadata.title : null;

                // 4. Scoped Root Scroll isolation
                const plCont = document.getElementById('playlist-container');
                const trackRow = document.querySelector('#track-list li') || plCont;
                const headerEl = document.querySelector('.header');
                const playerCont = document.querySelector('.player-container');
                out.rootScrollAllowedOnPlaylist = window.isRootScrollAllowedTarget(trackRow);
                out.rootScrollBlockedOnHeader = !window.isRootScrollAllowedTarget(headerEl);
                out.rootScrollBlockedOnSearch = !window.isRootScrollAllowedTarget(sInput);
                out.rootScrollBlockedOnPlayer = !window.isRootScrollAllowedTarget(playerCont);

                const hdrWheel = new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: 120 });
                headerEl.dispatchEvent(hdrWheel);
                out.headerWheelBlocked = hdrWheel.defaultPrevented;

                const plWheel = new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: 120 });
                trackRow.dispatchEvent(plWheel);
                out.playlistWheelAllowed = !plWheel.defaultPrevented;

                const hdrCs = getComputedStyle(headerEl);
                const plCs = getComputedStyle(plCont);
                out.cssHeaderTouchAction = hdrCs.touchAction;
                out.cssSearchTouchAction = getComputedStyle(sInput).touchAction;
                out.cssPlaylistTouchAction = plCs.touchAction;
                out.cssPlayerTouchAction = getComputedStyle(playerCont).touchAction;
                out.cssMiniplayerTouchAction = getComputedStyle(nowPl).touchAction;
                out.cssSeekTouchAction = getComputedStyle(seek).touchAction;
                out.cssTrackItemTouchAction = getComputedStyle(trackRow).touchAction;

                // 5. Mobile Pinch-to-Zoom multi-touch non-interference across expanded player, track list, and lyrics
                const mkTouch = (id, target, x, y) => new Touch({
                    identifier: id, target, clientX: x, clientY: y, screenX: x, screenY: y, pageX: x, pageY: y
                });
                const firePinchSequence = (el, startX, startY, endY) => {
                    const t1a = mkTouch(1, el, startX, startY);
                    const t2a = mkTouch(2, el, startX + 30, startY + 10);
                    const evStart1 = new TouchEvent('touchstart', { bubbles: true, cancelable: true, touches: [t1a], changedTouches: [t1a] });
                    const evStart2 = new TouchEvent('touchstart', { bubbles: true, cancelable: true, touches: [t1a, t2a], changedTouches: [t2a] });
                    const t1m = mkTouch(1, el, startX - 25, endY);
                    const t2m = mkTouch(2, el, startX + 55, startY - 40);
                    const evMove2 = new TouchEvent('touchmove', { bubbles: true, cancelable: true, touches: [t1m, t2m], changedTouches: [t1m, t2m] });
                    const t1Single = mkTouch(1, el, startX - 25, endY);
                    const evMove1 = new TouchEvent('touchmove', { bubbles: true, cancelable: true, touches: [t1Single], changedTouches: [t1Single] });
                    const evEnd2 = new TouchEvent('touchend', { bubbles: true, cancelable: true, touches: [t1Single], changedTouches: [t2m] });
                    const evEnd1 = new TouchEvent('touchend', { bubbles: true, cancelable: true, touches: [], changedTouches: [t1Single] });
                    el.dispatchEvent(evStart1);
                    el.dispatchEvent(evStart2);
                    el.dispatchEvent(evMove2);
                    el.dispatchEvent(evEnd2);
                    el.dispatchEvent(evMove1);
                    el.dispatchEvent(evEnd1);
                    return evMove2.defaultPrevented || evMove1.defaultPrevented;
                };

                // Test pinch on expanded miniplayer (does NOT collapse via history.back)
                nowPl.classList.add('expanded');
                out.pinchExpandedPrevented = firePinchSequence(nowPl, 180, 300, 420);
                await new Promise(r => setTimeout(r, 80));
                out.expandedStillOpenAfterPinch = nowPl.classList.contains('expanded');
                nowPl.classList.remove('expanded');

                // Test pinch on track row (does NOT swipe or enqueue)
                const queueBeforePinch = (typeof playQueue !== 'undefined' && playQueue) ? playQueue.length : 0;
                const pinchTrack = document.querySelector('#track-list li:not(.active)') || trackRow;
                out.pinchTrackPrevented = firePinchSequence(pinchTrack, 120, 260, 260);
                out.trackSwipingAfterPinch = pinchTrack.classList.contains('is-swiping');
                out.queueAfterPinch = (typeof playQueue !== 'undefined' && playQueue) ? playQueue.length : 0;
                out.queueUnchangedAfterPinch = (out.queueAfterPinch === queueBeforePinch);

                // Test pinch on lyrics overlay (does NOT close lyrics)
                const lyrCont = document.getElementById('lyrics-container');
                window.lyricsActive = true;
                lyrCont.style.display = 'flex';
                out.pinchLyricsPrevented = firePinchSequence(lyrCont, 180, 200, 320);
                out.lyricsStillOpenAfterPinch = !!window.lyricsActive;
                window.lyricsActive = false;
                lyrCont.style.display = 'none';
            } catch (err) {
                out.errors.push(String(err && (err.stack || err.message || err)));
            }
            const payload = JSON.stringify(out);
            const pre = document.createElement('pre');
            pre.id = 'integration-result';
            pre.textContent = payload;
            document.body.appendChild(pre);
            await fetch('/__done', { method: 'POST', body: payload });
        };
        window.addEventListener('load', () => setTimeout(window.__runMobileIntegration, 350));
        </script>
        </body>
        """
        test_html = index_html.replace("</body>", harness_script)

        class ReusableTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        server = ReusableTCPServer(("127.0.0.1", 0), MockHandler)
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
                            "--touch-events=enabled",
                            "--window-size=412,915",
                            f"--user-data-dir={udir}",
                            url,
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    finished = done_event.wait(timeout=25.0)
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

        self.assertTrue(finished, "Timed out waiting for mobile integration harness /__done")
        res = json.loads(result_holder["json"])
        self.assertEqual(res.get("errors"), [], f"Runtime integration errors: {res}")

        # 1. Keyboard dismissal checks
        self.assertTrue(res["focusedInitially"])
        self.assertTrue(res["expandedAfterClick"])
        self.assertTrue(res["blurredOnExpand"], res)
        self.assertTrue(res["refocusedBeforeSeek"])
        self.assertTrue(res["blurredOnSeekPointerdown"], res)

        # 3. Sitara 270x270 thumbnail scaling checks (upscaled to fill container width bounded by max-height: 48vh at 1:1 ratio)
        self.assertEqual(res["sitaraNatural"], {"w": 270, "h": 270})
        self.assertGreater(res["sitaraRendered"]["w"], 270, res)
        expected_art_w = int(min(res["artContainerWidth"], res["artMaxHeight"])) if res["artMaxHeight"] > 0 else res["artContainerWidth"]
        self.assertEqual(res["sitaraRendered"]["w"], expected_art_w, res)
        self.assertLessEqual(abs(res["sitaraRendered"]["w"] - res["sitaraRendered"]["h"]), 2, res)
        self.assertEqual(res["collapsedInlineWidth"], "")
        self.assertEqual(res["collapsedInlineHeight"], "")

        # 2. Offline -> Online recovery checks (metadata decoupled from offline toast)
        self.assertEqual(res["offlineTitle"], "Sitara", res)
        self.assertEqual(res["offlineChannel"], "Various Artists - Topic", res)
        self.assertEqual(res["offlineToastText"], "Track not available offline", res)
        self.assertTrue(res["offlineToastVisible"], res)
        self.assertTrue(res["offlineNoArt"])
        self.assertEqual(res["offlineFailedFlag"], "true")
        self.assertEqual(res["onlineRestoredTitle"], "Sitara", res)
        self.assertEqual(res["onlineRestoredChannel"], "Various Artists - Topic", res)
        self.assertFalse(res["onlineRestoredNoArt"], res)
        self.assertTrue(res["onlineRestoredArtVisible"], res)
        self.assertEqual(res["onlineMediaTitle"], "Sitara", res)

        # 4. Scoped root scroll checks
        self.assertTrue(res["rootScrollAllowedOnPlaylist"])
        self.assertTrue(res["rootScrollBlockedOnHeader"])
        self.assertTrue(res["rootScrollBlockedOnSearch"])
        self.assertTrue(res["rootScrollBlockedOnPlayer"])
        self.assertTrue(res["headerWheelBlocked"])
        self.assertTrue(res["playlistWheelAllowed"])
        self.assertEqual(res["cssHeaderTouchAction"], "pinch-zoom")
        self.assertEqual(res["cssSearchTouchAction"], "pan-x pinch-zoom")
        self.assertEqual(res["cssPlaylistTouchAction"], "pan-y pinch-zoom")
        self.assertEqual(res["cssPlayerTouchAction"], "pinch-zoom")
        self.assertEqual(res["cssMiniplayerTouchAction"], "pinch-zoom")
        self.assertEqual(res["cssSeekTouchAction"], "pinch-zoom")
        self.assertEqual(res["cssTrackItemTouchAction"], "pan-y pinch-zoom")

        # 5. Pinch-to-zoom multi-touch non-interference checks
        self.assertFalse(res["pinchExpandedPrevented"], res)
        self.assertTrue(res["expandedStillOpenAfterPinch"], res)
        self.assertFalse(res["pinchTrackPrevented"], res)
        self.assertFalse(res["trackSwipingAfterPinch"], res)
        self.assertTrue(res["queueUnchangedAfterPinch"], res)
        self.assertFalse(res["pinchLyricsPrevented"], res)
        self.assertTrue(res["lyricsStillOpenAfterPinch"], res)


if __name__ == "__main__":
    unittest.main()
