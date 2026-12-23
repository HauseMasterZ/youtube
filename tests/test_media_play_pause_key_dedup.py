import json
import os
import re
import subprocess
import unittest


BASE_DIR = os.path.dirname(os.path.dirname(__file__))


def _read(rel_path):
    with open(os.path.join(BASE_DIR, rel_path), "r", encoding="utf-8") as f:
        return f.read()


class TestMediaPlayPauseKeyDedup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main_src = _read("js/main.js")
        cls.ms_src = _read("js/mediaSession.js")

    def test_no_keyup_or_keypress_listeners(self):
        """Ensure duplicate play/pause toggles do not stem from keyup/keypress listeners."""
        self.assertNotRegex(self.main_src, r"addEventListener\(\s*['\"](?:keyup|keypress)['\"]")
        self.assertNotRegex(self.ms_src, r"addEventListener\(\s*['\"](?:keyup|keypress)['\"]")

    def test_symmetric_dedup_guards_in_source(self):
        """MediaPlayPause/MediaPlay/MediaPause keydown ignores e.repeat and stamps _lastMediaKeyActionTime; mediaSession play/pause/playpause check isRecentMediaKeyAction."""
        self.assertIn("const isRecentMediaKeyAction = () => (", self.ms_src)
        self.assertIn("Date.now() - window._lastMediaKeyActionTime < 400", self.ms_src)
        for key in ("MediaPlayPause", "MediaPlay", "MediaPause"):
            self.assertRegex(
                self.main_src,
                rf"e\.key\s*===\s*['\"]{key}['\"][\s\S]{{0,180}}if\s*\(\s*e\.repeat\s*\)\s*return;[\s\S]{{0,80}}if\s*\(\s*isRecentMediaSessionAction\(\)\s*\)\s*return;[\s\S]{{0,80}}window\._lastMediaKeyActionTime\s*=\s*Date\.now\(\);",
            )
        self.assertRegex(
            self.ms_src,
            r"function\s+handlePlayAction\(\)\s*\{\s*if\s*\(\s*isRecentMediaKeyAction\(\)\s*\)\s*return;",
        )
        self.assertRegex(
            self.ms_src,
            r"setActionHandler\(\s*['\"]pause['\"]\s*,\s*\(\)\s*=>\s*\{\s*if\s*\(\s*isRecentMediaKeyAction\(\)\s*\)\s*return;",
        )
        self.assertRegex(
            self.ms_src,
            r"setActionHandler\(\s*['\"]playpause['\"]\s*,\s*\(\)\s*=>\s*\{\s*if\s*\(\s*isRecentMediaKeyAction\(\)\s*\)\s*return;",
        )

    def test_runtime_bidirectional_media_play_pause_dedup(self):
        """Execute keydown and mediaSession dedup logic in Node to verify single toggle in both firing orders plus unfocused operation and e.repeat rejection."""
        keydown_match = re.search(
            r"(window\.addEventListener\('keydown',\s*\(e\)\s*=>\s*\{[\s\S]*?\n    \}\);)",
            self.main_src,
        )
        self.assertIsNotNone(keydown_match)
        helper_match = re.search(
            r"(const isRecentMediaKeyAction = \(\) => \([\s\S]*?\);)",
            self.ms_src,
        )
        self.assertIsNotNone(helper_match)

        node_script = f"""
const vm = require('vm');
let fakeNow = 1000;
let clickCount = 0;
let keydownHandler = null;
const FakeDate = {{ now: () => fakeNow }};

const sandbox = {{
  Date: FakeDate,
  console,
  isMobileDevice: false,
  settingsModal: {{ style: {{ display: 'none' }} }},
  playlistSelect: null,
  audioPlayer: {{ paused: false, switching: false, _playPending: false, _pendingSeek: null, currentTime: 10, duration: 200 }},
  seekBar: {{ max: '200' }},
  btnPlayPause: {{ click() {{ clickCount++; sandbox.audioPlayer.paused = !sandbox.audioPlayer.paused; sandbox.window.wasPausedByUser = sandbox.audioPlayer.paused; }} }},
  btnPrev: {{ click() {{}} }},
  btnNext: {{ click() {{}} }},
  btnRepeat: {{ click() {{}} }},
  btnShuffle: {{ click() {{}} }},
  snapToSearch() {{}},
  closeSettingsModal() {{}},
  document: {{ activeElement: null, body: {{}} }},
  window: {{
    wasPausedByUser: false,
    addEventListener(type, fn) {{ if (type === 'keydown') keydownHandler = fn; }},
  }},
}};
sandbox.document.body = sandbox.document.activeElement = {{}};
vm.createContext(sandbox);
vm.runInContext({json.dumps(keydown_match.group(1))} + '\\n' + {json.dumps(helper_match.group(1))} + '\\nthis._isRecentKey = isRecentMediaKeyAction;', sandbox);

const fireKey = (key, repeat = false) => keydownHandler({{
  key, code: key, repeat, ctrlKey: false, altKey: false, metaKey: false, shiftKey: false,
  target: {{ tagName: 'BODY', isContentEditable: false }},
  preventDefault() {{}},
}});
const fireMediaSession = (action) => {{
  if (sandbox._isRecentKey()) return false;
  sandbox.window._lastMediaSessionActionTime = fakeNow;
  clickCount++;
  sandbox.audioPlayer.paused = !sandbox.audioPlayer.paused;
  sandbox.window.wasPausedByUser = sandbox.audioPlayer.paused;
  return true;
}};

// Case 1: Focused PC - DOM keydown fires FIRST, OS mediaSession fires 20ms later
clickCount = 0;
fireKey('MediaPlayPause');
fakeNow += 20;
const msAfterKey = fireMediaSession('playpause');
const case1Clicks = clickCount;

// Case 2: Repeat keydown within same press is ignored
fakeNow += 50;
fireKey('MediaPlayPause', true);
const case2Clicks = clickCount;

// Case 3: OS mediaSession fires FIRST after cooldown, DOM keydown fires 20ms later
fakeNow += 500;
clickCount = 0;
const msFirst = fireMediaSession('playpause');
fakeNow += 20;
fireKey('MediaPlayPause');
const case3Clicks = clickCount;

// Case 4: Unfocused OS mediaSession only (no keydown) toggles cleanly every press
fakeNow += 500;
clickCount = 0;
const msUnfocused = fireMediaSession('playpause');
const case4Clicks = clickCount;

// Case 5: Discrete MediaPlay/MediaPause keydown blocks trailing mediaSession action
fakeNow += 500;
clickCount = 0;
sandbox.audioPlayer.paused = false;
sandbox.window.wasPausedByUser = false;
fireKey('MediaPause');
fakeNow += 15;
const msAfterMediaPause = fireMediaSession('pause');
const case5Clicks = clickCount;

console.log(JSON.stringify({{
  msAfterKey, case1Clicks, case2Clicks, msFirst, case3Clicks, msUnfocused, case4Clicks, msAfterMediaPause, case5Clicks
}}));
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
        self.assertFalse(data["msAfterKey"])
        self.assertEqual(data["case1Clicks"], 1)
        self.assertEqual(data["case2Clicks"], 1)
        self.assertTrue(data["msFirst"])
        self.assertEqual(data["case3Clicks"], 1)
        self.assertTrue(data["msUnfocused"])
        self.assertEqual(data["case4Clicks"], 1)
        self.assertFalse(data["msAfterMediaPause"])
        self.assertEqual(data["case5Clicks"], 1)


if __name__ == "__main__":
    unittest.main()
