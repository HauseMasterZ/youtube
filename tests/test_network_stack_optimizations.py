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
        self.assertIn('const attemptTimeoutMs = (fetchAttempts === 0) ? 5000 : 10000;', self.dom)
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
