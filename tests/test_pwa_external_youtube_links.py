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


class TestPwaExternalYouTubeLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.utils_js = (YOUTUBE_DIR / "js" / "utils.js").read_text(encoding="utf-8")
        cls.ui_js = (YOUTUBE_DIR / "js" / "ui.js").read_text(encoding="utf-8")
        cls.main_js = (YOUTUBE_DIR / "js" / "main.js").read_text(encoding="utf-8")

    def test_static_helpers_and_security_attributes(self):
        self.assertIn("function isStandalonePwa()", self.utils_js)
        self.assertIn("function getMobilePwaPlatform()", self.utils_js)
        self.assertIn("function getCanonicalYouTubeUrl(", self.utils_js)
        self.assertIn("function buildExternalPwaBreakoutUrl(", self.utils_js)
        self.assertIn("function handleExternalYouTubeAnchorClick(", self.utils_js)
        self.assertIn("function bindExternalYouTubeAnchor(", self.utils_js)
        self.assertIn('tLink.rel = "noopener noreferrer";', self.ui_js)
        self.assertIn("bindExternalYouTubeAnchor(li.lastElementChild)", self.ui_js)
        self.assertIn("bindExternalYouTubeAnchor(linkEl)", self.main_js)
        self.assertIn("e.target.closest(\".yt-link-icon\")", self.main_js)

    def test_zero_emojis_and_unix_lf(self):
        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE,
        )
        for path in [
            YOUTUBE_DIR / "js" / "utils.js",
            YOUTUBE_DIR / "js" / "ui.js",
            YOUTUBE_DIR / "js" / "main.js",
            Path(__file__),
        ]:
            raw = path.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {path}")
            text = raw.decode("utf-8")
            self.assertEqual(emoji_pattern.findall(text), [], f"Emoji found in {path}")

    @unittest.skipUnless(BROWSER_PATH, "Headless Chromium/Edge binary not available")
    def test_headless_pwa_external_youtube_handoff(self):
        done_event = threading.Event()
        result_holder = {}
        index_html = (YOUTUBE_DIR / "index.html").read_text(encoding="utf-8")

        sample_playlist = [
            ["dQw4w9WgXcQ", "Test Song One", "Artist A - Topic", "PT3M00S", "dQw4w9WgXcQ.opus", "#2a93cb"],
            ["9bZkp7q19f0", "Test Song Two", "Artist B - Topic", "PT3M30S", "9bZkp7q19f0.opus", "#446688"],
        ]

        test_html = ""
        server_ref = {}

        class MockHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                clean = self.path.split("?", 1)[0]
                if clean == "/test.html":
                    body = test_html.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if clean.endswith("/_Playlist_Database.json") or clean == "/_Playlist_Database.json":
                    payload = json.dumps(sample_playlist).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                if clean == "/api/search":
                    payload = json.dumps({
                        "results": [
                            {
                                "video_id": "abcXYZ12345",
                                "title": "Ephemeral Hit",
                                "artists": ["Topic Artist"],
                                "duration_seconds": 195,
                                "is_topic": True,
                            }
                        ]
                    }).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                if clean.startswith("/css/") or clean.startswith("/js/") or clean.startswith("/assets/"):
                    fp = YOUTUBE_DIR / clean.lstrip("/")
                    if fp.is_file():
                        data = fp.read_bytes()
                        if clean == "/js/utils.js":
                            port = server_ref["server"].server_address[1]
                            data = data.decode("utf-8").replace("__API_GATEWAY_URL__", f"http://127.0.0.1:{port}").encode("utf-8")
                        ctype = (
                            "text/css; charset=utf-8" if clean.endswith(".css")
                            else ("application/javascript; charset=utf-8" if clean.endswith(".js") else "application/octet-stream")
                        )
                        self.send_response(200)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_POST(self):
                if self.path.split("?", 1)[0] == "/__done":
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

            def log_message(self, format, *args):
                return

        harness_script = """
        <script>
        window.__runPwaExternalLinksTest = async () => {
            const out = { errors: [] };
            try {
                let standaloneOverride = false;
                let iosStandaloneOverride = undefined;
                let uaOverride = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/134.0.0.0';
                let maxTouchOverride = 0;

                const origMatchMedia = window.matchMedia ? window.matchMedia.bind(window) : null;
                window.matchMedia = (q) => {
                    if (typeof q === 'string' && q.includes('display-mode: standalone')) {
                        return { matches: standaloneOverride, media: q, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} };
                    }
                    if (origMatchMedia) return origMatchMedia(q);
                    return { matches: false, media: q, addListener() {}, removeListener() {} };
                };

                const navProto = Object.getPrototypeOf(window.navigator);
                const defineNavGetter = (prop, getter) => {
                    try {
                        Object.defineProperty(window.navigator, prop, { configurable: true, get: getter });
                    } catch (_) {
                        Object.defineProperty(navProto, prop, { configurable: true, get: getter });
                    }
                };
                defineNavGetter('userAgent', () => uaOverride);
                defineNavGetter('standalone', () => iosStandaloneOverride);
                defineNavGetter('maxTouchPoints', () => maxTouchOverride);

                // Poll until virtual track list has rendered
                let trackLinks = [];
                for (let i = 0; i < 120; i++) {
                    trackLinks = Array.from(document.querySelectorAll('#track-list li'))
                        .filter(li => li.style.display !== 'none')
                        .map(li => li.querySelector('a.yt-link-icon'))
                        .filter(Boolean);
                    if (trackLinks.length >= 2) break;
                    await new Promise(r => setTimeout(r, 50));
                }
                out.trackLinkCount = trackLinks.length;
                const firstTrackLink = trackLinks[0];
                out.initialHref = firstTrackLink ? firstTrackLink.getAttribute('href') : null;
                out.initialRel = firstTrackLink ? firstTrackLink.getAttribute('rel') : null;
                out.initialTarget = firstTrackLink ? firstTrackLink.getAttribute('target') : null;

                if (!firstTrackLink) {
                    throw new Error('No .yt-link-icon rendered in #track-list');
                }

                // Track list click interception guard (track should NOT activate when .yt-link-icon is clicked)
                const activeIndexBefore = typeof globalActiveOriginalIndex !== 'undefined' ? globalActiveOriginalIndex : -1;

                // Helper to capture href & target right before Blink default navigation, while preventing leaving localhost
                function observeAnchorClick(anchor, options) {
                    return new Promise(resolve => {
                        const captureSnapshot = (e) => {
                            e.preventDefault();
                            anchor.removeEventListener('click', captureSnapshot);
                            resolve({
                                hrefAtDispatch: anchor.getAttribute('href'),
                                targetAtDispatch: anchor.getAttribute('target'),
                                relAtDispatch: anchor.getAttribute('rel'),
                                defaultPrevented: e.defaultPrevented,
                            });
                        };
                        anchor.addEventListener('click', captureSnapshot);
                        anchor.dispatchEvent(new MouseEvent('click', Object.assign({
                            bubbles: true,
                            cancelable: true,
                            button: 0,
                        }, options || {})));
                    });
                }

                // 1. Desktop mode preserves canonical HTTPS and target=_blank
                out.desktopSnapshot = await observeAnchorClick(firstTrackLink);

                // 2. Render ephemeral YouTube topic search result link
                const searchInputEl = document.getElementById('search-input');
                const btnRemote = document.getElementById('btn-remote-search');
                searchInputEl.value = 'Ephemeral Hit';
                btnRemote.click();
                let ephemLink = null;
                for (let i = 0; i < 80; i++) {
                    ephemLink = document.querySelector('#ephemeral-search-container a.ephemeral-action-btn');
                    if (ephemLink) break;
                    await new Promise(r => setTimeout(r, 50));
                }
                out.ephemeralFound = Boolean(ephemLink);
                out.ephemeralDesktop = ephemLink ? await observeAnchorClick(ephemLink) : null;

                // 3. Installed Android standalone PWA mode
                uaOverride = 'Mozilla/5.0 (Linux; Android 15; Pixel 8) AppleWebKit/537.36 Chrome/134.0.0.0 Mobile Safari/537.36';
                standaloneOverride = true;
                maxTouchOverride = 5;
                out.androidIsStandalone = window.isStandalonePwa();
                out.androidPlatform = window.getMobilePwaPlatform();

                out.androidTrackClick = await observeAnchorClick(firstTrackLink);
                await new Promise(r => setTimeout(r, 200));
                out.androidTrackRestoredHref = firstTrackLink.getAttribute('href');
                out.androidTrackRestoredTarget = firstTrackLink.getAttribute('target');

                out.androidCtrlClick = await observeAnchorClick(firstTrackLink, { ctrlKey: true });

                if (ephemLink) {
                    out.androidEphemeralClick = await observeAnchorClick(ephemLink);
                    await new Promise(r => setTimeout(r, 200));
                    out.androidEphemeralRestoredHref = ephemLink.getAttribute('href');
                    out.androidEphemeralRestoredTarget = ephemLink.getAttribute('target');
                }

                // Verify virtual DOM row recycling safety: changing data-youtube-url mid-150ms timer must not clobber recycled href
                const recycleClick = await observeAnchorClick(firstTrackLink);
                out.recycleIntentTriggered = recycleClick.hrefAtDispatch && recycleClick.hrefAtDispatch.startsWith('intent://');
                firstTrackLink.setAttribute('data-youtube-url', 'https://www.youtube.com/watch?v=RECYCLED999');
                firstTrackLink.setAttribute('href', 'https://www.youtube.com/watch?v=RECYCLED999');
                firstTrackLink.setAttribute('target', '_blank');
                await new Promise(r => setTimeout(r, 200));
                out.recyclePreservedHref = firstTrackLink.getAttribute('href');

                // Restore test anchor data-youtube-url for iOS check
                firstTrackLink.setAttribute('data-youtube-url', out.initialHref);
                firstTrackLink.setAttribute('href', out.initialHref);

                // 4. Installed iOS standalone PWA mode
                uaOverride = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_3 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1';
                standaloneOverride = false;
                iosStandaloneOverride = true;
                out.iosIsStandalone = window.isStandalonePwa();
                out.iosPlatform = window.getMobilePwaPlatform();
                out.iosTrackClick = await observeAnchorClick(firstTrackLink);
                await new Promise(r => setTimeout(r, 200));
                out.iosTrackRestoredTarget = firstTrackLink.getAttribute('target');
                if (ephemLink) {
                    out.iosEphemeralClick = await observeAnchorClick(ephemLink);
                    await new Promise(r => setTimeout(r, 200));
                }

                // 5. Security & hash normalization checks
                out.unsafeJsRejected = window.getCanonicalYouTubeUrl('javascript:alert(1)');
                out.unsafeIntentRejected = window.buildExternalPwaBreakoutUrl('javascript:alert(1)', { platform: 'android', standalone: true });
                out.androidHashBreakout = window.buildExternalPwaBreakoutUrl('https://www.youtube.com/watch?v=dQw4w9WgXcQ#t=42', { platform: 'android', standalone: true });
                out.activeIndexUnchanged = ((typeof globalActiveOriginalIndex !== 'undefined' ? globalActiveOriginalIndex : -1) === activeIndexBefore);
            } catch (e) {
                out.errors.push(e && (e.stack || e.message || String(e)));
            } finally {
                await fetch('/__done', { method: 'POST', body: JSON.stringify(out) });
            }
        };
        window.addEventListener('load', () => setTimeout(window.__runPwaExternalLinksTest, 200));
        </script>
        </body>
        """
        test_html = index_html.replace("</body>", harness_script)

        class ReusableTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        server = ReusableTCPServer(("127.0.0.1", 0), MockHandler)
        server_ref["server"] = server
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

        self.assertTrue(finished, "Timed out waiting for PWA external link harness")
        res = json.loads(result_holder["json"])
        self.assertEqual(res.get("errors"), [], res)

        self.assertGreaterEqual(res["trackLinkCount"], 2, res)
        self.assertTrue(res["ephemeralFound"], res)
        self.assertEqual(res["initialRel"], "noopener noreferrer")
        self.assertEqual(res["initialTarget"], "_blank")
        self.assertTrue(res["activeIndexUnchanged"])

        # Desktop retains canonical HTTPS + _blank
        self.assertEqual(res["desktopSnapshot"]["hrefAtDispatch"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(res["desktopSnapshot"]["targetAtDispatch"], "_blank")
        self.assertEqual(res["ephemeralDesktop"]["hrefAtDispatch"], "https://www.youtube.com/watch?v=abcXYZ12345")
        self.assertEqual(res["ephemeralDesktop"]["targetAtDispatch"], "_blank")

        # Android standalone PWA breaks out via intent:// without target="_blank", then restores
        self.assertTrue(res["androidIsStandalone"])
        self.assertEqual(res["androidPlatform"], "android")
        expected_track_intent = (
            "intent://www.youtube.com/watch?v=dQw4w9WgXcQ#Intent;"
            "scheme=https;action=android.intent.action.VIEW;category=android.intent.category.BROWSABLE;"
            "S.browser_fallback_url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DdQw4w9WgXcQ;end;"
        )
        self.assertEqual(res["androidTrackClick"]["hrefAtDispatch"], expected_track_intent)
        self.assertIsNone(res["androidTrackClick"]["targetAtDispatch"])
        self.assertEqual(res["androidTrackClick"]["relAtDispatch"], "noopener noreferrer")
        self.assertEqual(res["androidTrackRestoredHref"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(res["androidTrackRestoredTarget"], "_blank")

        expected_ephem_intent = (
            "intent://www.youtube.com/watch?v=abcXYZ12345#Intent;"
            "scheme=https;action=android.intent.action.VIEW;category=android.intent.category.BROWSABLE;"
            "S.browser_fallback_url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DabcXYZ12345;end;"
        )
        self.assertEqual(res["androidEphemeralClick"]["hrefAtDispatch"], expected_ephem_intent)
        self.assertIsNone(res["androidEphemeralClick"]["targetAtDispatch"])
        self.assertEqual(res["androidEphemeralRestoredHref"], "https://www.youtube.com/watch?v=abcXYZ12345")
        self.assertEqual(res["androidEphemeralRestoredTarget"], "_blank")

        # Modifier click preserves target=_blank
        self.assertEqual(res["androidCtrlClick"]["hrefAtDispatch"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(res["androidCtrlClick"]["targetAtDispatch"], "_blank")

        # Virtual row recycling guard prevents stale timer overwrite
        self.assertTrue(res["recycleIntentTriggered"])
        self.assertEqual(res["recyclePreservedHref"], "https://www.youtube.com/watch?v=RECYCLED999")

        # iOS standalone PWA breaks out via x-safari-https:// without target="_blank", then restores
        self.assertTrue(res["iosIsStandalone"])
        self.assertEqual(res["iosPlatform"], "ios")
        self.assertEqual(res["iosTrackClick"]["hrefAtDispatch"], "x-safari-https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertIsNone(res["iosTrackClick"]["targetAtDispatch"])
        self.assertEqual(res["iosTrackRestoredTarget"], "_blank")
        self.assertEqual(res["iosEphemeralClick"]["hrefAtDispatch"], "x-safari-https://www.youtube.com/watch?v=abcXYZ12345")
        self.assertIsNone(res["iosEphemeralClick"]["targetAtDispatch"])

        # Security / fragment handling
        self.assertEqual(res["unsafeJsRejected"], "")
        self.assertEqual(res["unsafeIntentRejected"], "")
        self.assertEqual(
            res["androidHashBreakout"],
            "intent://www.youtube.com/watch?v=dQw4w9WgXcQ#Intent;"
            "scheme=https;action=android.intent.action.VIEW;category=android.intent.category.BROWSABLE;"
            "S.browser_fallback_url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DdQw4w9WgXcQ%23t%3D42;end;",
        )


if __name__ == "__main__":
    unittest.main()
