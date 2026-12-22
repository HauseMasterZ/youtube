import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest


class TestMiniplayerRecenterAndTitleClick(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.base_dir = base_dir
        with open(os.path.join(base_dir, "js", "ui.js"), "r", encoding="utf-8") as f:
            cls.ui_js = f.read()
        with open(os.path.join(base_dir, "js", "main.js"), "r", encoding="utf-8") as f:
            cls.main_js = f.read()
        with open(os.path.join(base_dir, "js", "playback.js"), "r", encoding="utf-8") as f:
            cls.playback_js = f.read()
        with open(os.path.join(base_dir, "css", "style.css"), "r", encoding="utf-8") as f:
            cls.style_css = f.read()

    def test_current_title_uses_default_cursor_and_blocks_miniplayer_expand(self):
        title_css = re.search(r"#current-title\s*\{([\s\S]*?)\}", self.style_css)
        self.assertIsNotNone(title_css, "#current-title CSS rule not found")
        self.assertIn("cursor: default;", title_css.group(1))
        self.assertNotRegex(self.style_css, r"#current-title[^{]*\{[^}]*cursor:\s*pointer")

        np_click = re.search(r'nowPlaying\.addEventListener\("click",\s*\(e\)\s*=>\s*\{([\s\S]*?)\n    \}\);', self.main_js)
        self.assertIsNotNone(np_click, "nowPlaying click listener not found")
        self.assertIn("#current-title", np_click.group(1))
        self.assertIn("window.history.scrollRestoration = 'manual';", self.main_js)
        self.assertIn("let lastCommittedActiveKey = null;", self.playback_js)
        self.assertIn("lastCommittedActiveKey !== nextTrackKey", self.playback_js)

    def test_headless_mobile_scoped_recenter_scroll_lock_and_title_click(self):
        candidates = [
            os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            shutil.which("chrome") or "",
            shutil.which("chromium") or "",
        ]
        browser = next((p for p in candidates if p and os.path.exists(p)), None)
        if not browser:
            self.skipTest("No Chromium browser found")

        scroll_playlist_start = self.ui_js.index("    function scrollPlaylistTo(top) {")
        scroll_playlist_end = self.ui_js.index("\n    if (typeof window !== 'undefined') {", scroll_playlist_start)
        scroll_playlist_code = self.ui_js[scroll_playlist_start:scroll_playlist_end]

        scroll_to_track_start = self.ui_js.index("    function scrollToTrack(originalIndex")
        scroll_to_track_end = self.ui_js.index("    function setPlayUI(", scroll_to_track_start)
        scroll_to_track_code = self.ui_js[scroll_to_track_start:scroll_to_track_end]

        scroll_guard_start = self.main_js.index("    let lastKnownPlaylistScrollTop = 0;")
        scroll_guard_end = self.main_js.index("    function onUserScrollGesture()", scroll_guard_start)
        scroll_guard_code = self.main_js[scroll_guard_start:scroll_guard_end]

        scroll_listener_start = self.main_js.index('    window.addEventListener("scroll", () => {')
        scroll_listener_end = self.main_js.index("    ['touchstart', 'touchmove', 'wheel'].forEach", scroll_listener_start)
        scroll_listener_code = self.main_js[scroll_listener_start:scroll_listener_end]

        popstate_start = self.main_js.index('    window.addEventListener("popstate", (e) => {')
        popstate_end = self.main_js.index("    lyricsToggleHint.addEventListener('click',", popstate_start)
        popstate_code = self.main_js[popstate_start:popstate_end]

        title_helper_start = self.main_js.index("    function recenterViewportToActiveTrack() {")
        title_helper_end = self.main_js.index('    const currentChannelEl = document.getElementById("current-channel");', title_helper_start)
        title_helper_code = self.main_js[title_helper_start:title_helper_end]

        np_handlers_start = self.main_js.index('    nowPlaying.addEventListener("click", (e) => {')
        np_handlers_end = self.main_js.index('    btnCollapse.addEventListener("click",', np_handlers_start)
        np_handlers_code = self.main_js[np_handlers_start:np_handlers_end]

        play_from_pl_start = self.playback_js.index("    function playFromPlaylist(playlist, trackIndex")
        play_from_pl_end = self.playback_js.index("\n    window.playTrackSelection = playTrackSelection;", play_from_pl_start)
        play_from_pl_code = self.playback_js[play_from_pl_start:play_from_pl_end]

        exec_track_flag_start = self.playback_js.index("        const nextTrackKey = `${targetPlaylist}:${originalIndex}`;")
        exec_track_flag_end = self.playback_js.index("        if (window.enqueuedTrackKeys)", exec_track_flag_start)
        exec_track_flag_code = self.playback_js[exec_track_flag_start:exec_track_flag_end]

        html = f"""<!DOCTYPE html><html><head><style>
        #current-title {{ cursor: default; }}
        </style></head><body>
        <select id="playlist-select"><option value="Gym">Gym</option><option value="Songs">Songs</option></select>
        <input id="search-input" value="">
        <div id="playlist-container"><ul id="track-list"></ul><div id="playlist-message"></div></div>
        <div id="now-playing"><h1 id="current-title">Track</h1><div id="current-channel">Artist</div></div>
        <pre id="res"></pre>
        <script>
        window.addEventListener('error', (ev) => {{
            document.getElementById('res').textContent = JSON.stringify({{ err: String(ev.message || ev.error), line: ev.lineno }});
        }});
        </script>
        <script>
        const ITEM_HEIGHT = 60;
        const playlistSelect = document.getElementById('playlist-select');
        const searchInput = document.getElementById('search-input');
        const playlistContainer = document.getElementById('playlist-container');
        const trackList = document.getElementById('track-list');
        const playlistMessage = document.getElementById('playlist-message');
        const nowPlaying = document.getElementById('now-playing');
        let lastValidPlaylist = 'Gym';
        let lastUserScrollTime = 0;
        let isScrollingFast = false;
        let lastStartIndex = -1;
        let lastEndIndex = -1;
        let poolInitialized = true;
        let searchDebounceTimer = null;
        let shuffleMode = 1;
        let playQueue = [];
        let queueIndex = 0;
        let queueBasePlaylist = 'Gym';
        let lastCommittedActiveKey = 'Gym:5';
        let virtualScrollY = 0;
        let globalActivePlaylist = 'Gym';
        let globalActiveOriginalIndex = 5;
        let allDatabases = {{
            Gym: Array.from({{ length: 40 }}, (_, i) => ({{ id: 'g' + i, title: 'Gym ' + i }})),
            Songs: Array.from({{ length: 40 }}, (_, i) => ({{ id: 's' + i, title: 'Song ' + i }}))
        }};
        let currentPlaylistData = allDatabases.Gym;
        let filteredIndices = currentPlaylistData.map((_, i) => ({{ playlist: 'Gym', index: i }}));
        trackList.style.height = (filteredIndices.length * ITEM_HEIGHT) + 'px';
        window.lyricsActive = false;
        window.isProgrammaticPlaylistScroll = false;
        window._progScrollTimer = null;
        window.enqueuedTrackKeys = new Set();
        window.scrollTo = (opts) => {{
            virtualScrollY = Math.max(0, typeof opts === 'object' ? Number(opts.top) || 0 : Number(opts) || 0);
        }};
        Object.defineProperty(window, 'scrollY', {{ get: () => virtualScrollY, configurable: true }});
        Object.defineProperty(window, 'pageYOffset', {{ get: () => virtualScrollY, configurable: true }});
        Object.defineProperty(window, 'innerWidth', {{ get: () => 390, configurable: true }});
        function isRootScrollMode() {{ return true; }}
        function getPlaylistViewportHeight() {{ return 844; }}
        function getPlaylistScrollTop() {{ return virtualScrollY; }}
        function getTrackListTopOffset() {{ return 100; }}
        function isOverlayBlockingRootScroll() {{ return nowPlaying.classList.contains('expanded') || Boolean(window.lyricsActive); }}
        function scheduleVirtualRender() {{ renderVirtualTracks(); }}
        function onUserScrollGesture() {{ lastUserScrollTime = Date.now(); }}
        function dismissSoftKeyboardForPlayer() {{}}
        function pushHistoryState() {{}}
        function syncArtWidth() {{}}
        function updatePlaylistScrollArrow() {{}}
        function closeLyricsUI() {{}}
        function generateQueue() {{}}
        const renderedActive = [];
        function renderVirtualTracks() {{
            renderedActive.length = 0;
            renderedActive.push(globalActivePlaylist + ':' + globalActiveOriginalIndex + '@y=' + virtualScrollY);
        }}
        function expectedCenterY(idx) {{
            const scrollPos = idx * ITEM_HEIGHT;
            const containerHeight = Math.max(120, getPlaylistViewportHeight() - 75);
            return Math.max(0, scrollPos - (containerHeight / 2) + (ITEM_HEIGHT / 2)) + getTrackListTopOffset();
        }}
        function executePlayback(uiOnly = false, isHistoryNav = false, forceScroll = false, resumePosition = null, allowScroll = true) {{
            const targetPlaylist = queueBasePlaylist || globalActivePlaylist || playlistSelect.value;
            const originalIndex = queueIndex;
            {exec_track_flag_code}
            scrollToTrack(originalIndex, forceScroll, allowScroll);
        }}

        {scroll_playlist_code}
        {scroll_to_track_code}
        {scroll_guard_code}
        {scroll_listener_code}
        {popstate_code}
        {title_helper_code}
        {np_handlers_code}
        {play_from_pl_code}

        const out = {{}};
        out.titleCursor = getComputedStyle(document.getElementById('current-title')).cursor;

        // 1. Expand miniplayer WITHOUT changing track, manually scrolled to y=500 -> collapse must preserve y=500
        virtualScrollY = 500;
        lastKnownPlaylistScrollTop = 500;
        nowPlaying.classList.add('expanded');
        window._trackChangedWhileExpanded = false;
        window.dispatchEvent(new PopStateEvent('popstate', {{ state: null }}));
        out.collapseNoChangeY = virtualScrollY;
        out.collapseNoChangeExpanded = nowPlaying.classList.contains('expanded');

        // 2. Expand miniplayer, skip via REAL playFromPlaylist() (which overwrites globalActive* BEFORE executePlayback!),
        //    then delayed scroll event fires AFTER programmatic flag cleared -> must NOT snap back to 500,
        //    and collapsing via popstate (even if playlistSelect drifted back to Gym) must recenter to Songs:25
        nowPlaying.classList.add('expanded');
        playFromPlaylist('Songs', 25, true);
        const expected25 = expectedCenterY(25);
        out.flagSetByRealPlayFromPlaylist = window._trackChangedWhileExpanded === true;
        out.afterExpandedScrollY = virtualScrollY;
        window.isProgrammaticPlaylistScroll = false;
        window.dispatchEvent(new Event('scroll'));
        out.afterDelayedScrollWhileExpandedY = virtualScrollY;

        // Simulate mobile drift + playlist view mismatch before collapse -> popstate must still recenter to Songs:25
        virtualScrollY = 123;
        playlistSelect.value = 'Gym';
        window.dispatchEvent(new PopStateEvent('popstate', {{ state: null }}));
        out.afterCollapseWithChangeY = virtualScrollY;
        out.afterCollapseWithChangePl = playlistSelect.value;
        out.expected25 = expected25;
        out.flagClearedAfterCollapse = window._trackChangedWhileExpanded === false;

        // 3. Collapsed mobile miniplayer: tapping #current-title must NOT expand miniplayer,
        //    must ignore right-click, and must switch playlist + clear search + recenter on left-click
        playlistSelect.value = 'Gym';
        currentPlaylistData = allDatabases.Gym;
        searchInput.value = 'nomatch';
        filteredIndices = [];
        virtualScrollY = 0;

        const titleEl = document.getElementById('current-title');
        titleEl.dispatchEvent(new MouseEvent('click', {{ bubbles: true, button: 2 }}));
        out.afterRightClickY = virtualScrollY;
        out.afterRightClickPl = playlistSelect.value;

        titleEl.dispatchEvent(new MouseEvent('click', {{ bubbles: true, button: 0 }}));
        out.afterLeftClickPl = playlistSelect.value;
        out.afterLeftClickSearch = searchInput.value;
        out.afterLeftClickY = virtualScrollY;
        out.afterLeftClickExpanded = nowPlaying.classList.contains('expanded');

        // 4. Expanded miniplayer: left-click #current-title recenters underlying viewport without closing
        nowPlaying.classList.add('expanded');
        globalActiveOriginalIndex = 30;
        virtualScrollY = 0;
        titleEl.dispatchEvent(new MouseEvent('click', {{ bubbles: true, button: 0 }}));
        out.expected30 = expectedCenterY(30);
        out.afterExpandedTitleClickY = virtualScrollY;
        out.afterExpandedTitleClickStaysExpanded = nowPlaying.classList.contains('expanded');

        document.getElementById('res').textContent = JSON.stringify(out);
        </script></body></html>"""

        with tempfile.TemporaryDirectory() as udir:
            tf_path = os.path.join(udir, "recenter_test.html")
            with open(tf_path, "w", encoding="utf-8") as tf:
                tf.write(html)
            proc = subprocess.run(
                [
                    browser,
                    "--headless=new",
                    "--disable-gpu",
                    "--no-sandbox",
                    "--virtual-time-budget=2000",
                    f"--user-data-dir={udir}",
                    "--dump-dom",
                    tf_path,
                ],
                capture_output=True,
                text=True,
                timeout=20,
                encoding="utf-8",
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        m = re.search(r'<pre id="res">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(m, proc.stdout[-800:])
        raw = m.group(1).replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
        data = json.loads(raw)
        self.assertNotIn("err", data, data.get("err"))

        self.assertEqual(data["titleCursor"], "default")
        self.assertEqual(data["collapseNoChangeY"], 500)
        self.assertFalse(data["collapseNoChangeExpanded"])
        self.assertTrue(data["flagSetByRealPlayFromPlaylist"])
        self.assertEqual(data["afterExpandedScrollY"], data["expected25"])
        self.assertEqual(data["afterDelayedScrollWhileExpandedY"], data["expected25"])
        self.assertEqual(data["afterCollapseWithChangeY"], data["expected25"])
        self.assertEqual(data["afterCollapseWithChangePl"], "Songs")
        self.assertTrue(data["flagClearedAfterCollapse"])
        self.assertEqual(data["afterRightClickY"], 0)
        self.assertEqual(data["afterRightClickPl"], "Gym")
        self.assertEqual(data["afterLeftClickPl"], "Songs")
        self.assertEqual(data["afterLeftClickSearch"], "")
        self.assertEqual(data["afterLeftClickY"], data["expected25"])
        self.assertFalse(data["afterLeftClickExpanded"])
        self.assertEqual(data["afterExpandedTitleClickY"], data["expected30"])
        self.assertTrue(data["afterExpandedTitleClickStaysExpanded"])


if __name__ == "__main__":
    unittest.main()
