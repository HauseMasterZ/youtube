import os
import re
import unittest

class TestPlaylistStalenessAndSW(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.sw_path = os.path.join(base_dir, 'sw.js')
        with open(cls.sw_path, 'r', encoding='utf-8') as f:
            cls.sw_content = f.read()

        cls.playback_path = os.path.join(base_dir, 'js', 'playback.js')
        with open(cls.playback_path, 'r', encoding='utf-8') as f:
            cls.playback_content = f.read()

        cls.main_path = os.path.join(base_dir, 'js', 'main.js')
        with open(cls.main_path, 'r', encoding='utf-8') as f:
            cls.main_content = f.read()

        cls.utils_path = os.path.join(base_dir, 'js', 'utils.js')
        with open(cls.utils_path, 'r', encoding='utf-8') as f:
            cls.utils_content = f.read()

        with open(os.path.abspath(__file__), 'r', encoding='utf-8') as f:
            cls.test_content = f.read()

        worker_path = os.path.join(os.path.dirname(base_dir), 'alwaysdata-pi-setup', 'cloudflare_worker', 'worker.js')
        if os.path.exists(worker_path):
            with open(worker_path, 'r', encoding='utf-8') as f:
                cls.worker_content = f.read()
        else:
            cls.worker_content = ""

    def test_zero_emojis(self):
        """Strictly zero emojis in sw.js, playback.js, main.js, utils.js, worker.js, and this test."""
        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE
        )
        self.assertEqual(emoji_pattern.findall(self.sw_content), [], "Found emojis in sw.js")
        self.assertEqual(emoji_pattern.findall(self.playback_content), [], "Found emojis in playback.js")
        self.assertEqual(emoji_pattern.findall(self.main_content), [], "Found emojis in main.js")
        self.assertEqual(emoji_pattern.findall(self.utils_content), [], "Found emojis in utils.js")
        if self.worker_content:
            self.assertEqual(emoji_pattern.findall(self.worker_content), [], "Found emojis in worker.js")
        self.assertEqual(emoji_pattern.findall(self.test_content), [], "Found emojis in test_playlist_staleness_and_sw.py")

    def test_sw_cache_version_bumped(self):
        """sw.js CACHE_NAME must be defined with dynamic CI/CD replacement format."""
        self.assertRegex(self.sw_content, r"const CACHE_NAME = 'yt-player-cache-[^']+';")

    def test_sw_thumbnail_cache_first_zero_revalidation(self):
        """sw.js must serve cached thumbnails strictly cache-first with zero background revalidation fetches."""
        self.assertNotIn("event.waitUntil(revalidatePromise)", self.sw_content)
        self.assertRegex(
            self.sw_content,
            r"const\s+validCached\s*=\s*\(cached\s*&&\s*cached\.type\s*!==\s*'opaque'\s*&&\s*cached\.ok\)\s*\?\s*cached\s*:\s*null;\s*if\s*\(validCached\)\s*\{\s*return\s+validCached;\s*\}"
        )
        self.assertIn("cache.match(event.request.url, { ignoreSearch: true })", self.sw_content)
        self.assertIn("'X-Thumb-Verified': '1'", self.sw_content)
        self.assertIn("cache.put(event.request.url, new Response(buf, { status: 200, headers: writeHeaders }))", self.sw_content)

        browser_candidates = [
            os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\EdgeCore\154.0.4258.53\msedge.exe",
            r"C:\Program Files (x86)\Microsoft\EdgeCore\152.0.4191.66\msedge.exe",
        ]
        browser_path = next((p for p in browser_candidates if p and os.path.exists(p)), None)
        if not browser_path:
            return

        import json, subprocess, tempfile
        sw_json = json.dumps(self.sw_content).replace("</", "<\\/")
        html = f"""<!DOCTYPE html><html><head><script>
        window.__listeners = {{}};
        window.__swFetches = [];
        window.__thumbEntries = new Map([
            ['https://music.invalid/Songs/thumbnails/CACHED1.webp?v=old', new Response('cached-webp-bytes', {{ status: 200, headers: {{ 'Content-Type': 'image/webp' }} }})]
        ]);
        const __swSelf = {{
            addEventListener(type, fn) {{ window.__listeners[type] = fn; }},
            skipWaiting() {{}}
        }};
        const __swCaches = {{
            open(name) {{
                return Promise.resolve({{
                    match(req, opts) {{
                        const raw = typeof req === 'string' ? req : req.url;
                        const key = (opts && opts.ignoreSearch) ? raw.split('?')[0] : raw;
                        for (const [k, v] of window.__thumbEntries.entries()) {{
                            if (((opts && opts.ignoreSearch) ? k.split('?')[0] : k) === key) return Promise.resolve(v.clone());
                        }}
                        return Promise.resolve(undefined);
                    }},
                    put(k, v) {{ window.__thumbEntries.set(typeof k === 'string' ? k : k.url, v); return Promise.resolve(); }},
                    delete() {{ return Promise.resolve(true); }},
                    keys() {{ return Promise.resolve([]); }}
                }});
            }},
            match() {{ return Promise.resolve(undefined); }},
            keys() {{ return Promise.resolve([]); }}
        }};
        const __swFetch = function(req) {{
            window.__swFetches.push(typeof req === 'string' ? req : req.url);
            return Promise.resolve(new Response('net-bytes', {{ status: 200, headers: {{ 'Content-Type': 'image/webp' }} }}));
        }};
        (async function() {{
            const swSrc = {sw_json};
            new Function('self', 'caches', 'fetch', swSrc)(__swSelf, __swCaches, __swFetch);

            let hitPromise = null;
            window.__listeners['fetch']({{
                request: {{ method: 'GET', url: 'https://music.invalid/Songs/thumbnails/CACHED1.webp?v=new' }},
                respondWith(p) {{ hitPromise = p; }},
                waitUntil() {{ throw new Error('waitUntil must not be called for cached thumbnails'); }}
            }});
            const hitRes = await hitPromise;
            const hitText = await hitRes.text();
            const fetchesAfterHit = window.__swFetches.length;

            let missPromise = null;
            window.__listeners['fetch']({{
                request: {{ method: 'GET', url: 'https://music.invalid/Songs/thumbnails/UNCACHED2.webp?v=1' }},
                respondWith(p) {{ missPromise = p; }},
                waitUntil() {{}}
            }});
            const missRes = await missPromise;
            const missText = await missRes.text();
            return {{ hitStatus: hitRes.status, hitText, fetchesAfterHit, missStatus: missRes.status, missText, totalFetches: window.__swFetches.length }};
        }})().catch(e => ({{ error: String(e && (e.stack || e)) }})).then(r => {{
            const pre = document.createElement('pre');
            pre.id = 'sw-res';
            pre.textContent = JSON.stringify(r);
            document.body.appendChild(pre);
        }});
        </script></head><body></body></html>"""
        with tempfile.TemporaryDirectory() as udir:
            with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
                tf.write(html)
                tf_path = tf.name
            try:
                proc = subprocess.run(
                    [browser_path, "--headless=new", "--disable-gpu", "--no-sandbox", "--virtual-time-budget=2000", f"--user-data-dir={udir}", "--dump-dom", tf_path],
                    capture_output=True, text=True, timeout=20, encoding="utf-8"
                )
            finally:
                if os.path.exists(tf_path):
                    os.remove(tf_path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        m = re.search(r'<pre id="sw-res">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(m, proc.stdout[-1000:])
        res = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&"))
        self.assertNotIn("error", res, res.get("error"))
        self.assertEqual(res["hitText"], "cached-webp-bytes")
        self.assertEqual(res["fetchesAfterHit"], 0)
        self.assertEqual(res["missText"], "net-bytes")
        self.assertEqual(res["totalFetches"], 1)

    def test_utils_thumbnail_cache_busting(self):
        """utils.js getThumbUrl must append color-derived cache-busting query parameter."""
        self.assertIn("const colorKey = track.color ? String(track.color).replace('#', '').trim() : '';", self.utils_content)
        self.assertIn("?v=${encodeURIComponent(colorKey)}", self.utils_content)

    def test_worker_thumbnail_revalidation_headers(self):
        """worker.js must serve webp thumbnails with revalidation headers and exclude from immutable extensions."""
        if not self.worker_content:
            return
        self.assertIn("const IMMUTABLE_MEDIA_EXTENSIONS = /\\.(webm|opus|m4a|aac|lrc)$/i;", self.worker_content)
        self.assertNotIn("webp", "webm|opus|m4a|aac|lrc")
        self.assertIn("const isThumbnail = /\\.webp$/i.test(cleanPath);", self.worker_content)
        self.assertIn('"public, max-age=604800, stale-while-revalidate=2592000"', self.worker_content)

    def test_sw_database_persistent_cache_whitelist(self):
        """sw.js must define dedicated DB_CACHE and preserve it during cache activation purge."""
        self.assertIn("const DB_CACHE = 'yt-player-databases';", self.sw_content)
        self.assertIn("cacheName !== DB_CACHE", self.sw_content)

    def test_sw_database_swr_strategy(self):
        """sw.js must implement Stale-While-Revalidate with waitUntil for database requests."""
        self.assertIn("event.waitUntil(networkFetch)", self.sw_content)
        self.assertIn("fetch(event.request, { cache: 'no-store' })", self.sw_content)

    def test_sw_database_timeout_race_and_fallback(self):
        """sw.js must use timeout race for cache-busting queries and fallback to dbCache.match."""
        self.assertIn("dbCache.put(cleanUrl", self.sw_content)
        self.assertIn("await dbCache.match(cleanUrl)", self.sw_content)

    def test_utils_indexeddb_and_caching_helpers(self):
        """utils.js must provide IndexedDB mirror and multi-tier persistent caching helpers."""
        self.assertIn("openPlaylistIDB", self.utils_content)
        self.assertIn("savePlaylistToIDB", self.utils_content)
        self.assertIn("getPlaylistFromIDB", self.utils_content)
        self.assertIn("getAllPlaylistsFromIDB", self.utils_content)
        self.assertIn("getCachedPlaylistDatabase", self.utils_content)
        self.assertIn("storePlaylistDatabaseInAllCaches", self.utils_content)
        self.assertIn("seedOfflineDatabases", self.utils_content)

    def test_playback_load_playlist_busts_cache(self):
        """playback.js loadPlaylist must append timestamp and no-store to network fetch."""
        self.assertRegex(
            self.playback_content,
            r'_Playlist_Database\.json\?t=\$\{Date\.now\(\)\}',
            "dbUrl must include ?t=${Date.now()}"
        )
        self.assertIn("fetch(dbUrl, { cache: 'no-store' })", self.playback_content)

    def test_playback_offline_resilience_and_empty_state(self):
        """playback.js must feature actionable offline empty state, timeout race, and multi-tier fallback."""
        self.assertIn("showOfflinePlaylistEmptyState", self.playback_content)
        self.assertIn("retry-playlist-btn", self.playback_content)
        self.assertIn("12000", self.playback_content)
        self.assertIn("getCachedPlaylistDatabase(folderName)", self.playback_content)

    def test_utils_base_url_trimmed(self):
        """utils.js baseUrl must be trimmed to avoid leading-whitespace URL corruption."""
        self.assertIn('("__API_GATEWAY_URL__" || "").trim().replace', self.utils_content)

    def test_sw_database_timeout_headroom(self):
        """sw.js must use 12000ms timeout for database requests to accommodate wearable proxies."""
        self.assertIn("setTimeout(() => controller.abort(), 12000)", self.sw_content)

    def test_playback_has_robust_change_detection(self):
        """playback.js must define isPlaylistDataIdentical and use it in applyPlaylistData and applyNormalizedDataInChunks."""
        self.assertIn("isPlaylistDataIdentical", self.playback_content)
        self.assertIn("isPlaylistDataIdentical(prevData, normalizedData)", self.playback_content)
        self.assertIn("isPlaylistDataIdentical(prevData, rawData)", self.playback_content)
        self.assertNotIn("i += 50", self.playback_content)

    def test_main_warm_remaining_playlists_busts_cache(self):
        """main.js warmRemainingPlaylists must append timestamp and no-store."""
        self.assertRegex(
            self.main_content,
            r'_Playlist_Database\.json\?t=\$\{Date\.now\(\)\}',
            "warmRemainingPlaylists must include ?t=${Date.now()}"
        )

    def test_main_startup_seeding_and_cache_sync(self):
        """main.js must call seedOfflineDatabases on boot and sync databases to all caches."""
        self.assertIn("seedOfflineDatabases()", self.main_content)
        self.assertIn("storePlaylistDatabaseInAllCaches", self.main_content)

    def test_sw_message_listener_skip_waiting_and_purge(self):
        """sw.js must listen for message events and handle SKIP_WAITING and PURGE_STATIC_CACHE."""
        self.assertIn("self.addEventListener('message'", self.sw_content)
        self.assertIn("event.data.type === 'SKIP_WAITING'", self.sw_content)
        self.assertIn("self.skipWaiting()", self.sw_content)
        self.assertIn("event.data.type === 'PURGE_STATIC_CACHE'", self.sw_content)
        self.assertIn("k.startsWith('yt-player-cache')", self.sw_content)

    def test_sw_navigation_bypasses_cache_on_forced_update(self):
        """sw.js navigation fallback must bypass cache when cache-busting v parameter is present."""
        self.assertIn("navUrl.searchParams.has('v')", self.sw_content)
        self.assertRegex(
            self.sw_content,
            r'if\s*\(\s*navUrl\.searchParams\.has\([\'"]v[\'"]\)\s*\)\s*\{[\s\S]*?fetch\(event\.request\)'
        )

    def test_sw_navigation_rate_limit_fallback(self):
        """sw.js must validate response status and content-type, falling back to scoped cached shell on 429/Error 1015."""
        self.assertIn("response.ok && contentType.includes('text/html')", self.sw_content)
        self.assertIn("activeCache.match('./', { ignoreSearch: true })", self.sw_content)
        self.assertIn("activeCache.match('./index.html', { ignoreSearch: true })", self.sw_content)
        self.assertIn("matchScopedShell()", self.sw_content)
        self.assertNotIn("caches.match('./', { ignoreSearch: true })", self.sw_content)

    def test_sw_branch_isolation_and_independent_clones(self):
        """Root SW skips /dev/, isolates branch caches and shell caches, uses distinct clones, and main.js/playback.js scope /dev/."""
        self.assertIn("if (swScopePath === '/' && (reqUrl.pathname === '/dev' || reqUrl.pathname.startsWith('/dev/'))) return;", self.sw_content)
        self.assertIn("function isOtherBranchCache(cacheName)", self.sw_content)
        self.assertIn("&& !isOtherBranchCache(cacheName)", self.sw_content)
        self.assertIn("&& !isOtherBranchCache(k)", self.sw_content)
        self.assertIn("const cloneForActive = response.clone();", self.sw_content)
        self.assertIn("const cloneForRoot = response.clone();", self.sw_content)
        self.assertIn("const cloneForShell = response.clone();", self.sw_content)
        self.assertIn("const isBareDev = (window.location.pathname === '/dev');", self.playback_content)
        self.assertIn("navigator.serviceWorker.getRegistration(new URL(scopePath, window.location.origin).href)", self.main_content)
        # Verify runtime branch isolation logic via Node
        import subprocess
        helper_test = """
const vm = require('vm');
const fnSrc = process.argv[1];
const check = (active, target) => {
  const ctx = { CACHE_NAME: active };
  vm.createContext(ctx);
  vm.runInContext(fnSrc, ctx);
  return ctx.isOtherBranchCache(target);
};
console.log(JSON.stringify({
  devKeepsMain: check('yt-player-cache-dev-aaa', 'yt-player-cache-main-bbb'),
  devKeepsMainShell: check('yt-player-cache-dev-aaa', 'yt-player-shell-v1'),
  devPurgesOldDev: !check('yt-player-cache-dev-aaa', 'yt-player-cache-dev-old'),
  mainKeepsDev: check('yt-player-cache-main-bbb', 'yt-player-cache-dev-aaa'),
  mainKeepsDevShell: check('yt-player-cache-main-bbb', 'yt-player-shell-dev-v1'),
  mainPurgesOldMain: !check('yt-player-cache-main-bbb', 'yt-player-cache-main-old'),
  devPurgesLegacy: !check('yt-player-cache-dev-aaa', 'yt-player-cache-v162'),
}));
"""
        import re, json
        m = re.search(r"(function isOtherBranchCache\(cacheName\)\s*\{[\s\S]*?\n\})", self.sw_content)
        self.assertIsNotNone(m)
        out = subprocess.check_output(["node", "-e", helper_test, m.group(1)], text=True)
        res = json.loads(out.strip())
        for k, v in res.items():
            self.assertTrue(v, f"{k} expected True")

    def test_sw_purge_static_cache_avoids_network_flood(self):
        """sw.js PURGE_STATIC_CACHE must delete stale caches without firing parallel reload floods."""
        self.assertNotIn("fetch(asset, { cache: 'reload' })", self.sw_content)

    def test_main_purge_preserves_active_cache(self):
        """main.js executeSitePurgeAndReload must preserve active build caches to avoid blank-screen on rate limit."""
        self.assertIn("key !== 'yt-player-cache-v153'", self.main_content)
        self.assertIn("!key.includes('-main-')", self.main_content)
        self.assertIn("!key.includes('-dev-')", self.main_content)
        self.assertIn("key !== 'yt-player-shell-v1'", self.main_content)
        self.assertIn("key !== 'yt-player-shell-dev-v1'", self.main_content)

    def test_sw_dedicated_shell_cache(self):
        """sw.js must define and preserve immutable SHELL_CACHE to guarantee zero error screen exposure."""
        self.assertIn("const SHELL_CACHE = 'yt-player-shell-v1';", self.sw_content)
        self.assertIn("cacheName !== SHELL_CACHE", self.sw_content)
        self.assertIn("ignoreSearch: true", self.sw_content)

    def test_apply_normalized_data_captures_target_track_id_early(self):
        """applyNormalizedDataInChunks must capture targetTrackId before chunk slicing and filter with isValidTrackItem."""
        self.assertIn("let capturedTargetTrackId = null;", self.playback_content)
        self.assertIn("const validRawData = (typeof isValidTrackItem === 'function') ? rawData.filter(isValidTrackItem) : rawData;", self.playback_content)
        self.assertIn("targetTrackId = capturedTargetTrackId;", self.playback_content)

    def test_store_playlist_database_filters_invalid_items(self):
        """storePlaylistDatabaseInAllCaches must filter invalid items before saving to IndexedDB and Cache API."""
        self.assertIn("const validData = rawData.filter(isValidTrackItem);", self.utils_content)
        self.assertIn("savePlaylistToIDB(folderName, validData);", self.utils_content)
        self.assertIn("JSON.stringify(validData)", self.utils_content)
        self.assertIn("window.isValidTrackItem = isValidTrackItem;", self.utils_content)

    def test_is_valid_track_item_rejects_zero_duration_skeletons(self):
        """isValidTrackItem must reject unverified zero duration and suspected dead items without media."""
        self.assertIn("function isZeroOrInvalidDuration(dur)", self.utils_content)
        self.assertIn("if (isZeroOrInvalidDuration(item.duration)) return false;", self.utils_content)
        self.assertIn("if (isZeroOrInvalidDuration(item[3])) return false;", self.utils_content)
        self.assertIn("if (item.lifecycle_status === 'suspected_dead' && !item.file_path && !item.audio_path) return false;", self.utils_content)

    def test_sw_activate_purges_low_res_cached_webp_thumbnails(self):
        """sw.js activate must evict <480px cached WebP entries while keeping >=480px thumbnails."""
        self.assertIn("function parseWebpDims(b)", self.sw_content)
        self.assertIn("if (dims && (dims[0] < 480 || dims[1] < 480))", self.sw_content)

        browser_candidates = [
            os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\EdgeCore\154.0.4258.53\msedge.exe",
            r"C:\Program Files (x86)\Microsoft\EdgeCore\152.0.4191.66\msedge.exe",
        ]
        browser_path = next((p for p in browser_candidates if p and os.path.exists(p)), None)
        if not browser_path:
            return

        import json, struct, subprocess, tempfile
        vp8_270 = list(
            b"RIFF\x24\x00\x00\x00WEBPVP8 \x18\x00\x00\x00\x30\x01\x00\x9d\x01\x2a"
            + struct.pack("<HH", 270, 270)
            + b"\x00\x00"
        )
        vp8_720 = list(
            b"RIFF\x24\x00\x00\x00WEBPVP8 \x18\x00\x00\x00\x30\x01\x00\x9d\x01\x2a"
            + struct.pack("<HH", 720, 720)
            + b"\x00\x00"
        )
        sw_json = json.dumps(self.sw_content).replace("</", "<\\/")
        html = f"""<!DOCTYPE html><html><head><script>
        window.__listeners = {{}};
        window.__thumbMap = new Map([
            ['https://music.invalid/Driving/thumbnails/7ze0VNqAoI4.webp', new Response(new Uint8Array({json.dumps(vp8_270)}), {{ status: 200, headers: {{ 'Content-Type': 'image/webp' }} }})],
            ['https://music.invalid/Driving/thumbnails/CLEAN720.webp', new Response(new Uint8Array({json.dumps(vp8_720)}), {{ status: 200, headers: {{ 'Content-Type': 'image/webp' }} }})]
        ]);
        const __swSelf = {{ addEventListener(t, fn) {{ window.__listeners[t] = fn; }}, skipWaiting() {{}} }};
        const __swClients = {{ claim() {{ return Promise.resolve(); }} }};
        const __swCaches = {{
            open(name) {{
                return Promise.resolve({{
                    keys() {{ return Promise.resolve(name === 'yt-player-thumbs' ? Array.from(window.__thumbMap.keys()) : []); }},
                    match(k) {{ const v = window.__thumbMap.get(k); return Promise.resolve(v ? v.clone() : undefined); }},
                    put() {{ return Promise.resolve(); }},
                    delete(k) {{ return Promise.resolve(window.__thumbMap.delete(k)); }}
                }});
            }},
            keys() {{ return Promise.resolve(['yt-player-cache-v162', 'yt-player-thumbs']); }},
            delete() {{ return Promise.resolve(true); }}
        }};
        (async function() {{
            const swSrc = {sw_json};
            new Function('self', 'caches', 'clients', swSrc)(__swSelf, __swCaches, __swClients);
            let actPromise = null;
            window.__listeners['activate']({{ waitUntil(p) {{ actPromise = p; }} }});
            await actPromise;
            return {{ remaining: Array.from(window.__thumbMap.keys()) }};
        }})().catch(e => ({{ error: String(e && (e.stack || e)) }})).then(r => {{
            const pre = document.createElement('pre');
            pre.id = 'sw-act-res';
            pre.textContent = JSON.stringify(r);
            document.body.appendChild(pre);
        }});
        </script></head><body></body></html>"""
        with tempfile.TemporaryDirectory() as udir:
            with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
                tf.write(html)
                tf_path = tf.name
            try:
                proc = subprocess.run(
                    [browser_path, "--headless=new", "--disable-gpu", "--no-sandbox", "--virtual-time-budget=2000", f"--user-data-dir={udir}", "--dump-dom", tf_path],
                    capture_output=True, text=True, timeout=20, encoding="utf-8"
                )
            finally:
                if os.path.exists(tf_path):
                    os.remove(tf_path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        m = re.search(r'<pre id="sw-act-res">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(m, proc.stdout[-1000:])
        res = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&"))
        self.assertNotIn("error", res, res.get("error"))
        self.assertEqual(res["remaining"], ["https://music.invalid/Driving/thumbnails/CLEAN720.webp"])

if __name__ == '__main__':
    unittest.main()

