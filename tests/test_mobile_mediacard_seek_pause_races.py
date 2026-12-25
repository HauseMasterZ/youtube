import json
import os
import re
import subprocess
import unittest


BASE_DIR = os.path.dirname(os.path.dirname(__file__))


def _read(rel_path):
    with open(os.path.join(BASE_DIR, rel_path), "r", encoding="utf-8") as f:
        return f.read()


class TestMobileMediaCardSeekPauseRaces(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dom_src = _read("js/dom.js")
        cls.ms_src = _read("js/mediaSession.js")
        cls.pb_src = _read("js/playback.js")
        cls.main_src = _read("js/main.js")

    def _run_node(self, script):
        proc = subprocess.run(
            ["node"],
            input=script,
            capture_output=True,
            text=True,
            timeout=15,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}")
        return json.loads(proc.stdout.strip())

    def test_no_raw_active_current_time_outside_dom_js(self):
        """mediaSession.js and main.js must read facade audioPlayer.currentTime, never raw active.currentTime."""
        self.assertNotIn("active.currentTime", self.ms_src)
        self.assertNotIn("active.currentTime", self.main_src)
        self.assertIn("updateMediaSessionPosition(this.currentTime, dur > 0 ? dur : null, 1.0, true);", self.dom_src)
        self.assertNotIn("updateMediaSessionPosition(this.active.currentTime", self.dom_src)

    def test_rapid_skip_burst_aborts_superseded_stream_and_guards_state(self):
        """isRapidSkipBurst aborts prior streamController, bumps _streamId, and guards playbackState."""
        burst_match = re.search(r"if\s*\(isRapidSkipBurst\)\s*\{([\s\S]*?)\n\s{8}\}", self.pb_src)
        self.assertIsNotNone(burst_match)
        block = burst_match.group(1)
        self.assertIn("audioPlayer._streamAbortController.abort()", block)
        self.assertIn("audioPlayer._streamId++", block)
        self.assertIn("if (hasMediaSession && !window.wasPausedByUser && !uiOnly)", block)

    def test_media_pause_key_handles_pending_seek(self):
        """Hardware MediaPause key treats active _pendingSeek as pausable."""
        self.assertIn(
            "if (!window.wasPausedByUser && (!audioPlayer.paused || audioPlayer.switching || audioPlayer._playPending || audioPlayer._pendingSeek !== null)) btnPlayPause.click();",
            self.main_src,
        )

    def test_runtime_dual_audio_buffer_wait_pause_and_internal_pause_balance(self):
        """Runtime test of DualAudioPingPong: unbuffered seek paused state, instantPause preservation, and balanced internal pauses."""
        class_match = re.search(
            r"(class DualAudioPingPong extends EventTarget \{[\s\S]*?\n    \})\n\s*const audioPlayer",
            self.dom_src,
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
const activeEl = new FakeTarget();
activeEl.paused = false;
activeEl.currentTime = 12;
activeEl.duration = 200;
activeEl.volume = 1;
activeEl.muted = false;
activeEl.playbackRate = 1;
activeEl.readyState = 4;
activeEl.src = 'blob:permanent-mse';
activeEl.buffered = {{ length: 1, start: () => 0, end: () => 20 }};
activeEl.pause = () => {{ activeEl.paused = true; }};
activeEl.play = () => {{ activeEl.paused = false; return Promise.resolve(); }};
activeEl.load = () => {{}};

const sandbox = {{
  EventTarget: FakeTarget,
  Event: FakeEvent,
  AbortController,
  URL,
  console,
  setTimeout,
  clearTimeout,
  setInterval,
  clearInterval,
  isMobileDevice: true,
  hasMediaSession: true,
  navigator: {{
    onLine: true,
    mediaSession: {{ playbackState: 'playing', setPositionState() {{}} }},
  }},
  window: {{
    wasPausedByUser: false,
    _wasExternallyInterrupted: false,
    isBtDisconnected: false,
    isCallActive: false,
    playbackMode: 'mode1',
    declaredPausedState: () => sandbox.window.playbackMode === 'mode2' ? 'playing' : 'paused',
  }},
  document: {{
    hidden: false,
    getElementById: (id) => id === 'audio-player-1' ? activeEl : null,
    addEventListener: () => {{}},
  }},
  caches: null,
  MediaSource: undefined,
}};
sandbox.window.navigator = sandbox.navigator;
vm.createContext(sandbox);
vm.runInContext({json.dumps(class_src)} + '; globalThis.DualAudioPingPong = DualAudioPingPong;', sandbox);

(async () => {{
  const player = new sandbox.DualAudioPingPong();
  player._mseEnabled = true;
  player._isDirectAudio = false;
  player._currentUrl = 'https://example.invalid/a.webm';
  player._expectedDuration = 200;
  player._sourceBuffer = {{
    updating: false,
    buffered: {{ length: 1, start: () => 0, end: () => 20 }},
    addEventListener() {{}},
    removeEventListener() {{}},
    abort() {{}},
    appendBuffer() {{}},
    remove() {{}},
  }};
  let forwardedPauses = 0;
  player.addEventListener('pause', () => {{ forwardedPauses++; }});

  // 1. Unbuffered seek to 120s while live at 12s
  player.currentTime = 120;
  const pausedDuringWait = player.paused;
  const playPendingDuringWait = player._playPending;
  const currentTimeDuringWait = player.currentTime;
  const pendingCounterAfterSeek = player._pendingDeferredPauseEvents;

  // Simulate async pause event from this.active.pause()
  activeEl.dispatchEvent(new FakeEvent('pause'));
  const forwardedAfterSeekPause = forwardedPauses;
  const pendingCounterAfterSeekPause = player._pendingDeferredPauseEvents;

  // 1b. Even if switching=true during unbuffered _pendingSeek wait, paused stays false
  player.switching = true;
  const pausedDuringSwitchAndSeek = player.paused;
  player.switching = false;

  // 2. instantPause during buffer wait preserves _pendingSeek (endPos=120)
  sandbox.window.wasPausedByUser = true;
  player.instantPause();
  const pendingAfterInstantPause = player._pendingSeek;
  const currentTimeAfterInstantPause = player.currentTime;
  const pausedAfterInstantPause = player.paused;
  const preventAutoplayAfterInstantPause = player._preventAutoplay;

  // 3. Internal pause emitted while switching=true consumes counter cleanly
  sandbox.window.wasPausedByUser = false;
  player._preventAutoplay = false;
  player._pendingSeek = null;
  player.switching = true;
  player._pendingDeferredPauseEvents = 1;
  activeEl.dispatchEvent(new FakeEvent('pause'));
  const counterAfterSwitchingPause = player._pendingDeferredPauseEvents;
  player.switching = false;
  activeEl.dispatchEvent(new FakeEvent('pause'));
  const forwardedGenuineExternalPause = forwardedPauses;

  // 4. Stale _appendToSourceBuffer waking after _waitForUpdate must NOT append
  let sbAppendCalls = 0;
  let updateEndCb = null;
  player._streamId = 1;
  player._sourceBuffer = {{
    updating: true,
    buffered: {{ length: 0 }},
    addEventListener(t, fn) {{ if (t === 'updateend') updateEndCb = fn; }},
    removeEventListener() {{}},
    abort() {{}},
    appendBuffer() {{ sbAppendCalls++; }},
    remove() {{}},
  }};
  const ac = new AbortController();
  const stalePromise = player._appendToSourceBuffer(new Uint8Array([1, 2, 3]).buffer, 1, ac.signal);
  player._streamId = 2;
  ac.abort();
  player._sourceBuffer.updating = false;
  if (updateEndCb) updateEndCb();
  const staleAppendResult = await stalePromise;

  // 5. Stale _clearSourceBuffer must return false without abort/remove
  let sbAbortCalls = 0;
  player._sourceBuffer.abort = () => {{ sbAbortCalls++; }};
  const staleClearResult = await player._clearSourceBuffer(1, ac.signal);

  console.log(JSON.stringify({{
    pausedDuringWait,
    pausedDuringSwitchAndSeek,
    playPendingDuringWait,
    currentTimeDuringWait,
    pendingCounterAfterSeek,
    forwardedAfterSeekPause,
    pendingCounterAfterSeekPause,
    pendingAfterInstantPause,
    currentTimeAfterInstantPause,
    pausedAfterInstantPause,
    preventAutoplayAfterInstantPause,
    counterAfterSwitchingPause,
    forwardedGenuineExternalPause,
    staleAppendResult,
    sbAppendCalls,
    staleClearResult,
    sbAbortCalls,
  }}));
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        data = self._run_node(node_script)
        self.assertFalse(data["pausedDuringWait"])
        self.assertFalse(data["pausedDuringSwitchAndSeek"])
        self.assertTrue(data["playPendingDuringWait"])
        self.assertEqual(data["currentTimeDuringWait"], 120)
        self.assertEqual(data["pendingCounterAfterSeek"], 1)
        self.assertEqual(data["forwardedAfterSeekPause"], 0)
        self.assertEqual(data["pendingCounterAfterSeekPause"], 0)
        self.assertEqual(data["pendingAfterInstantPause"], 120)
        self.assertEqual(data["currentTimeAfterInstantPause"], 120)
        self.assertTrue(data["pausedAfterInstantPause"])
        self.assertTrue(data["preventAutoplayAfterInstantPause"])
        self.assertEqual(data["counterAfterSwitchingPause"], 0)
        self.assertEqual(data["forwardedGenuineExternalPause"], 1)
        self.assertFalse(data["staleAppendResult"])
        self.assertEqual(data["sbAppendCalls"], 0)
        self.assertFalse(data["staleClearResult"])
        self.assertEqual(data["sbAbortCalls"], 0)

    def test_runtime_stale_and_mobile_cached_append_error_preserve_permanent_mse_src(self):
        """Stale or mobile winning-track cached MSE appendBuffer error never overwrites permanent blob src."""
        class_match = re.search(
            r"(class DualAudioPingPong extends EventTarget \{[\s\S]*?\n    \})\n\s*const audioPlayer",
            self.dom_src,
        )
        self.assertIsNotNone(class_match)
        class_src = class_match.group(1)

        node_script = f"""
const vm = require('vm');
class FakeEvent {{ constructor(type) {{ this.type = type; }} }}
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
    for (const fn of (this._listeners.get(ev.type) || []).slice()) fn.call(this, ev);
  }}
}}
const activeEl = new FakeTarget();
let srcWrites = [];
let realSrc = 'blob:permanent-mse';
Object.defineProperty(activeEl, 'src', {{
  get() {{ return realSrc; }},
  set(v) {{ srcWrites.push(v); realSrc = v; }},
  configurable: true,
}});
activeEl.paused = false;
activeEl.currentTime = 5;
activeEl.duration = 180;
activeEl.volume = 1;
activeEl.muted = false;
activeEl.playbackRate = 1;
activeEl.readyState = 4;
activeEl.pause = () => {{ activeEl.paused = true; }};
activeEl.play = () => {{ activeEl.paused = false; return Promise.resolve(); }};
activeEl.load = () => {{}};

let rejectFirstAppend = null;
let appendCount = 0;
const makeCache = () => ({{
  async match() {{
    return {{
      status: 200,
      headers: {{ get: (k) => k === 'X-Partial-Cached' ? 'false' : '800000' }},
      async arrayBuffer() {{ return new Uint8Array(800000).buffer; }},
    }};
  }},
}});

class FakeMediaSource {{
  static isTypeSupported() {{ return true; }}
}}

const sandbox = {{
  EventTarget: FakeTarget,
  Event: FakeEvent,
  AbortController,
  URL,
  console: {{ warn() {{}}, log() {{}}, error: console.error }},
  setTimeout,
  clearTimeout,
  setInterval,
  clearInterval,
  isMobileDevice: true,
  hasMediaSession: true,
  MediaSource: FakeMediaSource,
  navigator: {{
    onLine: true,
    mediaSession: {{ playbackState: 'playing', setPositionState() {{}} }},
  }},
  window: {{
    wasPausedByUser: false,
    _wasExternallyInterrupted: false,
    isBtDisconnected: false,
    isCallActive: false,
    playbackMode: 'mode2',
    declaredPausedState: () => 'playing',
    caches: {{ open: async () => makeCache() }},
  }},
  caches: {{ open: async () => makeCache() }},
  document: {{
    hidden: false,
    getElementById: (id) => id === 'audio-player-1' ? activeEl : null,
    addEventListener: () => {{}},
  }},
}};
sandbox.window.navigator = sandbox.navigator;
sandbox.window.MediaSource = FakeMediaSource;
vm.createContext(sandbox);
vm.runInContext({json.dumps(class_src)} + '; globalThis.DualAudioPingPong = DualAudioPingPong;', sandbox);

(async () => {{
  const player = new sandbox.DualAudioPingPong();
  player._mseInitialized = true;
  player._mseEnabled = true;
  player._mediaSource = {{ readyState: 'open', duration: 180 }};
  player._mediaSourceUrl = 'blob:permanent-mse';
  player._mseReady = Promise.resolve();
  player._sourceBuffer = {{
    updating: false,
    buffered: {{ length: 0 }},
    addEventListener() {{}},
    removeEventListener() {{}},
    abort() {{}},
    appendBuffer() {{}},
    remove() {{}},
  }};

  let errorEvents = 0;
  player.addEventListener('error', () => {{ errorEvents++; }});

  // Override _appendToSourceBuffer to simulate async rejection after track switch (stale Track A)
  const origAppend = player._appendToSourceBuffer.bind(player);
  player._appendToSourceBuffer = () => {{
    appendCount++;
    if (appendCount === 1) {{
      return new Promise((_, rej) => {{ rejectFirstAppend = rej; }});
    }}
    return Promise.reject(Object.assign(new Error('decode error'), {{ name: 'InvalidStateError' }}));
  }};

  const swA = player.switchTrack('https://example.invalid/a.webm', false, 180);
  await new Promise(r => setTimeout(r, 15));
  // Track B supersedes Track A before Track A append rejects
  const swB = player.switchTrack('https://example.invalid/b.webm', false, 180);
  await new Promise(r => setTimeout(r, 15));
  if (rejectFirstAppend) rejectFirstAppend(new Error('stale abort error'));
  await Promise.all([swA, swB]);

  console.log(JSON.stringify({{
    realSrc,
    srcWrites,
    isDirectAudio: player._isDirectAudio,
    needsInitialBuffer: player._needsInitialBuffer,
    errorEvents,
    appendCount,
    origAppendType: typeof origAppend,
  }}));
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        data = self._run_node(node_script)
        self.assertEqual(data["appendCount"], 2)
        self.assertEqual(data["realSrc"], "blob:permanent-mse")
        self.assertEqual(data["srcWrites"], [])
        self.assertFalse(data["isDirectAudio"])
        self.assertTrue(data["needsInitialBuffer"])
        self.assertGreaterEqual(data["errorEvents"], 1)

    def test_runtime_seekto_freezes_before_pause_and_mode2_dedups_chunks(self):
        """registerSeekToHandler freezes at endPos with 0.00001 before pausing active; Mode 2 dedups unchanged chunk updates."""
        update_match = re.search(
            r"(function updateMediaSessionPosition\([\s\S]*?\n    \}\n    window\.updateMediaSessionPosition = updateMediaSessionPosition;)",
            self.ms_src,
        )
        seekto_match = re.search(
            r"(function registerSeekToHandler\(\) \{[\s\S]*?\n    \}\n    window\.registerSeekToHandler = registerSeekToHandler;)",
            self.ms_src,
        )
        self.assertIsNotNone(update_match)
        self.assertIsNotNone(seekto_match)

        node_script = f"""
const vm = require('vm');
const trace = [];
const sandbox = {{
  console,
  hasMediaSession: true,
  isMobileDevice: true,
  globalActiveOriginalIndex: -1,
  globalActivePlaylist: '',
  currentPlaylistData: [],
  allDatabases: {{}},
  playQueue: [],
  queueIndex: -1,
  seekBar: {{ max: '200' }},
  _lastSentPosition: -1,
  _lastSentTimestamp: 0,
  _lastSentRate: -1,
  _lastSentDuration: -1,
  _lastSentPausedState: null,
  _lastSentAudioPaused: null,
  _lastPositionCheckTimestamp: 0,
  _lastResumeTransitionAt: 0,
  _resumeLagOffsetSec: 0,
  _lastWaveResetTimestamp: 0,
  cancelMobileWaveRecovery() {{}},
  updateTimeUI(t) {{ trace.push(['ui', t]); }},
  lyricsActive: false,
  window: {{
    playbackMode: 'mode2',
    wasPausedByUser: false,
    _wasExternallyInterrupted: false,
    isBtDisconnected: false,
    _forceNextPosition: false,
    _waveResetInFlight: false,
    flushPendingSkipCommit() {{}},
  }},
  navigator: {{
    mediaSession: {{
      playbackState: 'playing',
      setPositionState(s) {{ trace.push(['pos', s.position, s.playbackRate]); }},
      setActionHandler(name, fn) {{ sandbox._seektoFn = fn; }},
    }},
  }},
  audioPlayer: {{
    src: 'blob:permanent-mse',
    duration: 200,
    _expectedDuration: 200,
    _isDirectAudio: false,
    _mseEnabled: true,
    switching: false,
    _pendingSeek: null,
    _isBufferStalled: false,
    paused: false,
    playbackRate: 1,
    _sourceBuffer: {{ buffered: {{ length: 1, end: () => 20 }} }},
    _ct: 12,
    get currentTime() {{ return this._pendingSeek !== null ? this._pendingSeek : this._ct; }},
    set currentTime(v) {{
      this._pendingSeek = v;
      trace.push(['pause_for_unbuffered_seek', v]);
    }},
  }},
}};
vm.createContext(sandbox);
vm.runInContext({json.dumps(update_match.group(1))} + '\\n' + {json.dumps(seekto_match.group(1))}, sandbox);
sandbox.registerSeekToHandler();
sandbox._seektoFn({{ seekTime: 120 }});
const posCountAfterSeek = trace.filter(x => x[0] === 'pos').length;
// Mode 2 repeated chunk updates at the same pendingSeek=120 with rate=0.00001 must be deduped
sandbox.updateMediaSessionPosition(120, 200, 0.00001);
sandbox.updateMediaSessionPosition(120, 200, 0.00001);
const posCountAfterChunks = trace.filter(x => x[0] === 'pos').length;
console.log(JSON.stringify({{ trace, posCountAfterSeek, posCountAfterChunks }}));
"""
        data = self._run_node(node_script)
        self.assertEqual(data["trace"][0], ["pos", 120, 0.00001])
        self.assertEqual(data["trace"][1], ["pause_for_unbuffered_seek", 120])
        self.assertEqual(data["posCountAfterSeek"], 1)
        self.assertEqual(data["posCountAfterChunks"], 1)

    def test_all_reader_cancel_calls_catch_abort_rejections(self):
        """Every reader.cancel() in js/dom.js must swallow rejected promises when the stream was aborted."""
        unguarded = re.findall(r"(?:reader|activeReader|currentActiveReader|newReader)\.cancel\(\)(?!\.catch\()", self.dom_src)
        self.assertEqual(unguarded, [])
        guarded = re.findall(r"(?:reader|activeReader|currentActiveReader|newReader)\.cancel\(\)\.catch\(\(\) => \{\}\)", self.dom_src)
        self.assertEqual(len(guarded), 16)

    def test_runtime_parked_unbuffered_seek_keeps_audio_active_and_resumes_on_seek_back(self):
        """Open MSE keeps active.paused=false when parked on unbuffered seek, resumes on seek-back, and handles seeked."""
        class_match = re.search(
            r"(class DualAudioPingPong extends EventTarget \{[\s\S]*?\n    \})\n\s*const audioPlayer",
            self.dom_src,
        )
        self.assertIsNotNone(class_match)
        class_src = class_match.group(1)

        node_script = f"""
const vm = require('vm');
class FakeEvent {{ constructor(type) {{ this.type = type; }} }}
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
    for (const fn of arr) fn(ev);
  }}
}}
const activeEl = new FakeTarget();
activeEl.paused = false;
activeEl.seeking = false;
activeEl.readyState = 4;
activeEl.currentTime = 12;
activeEl.duration = 200;
activeEl.volume = 1;
activeEl.muted = false;
activeEl.playbackRate = 1;
activeEl.src = 'blob:mse';
let pauseCalls = 0;
let playCalls = 0;
activeEl.pause = () => {{ pauseCalls++; activeEl.paused = true; }};
activeEl.play = () => {{ playCalls++; activeEl.paused = false; return new Promise(() => {{}}); }};

const posUpdates = [];
const sandbox = {{
  EventTarget: FakeTarget,
  Event: FakeEvent,
  Date,
  Math,
  Number,
  Infinity,
  isFinite,
  isNaN,
  setTimeout,
  clearTimeout,
  console,
  hasMediaSession: true,
  isMobileDevice: true,
  navigator: {{ mediaSession: {{ playbackState: 'playing' }}, onLine: true }},
  document: {{
    hidden: false,
    getElementById: (id) => (id === 'audio-player-1' ? activeEl : null),
  }},
  window: {{
    wasPausedByUser: false,
    playbackMode: 'mode1',
    isBtDisconnected: false,
    _wasExternallyInterrupted: false,
    mode2HonestInterruptPause: false,
    isCallActive: false,
  }},
  updateMediaSessionPosition: (pos, dur, rate, force) => posUpdates.push([pos, dur, rate, force]),
}};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext({json.dumps(class_src)} + '\\nthis.player = new DualAudioPingPong();', sandbox);
const player = sandbox.player;
player._mseEnabled = true;
player._isDirectAudio = false;
player._mediaSource = {{ readyState: 'open', duration: 200 }};
player._expectedDuration = 200;
player._currentUrl = 'a.webm';
player._sourceBuffer = {{
  updating: false,
  buffered: {{ length: 1, start: () => 0, end: () => 20 }},
}};

// 1. Seek to unbuffered 120s while playing: MUST NOT call active.pause(), keeps paused=false
player.currentTime = 120;
const afterUnbuf = {{
  pauseCalls,
  activePaused: activeEl.paused,
  playerPaused: player.paused,
  activeCt: activeEl.currentTime,
  pendingSeek: player._pendingSeek,
  isStalled: player._isBufferStalled,
}};

// 2. Simulate cold-start/paused fallback followed by seeking back to buffered 10s: MUST call play()
activeEl.paused = true;
const playCallsBeforeBack = playCalls;
player.currentTime = 10;
const afterBack = {{
  playCallsDelta: playCalls - playCallsBeforeBack,
  activePaused: activeEl.paused,
  activeCt: activeEl.currentTime,
  pendingSeek: player._pendingSeek,
  isStalled: player._isBufferStalled,
}};

// 3. Park again at 120s, then simulate Chromium emitting seeked at 120.05s while playing
player.currentTime = 120;
activeEl.seeking = false;
activeEl.currentTime = 120.05;
activeEl.dispatchEvent(new FakeEvent('seeked'));
const afterSeekedPlaying = {{
  pendingSeek: player._pendingSeek,
  isStalled: player._isBufferStalled,
  lastPosUpdate: posUpdates[posUpdates.length - 1] || null,
}};

// 4. Park again at 120s, pause by user, then emit seeked: MUST preserve _pendingSeek and stay paused
player.currentTime = 120;
sandbox.window.wasPausedByUser = true;
player.instantPause();
activeEl.seeking = false;
activeEl.currentTime = 120;
activeEl.dispatchEvent(new FakeEvent('seeked'));
const afterSeekedPaused = {{
  pendingSeek: player._pendingSeek,
  activePaused: activeEl.paused,
  preventAutoplay: player._preventAutoplay,
}};

// 5. Stale msDur=255.54 with expDur=79 must park end seek at 79 - 0.75 = 78.25
sandbox.window.wasPausedByUser = false;
player._preventAutoplay = false;
player._mediaSource = {{ readyState: 'open', duration: 255.54 }};
player._expectedDuration = 79;
player._streamDone = false;
activeEl.paused = false;
player.currentTime = 78.8;
const staleMsDurParkCt = activeEl.currentTime;

console.log(JSON.stringify({{ afterUnbuf, afterBack, afterSeekedPlaying, afterSeekedPaused, staleMsDurParkCt }}));
"""
        data = self._run_node(node_script)
        self.assertEqual(data["afterUnbuf"]["pauseCalls"], 0)
        self.assertFalse(data["afterUnbuf"]["activePaused"])
        self.assertFalse(data["afterUnbuf"]["playerPaused"])
        self.assertEqual(data["afterUnbuf"]["activeCt"], 120)
        self.assertEqual(data["afterUnbuf"]["pendingSeek"], 120)
        self.assertTrue(data["afterUnbuf"]["isStalled"])

        self.assertEqual(data["afterBack"]["playCallsDelta"], 1)
        self.assertFalse(data["afterBack"]["activePaused"])
        self.assertEqual(data["afterBack"]["activeCt"], 10)
        self.assertIsNone(data["afterBack"]["pendingSeek"])
        self.assertFalse(data["afterBack"]["isStalled"])

        self.assertIsNone(data["afterSeekedPlaying"]["pendingSeek"])
        self.assertFalse(data["afterSeekedPlaying"]["isStalled"])
        self.assertEqual(data["afterSeekedPlaying"]["lastPosUpdate"], [120.05, 200, 1, True])

        self.assertEqual(data["afterSeekedPaused"]["pendingSeek"], 120)
        self.assertTrue(data["afterSeekedPaused"]["activePaused"])
        self.assertTrue(data["afterSeekedPaused"]["preventAutoplay"])
        self.assertAlmostEqual(data["staleMsDurParkCt"], 78.25, places=2)

    def test_cold_start_hydration_mediacard_pause_mode1_mode2_and_rapid_skip(self):
        """Cold-start switchTrack hydration honors mediaCard pause/playpause in Mode 1 and Mode 2 without auto-starting."""
        class_match = re.search(
            r"(class DualAudioPingPong extends EventTarget \{[\s\S]*?\n    \})\n\s*const audioPlayer",
            self.dom_src,
        )
        self.assertIsNotNone(class_match, "Could not extract DualAudioPingPong")
        class_src = class_match.group(1)

        pause_match = re.search(
            r"navigator\.mediaSession\.setActionHandler\(\s*['\"]pause['\"]\s*,\s*(\(\)\s*=>\s*\{[\s\S]*?\})\s*\);\s*\n\s*try\s*\{\s*\}\s*catch",
            self.ms_src,
        )
        self.assertIsNotNone(pause_match, "Could not extract mediaSession pause handler")
        pause_handler_src = pause_match.group(1)

        playpause_match = re.search(
            r"navigator\.mediaSession\.setActionHandler\(\s*['\"]playpause['\"]\s*,\s*(\(\)\s*=>\s*\{[\s\S]*?\})\s*\);\s*\n\s*\}\s*catch",
            self.ms_src,
        )
        self.assertIsNotNone(playpause_match, "Could not extract mediaSession playpause handler")
        playpause_handler_src = playpause_match.group(1)

        burst_match = re.search(r"if\s*\(isRapidSkipBurst\)\s*\{([\s\S]*?)\n\s{8}\}", self.pb_src)
        self.assertIsNotNone(burst_match)
        burst_block = burst_match.group(1)
        self.assertIn("if (!uiOnly && !window.wasPausedByUser)", burst_block)
        self.assertIn("audioPlayer._preventAutoplay = false;", burst_block)
        self.assertIn("audioPlayer._playPending = true;", burst_block)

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

async function runScenario(mode, handlerName) {{
  let playCalls = 0;
  let anchorStarts = 0;
  let anchorStops = 0;
  let uiStates = [];
  let posUpdates = [];
  let releaseFetch = null;
  let playEvents = 0;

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
  activeEl.play = () => {{ playCalls++; activeEl.paused = false; return Promise.resolve(); }};
  activeEl.load = () => {{}};

  const anchorEl = {{ paused: true }};
  const sb = {{
    updating: false,
    _listeners: {{}},
    buffered: {{ length: 0, start: () => 0, end: () => 0 }},
    addEventListener(t, fn) {{ (this._listeners[t] = this._listeners[t] || []).push(fn); }},
    removeEventListener(t, fn) {{ if (this._listeners[t]) this._listeners[t] = this._listeners[t].filter(x => x !== fn); }},
    abort() {{}},
    remove() {{}},
    appendBuffer() {{
      this.buffered = {{ length: 1, start: () => 0, end: () => 180 }};
      const list = (this._listeners['updateend'] || []).slice();
      this._listeners['updateend'] = [];
      setTimeout(() => list.forEach(fn => fn()), 0);
    }},
  }};

  const mediaSession = {{
    playbackState: 'none',
    setPositionState() {{}},
  }};

  const fakeRes = {{
    ok: true,
    status: 200,
    headers: {{ get: () => null }},
    body: {{
      getReader() {{
        let sent = false;
        return {{
          read() {{
            if (!sent) {{
              sent = true;
              return new Promise(resolve => {{
                releaseFetch = () => resolve({{ value: new Uint8Array(45000), done: false }});
              }});
            }}
            return Promise.resolve({{ value: undefined, done: true }});
          }},
          cancel() {{ return Promise.resolve(); }},
        }};
      }},
    }},
  }};

  class FakeMediaSource {{
    static isTypeSupported() {{ return true; }}
  }}

  const sandbox = {{
    EventTarget: FakeTarget,
    Event: FakeEvent,
    AbortController,
    URL,
    Uint8Array,
    console,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    isMobileDevice: true,
    hasMediaSession: true,
    MediaSource: FakeMediaSource,
    navigator: {{ onLine: true, mediaSession }},
    caches: null,
    fetch: () => Promise.resolve(fakeRes),
    seekBar: {{ max: '180' }},
    isRecentMediaKeyAction: () => false,
    lastPlayPauseToggleTime: 0,
    clearSpoofBurst: () => {{}},
    stopAnchorHeartbeat: () => {{}},
    startAnchorHeartbeat: () => {{}},
    reassertSpoofBurst: () => {{}},
    republishMediaMetadata: () => {{}},
    startLiveAudioAnchor: () => {{ anchorStarts++; anchorEl.paused = false; }},
    stopLiveAudioAnchor: () => {{ anchorStops++; anchorEl.paused = true; }},
    armAutoKillWatchdog: () => {{}},
    cancelAutoKillWatchdog: () => {{}},
    syncResumedPlaybackState: () => {{}},
    retryPausedPlayOnError: () => {{}},
    setPlayUI: (v) => {{ uiStates.push(v); }},
    updateMediaSessionPosition: (pos, dur, rate, force) => {{
      posUpdates.push({{ pos, dur, rate, force }});
    }},
    executePlayback: () => {{}},
    window: {{
      wasPausedByUser: false,
      _wasExternallyInterrupted: false,
      _coldStartPassiveHydration: false,
      _pendingOnlineAutoResume: false,
      isBtDisconnected: false,
      isCallActive: false,
      mediaSessionDestroyed: false,
      mode2HonestInterruptPause: false,
      playbackMode: mode,
      declaredPausedState: () => mode === 'mode2' ? 'playing' : 'paused',
      addEventListener: () => {{}},
      removeEventListener: () => {{}},
    }},
    document: {{
      hidden: true,
      getElementById: (id) => {{
        if (id === 'audio-player-1') return activeEl;
        if (id === 'live-stream-anchor') return anchorEl;
        return null;
      }},
      addEventListener: () => {{}},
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
  player._mediaSource = {{ readyState: 'open', duration: 180, endOfStream() {{ this.readyState = 'ended'; }} }};
  player._sourceBuffer = sb;
  player._mseReady = Promise.resolve();
  player.addEventListener('play', () => {{ playEvents++; }});
  sandbox.audioPlayer = player;

  const pauseFn = vm.runInContext('(' + {json.dumps(pause_handler_src)} + ')', sandbox);
  const playpauseFn = vm.runInContext('(' + {json.dumps(playpause_handler_src)} + ')', sandbox);
  const handler = handlerName === 'pause' ? pauseFn : playpauseFn;

  // Start active cold-start switchTrack hydration (playing intent, active.paused still true)
  const swPromise = player.switchTrack('https://example.invalid/cold.webm', false, 180, null, false);
  for (let i = 0; i < 6 && !releaseFetch; i++) {{
    await new Promise(r => setTimeout(r, 5));
  }}
  const beforePause = {{
    switching: player.switching,
    playPending: player._playPending,
    activePaused: activeEl.paused,
    playerPaused: player.paused,
    fetchStarted: Boolean(releaseFetch),
  }};

  // User presses pause/playpause on mediaCard before initial chunk arrives
  handler();
  const afterPause = {{
    wasPausedByUser: sandbox.window.wasPausedByUser,
    preventAutoplay: player._preventAutoplay,
    playPending: player._playPending,
    lastUiState: uiStates[uiStates.length - 1],
    playbackState: mediaSession.playbackState,
    lastPosUpdate: posUpdates[posUpdates.length - 1] || null,
    anchorStarts,
  }};

  // Now complete initial cold-start chunk fetch
  releaseFetch();
  await swPromise;
  await new Promise(r => setTimeout(r, 20));
  const afterHydration = {{
    switching: player.switching,
    playCalls,
    playEvents,
    activePaused: activeEl.paused,
    wasPausedByUser: sandbox.window.wasPausedByUser,
  }};

  // Subsequent mediaCard press resumes cleanly at 0:00 (wait >300ms for playpause debounce)
  sandbox.lastPlayPauseToggleTime = 0;
  pauseFn();
  await new Promise(r => setTimeout(r, 10));
  const afterResume = {{
    playCalls,
    activePaused: activeEl.paused,
    wasPausedByUser: sandbox.window.wasPausedByUser,
    lastUiState: uiStates[uiStates.length - 1],
    playbackState: mediaSession.playbackState,
  }};

  return {{ beforePause, afterPause, afterHydration, afterResume }};
}}

async function runExtraEdgeCases() {{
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
  let playCalls = 0;
  activeEl.play = () => {{ playCalls++; activeEl.paused = false; return Promise.resolve(); }};
  activeEl.load = () => {{}};

  let releaseFirstFetch = null;
  let fetchCount = 0;
  class FakeMediaSource {{
    static isTypeSupported() {{ return true; }}
  }}
  const sandbox = {{
    EventTarget: FakeTarget,
    Event: FakeEvent,
    AbortController,
    URL,
    Uint8Array,
    console,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    isMobileDevice: true,
    hasMediaSession: true,
    MediaSource: FakeMediaSource,
    navigator: {{ onLine: true, mediaSession: {{ playbackState: 'paused', setPositionState() {{}} }} }},
    caches: null,
    fetch: (url, opts) => {{
      fetchCount++;
      const idx = fetchCount;
      return new Promise((resolve, reject) => {{
        if (opts && opts.signal) {{
          opts.signal.addEventListener('abort', () => reject(Object.assign(new Error('Aborted'), {{ name: 'AbortError' }})));
        }}
        if (idx === 1) {{
          let sent = false;
          releaseFirstFetch = () => resolve({{
            ok: true,
            status: 200,
            headers: {{ get: () => null }},
            body: {{ getReader: () => ({{ read: () => {{ if (!sent) {{ sent = true; return Promise.resolve({{ value: new Uint8Array(45000), done: false }}); }} return Promise.resolve({{ value: undefined, done: true }}); }}, cancel: () => Promise.resolve() }}) }},
          }});
        }} else {{
          let sent = false;
          resolve({{
            ok: true,
            status: 200,
            headers: {{ get: () => null }},
            body: {{ getReader: () => ({{ read: () => {{ if (!sent) {{ sent = true; return Promise.resolve({{ value: new Uint8Array(45000), done: false }}); }} return Promise.resolve({{ value: undefined, done: true }}); }}, cancel: () => Promise.resolve() }}) }},
          }});
        }}
      }});
    }},
    window: {{
      wasPausedByUser: true,
      _wasExternallyInterrupted: false,
      isBtDisconnected: false,
      isCallActive: false,
      mode2HonestInterruptPause: true,
      playbackMode: 'mode1',
      declaredPausedState: () => 'paused',
      addEventListener: () => {{}},
      removeEventListener: () => {{}},
    }},
    document: {{
      hidden: true,
      getElementById: (id) => id === 'audio-player-1' ? activeEl : null,
      addEventListener: () => {{}},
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
    _listeners: {{}},
    buffered: {{ length: 0, start: () => 0, end: () => 0 }},
    addEventListener(t, fn) {{ (this._listeners[t] = this._listeners[t] || []).push(fn); }},
    removeEventListener(t, fn) {{ if (this._listeners[t]) this._listeners[t] = this._listeners[t].filter(x => x !== fn); }},
    abort() {{}},
    remove() {{}},
    appendBuffer() {{
      this.buffered = {{ length: 1, start: () => 0, end: () => 180 }};
      const list = (this._listeners['updateend'] || []).slice();
      this._listeners['updateend'] = [];
      setTimeout(() => list.forEach(fn => fn()), 0);
    }},
  }};
  player._mseReady = Promise.resolve();

  // Passive cold-start must keep paused=true
  player.switching = true;
  player._playPending = false;
  player._preventAutoplay = true;
  const passiveColdStartPaused = player.paused;

  // BT disconnect and Mode 2 honest interrupt must report paused=true even if _playPending=true
  sandbox.window.wasPausedByUser = false;
  player._preventAutoplay = false;
  player._playPending = true;
  sandbox.window.isBtDisconnected = true;
  const btDisconnectedPaused = player.paused;
  sandbox.window.isBtDisconnected = false;
  sandbox.window._wasExternallyInterrupted = true;
  const mode2HonestInterruptPaused = player.paused;
  sandbox.window._wasExternallyInterrupted = false;

  // Queued switchTrack(urlB, false) followed by instantPause before Track A yields must stay paused
  const swA = player.switchTrack('https://example.invalid/a.webm', false, 180, null, false);
  for (let i = 0; i < 6 && !releaseFirstFetch; i++) {{
    await new Promise(r => setTimeout(r, 5));
  }}
  const swB = player.switchTrack('https://example.invalid/b.webm', false, 180, null, false);
  player.instantPause();
  if (releaseFirstFetch) releaseFirstFetch();
  await Promise.all([swA, swB]);
  await new Promise(r => setTimeout(r, 20));
  const queuedSwitchAfterPause = {{
    playCalls,
    wasPausedByUser: sandbox.window.wasPausedByUser,
    preventAutoplay: player._preventAutoplay,
    playPending: player._playPending,
    switching: player.switching,
    currentUrl: player._currentUrl,
  }};

  return {{
    passiveColdStartPaused,
    btDisconnectedPaused,
    mode2HonestInterruptPaused,
    queuedSwitchAfterPause,
  }};
}}

(async () => {{
  const m1Pause = await runScenario('mode1', 'pause');
  const m1Toggle = await runScenario('mode1', 'playpause');
  const m2Pause = await runScenario('mode2', 'pause');
  const m2Toggle = await runScenario('mode2', 'playpause');
  const extra = await runExtraEdgeCases();
  console.log(JSON.stringify({{ m1Pause, m1Toggle, m2Pause, m2Toggle, extra }}));
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        data = self._run_node(node_script)

        for key, expected_state, expected_rate in (
            ("m1Pause", "paused", 1.0),
            ("m1Toggle", "paused", 1.0),
            ("m2Pause", "playing", 0.00001),
            ("m2Toggle", "playing", 0.00001),
        ):
            res = data[key]
            self.assertTrue(res["beforePause"]["switching"], key)
            self.assertTrue(res["beforePause"]["playPending"], key)
            self.assertTrue(res["beforePause"]["activePaused"], key)
            self.assertTrue(res["beforePause"]["fetchStarted"], key)
            self.assertFalse(res["beforePause"]["playerPaused"], key)

            self.assertTrue(res["afterPause"]["wasPausedByUser"], key)
            self.assertTrue(res["afterPause"]["preventAutoplay"], key)
            self.assertFalse(res["afterPause"]["playPending"], key)
            self.assertFalse(res["afterPause"]["lastUiState"], key)
            self.assertEqual(res["afterPause"]["playbackState"], expected_state, key)
            self.assertEqual(res["afterPause"]["lastPosUpdate"]["rate"], expected_rate, key)
            if expected_state == "playing":
                self.assertGreaterEqual(res["afterPause"]["anchorStarts"], 1, key)

            self.assertFalse(res["afterHydration"]["switching"], key)
            self.assertEqual(res["afterHydration"]["playCalls"], 0, key)
            self.assertEqual(res["afterHydration"]["playEvents"], 0, key)
            self.assertTrue(res["afterHydration"]["activePaused"], key)
            self.assertTrue(res["afterHydration"]["wasPausedByUser"], key)

            self.assertEqual(res["afterResume"]["playCalls"], 1, key)
            self.assertFalse(res["afterResume"]["activePaused"], key)
            self.assertFalse(res["afterResume"]["wasPausedByUser"], key)
            self.assertTrue(res["afterResume"]["lastUiState"], key)
            self.assertEqual(res["afterResume"]["playbackState"], "playing", key)

        extra = data["extra"]
        self.assertTrue(extra["passiveColdStartPaused"])
        self.assertTrue(extra["btDisconnectedPaused"])
        self.assertTrue(extra["mode2HonestInterruptPaused"])
        self.assertEqual(extra["queuedSwitchAfterPause"]["playCalls"], 0)
        self.assertTrue(extra["queuedSwitchAfterPause"]["wasPausedByUser"])
        self.assertTrue(extra["queuedSwitchAfterPause"]["preventAutoplay"])
        self.assertFalse(extra["queuedSwitchAfterPause"]["playPending"])
        self.assertFalse(extra["queuedSwitchAfterPause"]["switching"])
        self.assertEqual(extra["queuedSwitchAfterPause"]["currentUrl"], "https://example.invalid/b.webm")

    def test_queued_switch_and_abort_retry_hold_play_pending(self):
        """Queued switchTrack re-arms _playPending and safePlay holds _playPending across AbortError 60ms retry window."""
        class_match = re.search(
            r"(class DualAudioPingPong extends EventTarget \{[\s\S]*?\n    \})\n\s*const audioPlayer",
            self.dom_src,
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

async function runQueued() {{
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
    isMobileDevice: true,
    hasMediaSession: true,
    MediaSource: FakeMediaSource,
    navigator: {{ onLine: true, mediaSession: {{ playbackState: 'playing', setPositionState() {{}} }} }},
    caches: null,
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
      hidden: true,
      getElementById: (id) => id === 'audio-player-1' ? activeEl : null,
      addEventListener() {{}},
    }},
  }};
  sandbox.window.navigator = sandbox.navigator;
  vm.createContext(sandbox);
  vm.runInContext({json.dumps(class_src)} + '; globalThis.DualAudioPingPong = DualAudioPingPong;', sandbox);

  const p = new sandbox.DualAudioPingPong();
  p._isSwitchCoroutineRunning = true;
  p._playPending = false;
  p._switchDrainPromise = Promise.resolve();

  // Active queued switch re-arms _playPending so paused is false during drain
  await p.switchTrack('https://example.invalid/q1.webm', false, 180, null, false);
  const queuedPlayPending = p._playPending;
  const queuedPaused = p.paused;

  // Paused queued switch keeps _playPending false
  await p.switchTrack('https://example.invalid/q2.webm', true, 180, null, false);
  const queuedPreventPending = p._playPending;
  const queuedPreventPaused = p.paused;

  return {{ queuedPlayPending, queuedPaused, queuedPreventPending, queuedPreventPaused }};
}}

async function runAbortRetry(pauseDuringRetry, unpauseBeforeRetry) {{
  let playCalls = 0;
  const activeEl = new FakeTarget();
  activeEl.paused = true;
  activeEl.currentTime = 0;
  activeEl.duration = 180;
  activeEl.volume = 1;
  activeEl.muted = false;
  activeEl.playbackRate = 1;
  activeEl.readyState = 4;
  activeEl.src = 'blob:permanent-mse';
  activeEl.buffered = {{ length: 1, start: () => 0, end: () => 180 }};
  activeEl.pause = () => {{ activeEl.paused = true; }};
  activeEl.play = () => {{
    playCalls++;
    if (playCalls === 1) {{
      return Promise.reject(Object.assign(new Error('Interrupted'), {{ name: 'AbortError' }}));
    }}
    activeEl.paused = false;
    return Promise.resolve();
  }};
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
    isMobileDevice: true,
    hasMediaSession: true,
    MediaSource: FakeMediaSource,
    navigator: {{ onLine: true, mediaSession: {{ playbackState: 'playing', setPositionState() {{}} }} }},
    caches: null,
    fetch: () => Promise.resolve({{
      ok: true,
      status: 200,
      headers: {{ get: () => null }},
      body: {{
        getReader: (() => {{
          let sent = false;
          return () => ({{
            read: () => {{
              if (!sent) {{
                sent = true;
                return Promise.resolve({{ value: new Uint8Array(45000), done: false }});
              }}
              return Promise.resolve({{ value: undefined, done: true }});
            }},
            cancel: () => Promise.resolve(),
          }});
        }})(),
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
      hidden: true,
      getElementById: (id) => id === 'audio-player-1' ? activeEl : null,
      addEventListener() {{}},
    }},
  }};
  sandbox.window.navigator = sandbox.navigator;
  vm.createContext(sandbox);
  vm.runInContext({json.dumps(class_src)} + '; globalThis.DualAudioPingPong = DualAudioPingPong;', sandbox);

  const p = new sandbox.DualAudioPingPong();
  p._mseEnabled = true;
  p._mseInitialized = true;
  p._isDirectAudio = false;
  p._mediaSourceUrl = 'blob:permanent-mse';
  p._mediaSource = {{ readyState: 'open', duration: 180, endOfStream() {{}} }};
  p._sourceBuffer = {{
    updating: false,
    _listeners: {{}},
    buffered: {{ length: 0, start: () => 0, end: () => 0 }},
    addEventListener(t, fn) {{ (this._listeners[t] = this._listeners[t] || []).push(fn); }},
    removeEventListener(t, fn) {{ if (this._listeners[t]) this._listeners[t] = this._listeners[t].filter(x => x !== fn); }},
    abort() {{}},
    remove() {{}},
    appendBuffer() {{
      this.buffered = {{ length: 1, start: () => 0, end: () => 180 }};
      const list = (this._listeners['updateend'] || []).slice();
      this._listeners['updateend'] = [];
      setTimeout(() => list.forEach(fn => fn()), 0);
    }},
  }};
  p._mseReady = Promise.resolve();

  await p.switchTrack('https://example.invalid/abort.webm', false, 180, null, false);
  await new Promise(r => setTimeout(r, 15));
  const duringRetryPending = p._playPending;
  const duringRetryPaused = p.paused;

  if (pauseDuringRetry) {{
    p.instantPause();
  }} else if (unpauseBeforeRetry) {{
    activeEl.paused = false;
  }}

  await new Promise(r => setTimeout(r, 90));
  return {{
    duringRetryPending,
    duringRetryPaused,
    afterPlayCalls: playCalls,
    afterPending: p._playPending,
    afterWp: sandbox.window.wasPausedByUser,
  }};
}}

(async () => {{
  const queued = await runQueued();
  const abortPaused = await runAbortRetry(true, false);
  const abortSelfCleared = await runAbortRetry(false, true);
  console.log(JSON.stringify({{ queued, abortPaused, abortSelfCleared }}));
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        data = self._run_node(node_script)
        self.assertTrue(data["queued"]["queuedPlayPending"])
        self.assertFalse(data["queued"]["queuedPaused"])
        self.assertFalse(data["queued"]["queuedPreventPending"])
        self.assertTrue(data["queued"]["queuedPreventPaused"])

        self.assertTrue(data["abortPaused"]["duringRetryPending"])
        self.assertFalse(data["abortPaused"]["duringRetryPaused"])
        self.assertEqual(data["abortPaused"]["afterPlayCalls"], 1)
        self.assertFalse(data["abortPaused"]["afterPending"])
        self.assertTrue(data["abortPaused"]["afterWp"])

        self.assertTrue(data["abortSelfCleared"]["duringRetryPending"])
        self.assertFalse(data["abortSelfCleared"]["duringRetryPaused"])
        self.assertEqual(data["abortSelfCleared"]["afterPlayCalls"], 1)
        self.assertFalse(data["abortSelfCleared"]["afterPending"])
        self.assertFalse(data["abortSelfCleared"]["afterWp"])

    def test_mobile_mse_active_switch_keeps_unpaused_silenced_and_honors_mid_hydration_pause(self):
        """Mobile MSE active switch keeps active.paused=false (GainNode silenced) during hydration and honors mid-hydration pause synchronously."""
        class_match = re.search(
            r"(class DualAudioPingPong extends EventTarget \{[\s\S]*?\n    \})\n\s*const audioPlayer",
            self.dom_src,
        )
        self.assertIsNotNone(class_match, "Could not extract DualAudioPingPong")
        class_src = class_match.group(1)

        # Catch-up seek must restore gain before active.play() for unpaused resume-position switches.
        self.assertIn(
            "this._ensureGainGraph();\n                                                    this._resumeGainIfNeeded(false);\n                                                    this.active.play().catch(",
            self.dom_src,
        )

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

async function runCase(opts) {{
  const {{ isMobile, mode, pauseMidHydration, gainInitFails, preventAutoplay, wasPausedByUser, msState, url }} = opts;
  let pauseCalls = 0;
  let playCalls = 0;
  let audioCtxCtorCalls = 0;
  let releaseFetch = null;
  let anchorStarts = 0;

  const activeEl = new FakeTarget();
  activeEl.paused = false;
  activeEl.currentTime = 42.5;
  activeEl.duration = 180;
  activeEl.volume = 1.0;
  activeEl.muted = false;
  activeEl.playbackRate = 1.0;
  activeEl.readyState = 4;
  activeEl.src = 'blob:permanent-mse';
  activeEl.buffered = {{ length: 1, start: () => 0, end: () => 90 }};
  activeEl.pause = () => {{ pauseCalls++; activeEl.paused = true; }};
  activeEl.play = () => {{ playCalls++; activeEl.paused = false; return Promise.resolve(); }};
  activeEl.load = () => {{}};

  const anchorEl = {{ paused: true }};
  const gainParam = {{
    value: 1.0,
    ops: [],
    cancelScheduledValues(t) {{ this.ops.push(['cancel', t]); }},
    setValueAtTime(v, t) {{ this.value = v; this.ops.push(['set', v, t]); }},
    linearRampToValueAtTime(v, t) {{ this.value = v; this.ops.push(['ramp', v, t]); }},
  }};
  const fakeCtx = {{
    state: 'running',
    currentTime: 10.0,
    destination: {{}},
    resume() {{ this.state = 'running'; return Promise.resolve(); }},
    createMediaElementSource() {{ return {{ connect() {{}} }}; }},
    createGain() {{ return {{ gain: gainParam, connect() {{}} }}; }},
  }};

  const sb = {{
    updating: false,
    _listeners: {{}},
    buffered: {{ length: 1, start: () => 0, end: () => 90 }},
    addEventListener(t, fn) {{ (this._listeners[t] = this._listeners[t] || []).push(fn); }},
    removeEventListener(t, fn) {{ if (this._listeners[t]) this._listeners[t] = this._listeners[t].filter(x => x !== fn); }},
    abort() {{}},
    remove() {{
      this.buffered = {{ length: 0, start: () => 0, end: () => 0 }};
      const list = (this._listeners['updateend'] || []).slice();
      this._listeners['updateend'] = [];
      setTimeout(() => list.forEach(fn => fn()), 0);
    }},
    appendBuffer() {{
      this.buffered = {{ length: 1, start: () => 0, end: () => 180 }};
      const list = (this._listeners['updateend'] || []).slice();
      this._listeners['updateend'] = [];
      setTimeout(() => list.forEach(fn => fn()), 0);
    }},
  }};

  const fakeRes = {{
    ok: true,
    status: 200,
    headers: {{ get: () => null }},
    body: {{
      getReader() {{
        let sent = false;
        return {{
          read() {{
            if (!sent) {{
              sent = true;
              return new Promise(resolve => {{
                releaseFetch = () => resolve({{ value: new Uint8Array(45000), done: false }});
              }});
            }}
            return Promise.resolve({{ value: undefined, done: true }});
          }},
          cancel() {{ return Promise.resolve(); }},
        }};
      }},
    }},
  }};

  const sandbox = {{
    EventTarget: FakeTarget,
    Event: FakeEvent,
    AbortController,
    URL,
    Uint8Array,
    console,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    isMobileDevice: isMobile,
    hasMediaSession: true,
    MediaSource: FakeMediaSource,
    navigator: {{ onLine: true, mediaSession: {{ playbackState: 'playing', setPositionState() {{}} }} }},
    caches: null,
    fetch: () => Promise.resolve(fakeRes),
    seekBar: {{ max: '180' }},
    startLiveAudioAnchor: () => {{ anchorStarts++; anchorEl.paused = false; }},
    stopLiveAudioAnchor: () => {{ anchorEl.paused = true; }},
    cancelAutoKillWatchdog: () => {{}},
    updateMediaSessionPosition: () => {{}},
    window: {{
      MediaSource: FakeMediaSource,
      AudioContext: gainInitFails ? null : function() {{ audioCtxCtorCalls++; return fakeCtx; }},
      wasPausedByUser: Boolean(wasPausedByUser),
      _wasExternallyInterrupted: false,
      isBtDisconnected: false,
      isCallActive: false,
      mediaSessionDestroyed: false,
      mode2HonestInterruptPause: false,
      playbackMode: mode,
      declaredPausedState: () => mode === 'mode2' ? 'playing' : 'paused',
      addEventListener() {{}},
      removeEventListener() {{}},
    }},
    document: {{
      hidden: true,
      getElementById: (id) => {{
        if (id === 'audio-player-1') return activeEl;
        if (id === 'live-stream-anchor') return anchorEl;
        return null;
      }},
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
  player._mediaSource = {{ readyState: msState || 'open', duration: 180, endOfStream() {{ this.readyState = 'ended'; }} }};
  player._sourceBuffer = sb;
  player._mseReady = Promise.resolve();
  player._resumeRampUntilCtxTime = 999;

  const swPromise = player.switchTrack(url || 'https://example.invalid/next.webm', Boolean(preventAutoplay), 180, null, false);
  for (let i = 0; i < 8 && !releaseFetch; i++) {{
    await new Promise(r => setTimeout(r, 5));
  }}

  const duringHydration = {{
    pauseCalls,
    activePaused: activeEl.paused,
    volume: activeEl.volume,
    muted: activeEl.muted,
    gainVal: gainParam.value,
    resumeRampUntil: player._resumeRampUntilCtxTime,
    switching: player.switching,
    audioCtxCtorCalls,
  }};

  let afterInstantPause = null;
  if (pauseMidHydration) {{
    player.instantPause();
    afterInstantPause = {{
      pauseCalls,
      activePaused: activeEl.paused,
      pauseCommitTimer: player._pauseCommitTimer !== null,
      wp: sandbox.window.wasPausedByUser,
      preventAutoplay: player._preventAutoplay,
      playPending: player._playPending,
      anchorStarts,
      gainVal: gainParam.value,
    }};
  }}

  if (releaseFetch) releaseFetch();
  await swPromise;
  await new Promise(r => setTimeout(r, 20));

  return {{
    duringHydration,
    afterInstantPause,
    afterHydration: {{
      playCalls,
      pauseCalls,
      activePaused: activeEl.paused,
      gainVal: gainParam.value,
      gainOps: gainParam.ops,
      playPending: player._playPending,
      switching: player.switching,
    }},
  }};
}}

(async () => {{
  const mobilePlay = await runCase({{ isMobile: true, mode: 'mode1', pauseMidHydration: false }});
  const mobileEndedMs = await runCase({{ isMobile: true, mode: 'mode1', pauseMidHydration: false, msState: 'ended' }});
  const mobilePauseM1 = await runCase({{ isMobile: true, mode: 'mode1', pauseMidHydration: true }});
  const mobilePauseM2 = await runCase({{ isMobile: true, mode: 'mode2', pauseMidHydration: true }});
  const mobileGainFail = await runCase({{ isMobile: true, mode: 'mode1', pauseMidHydration: false, gainInitFails: true }});
  const desktop = await runCase({{ isMobile: false, mode: 'mode1', pauseMidHydration: false }});
  const pausedIntent = await runCase({{ isMobile: true, mode: 'mode1', pauseMidHydration: false, preventAutoplay: true }});
  console.log(JSON.stringify({{ mobilePlay, mobileEndedMs, mobilePauseM1, mobilePauseM2, mobileGainFail, desktop, pausedIntent }}));
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        data = self._run_node(node_script)

        # Active mobile MSE switch stays unpaused, silenced via GainNode, and ramps back on safePlay.
        mp = data["mobilePlay"]
        self.assertEqual(mp["duringHydration"]["pauseCalls"], 0)
        self.assertFalse(mp["duringHydration"]["activePaused"])
        self.assertEqual(mp["duringHydration"]["volume"], 1.0)
        self.assertFalse(mp["duringHydration"]["muted"])
        self.assertAlmostEqual(mp["duringHydration"]["gainVal"], 0.0001, places=4)
        self.assertEqual(mp["duringHydration"]["resumeRampUntil"], 0)
        self.assertTrue(mp["duringHydration"]["switching"])
        self.assertEqual(mp["afterHydration"]["playCalls"], 1)
        self.assertAlmostEqual(mp["afterHydration"]["gainVal"], 1.0, places=4)
        self.assertFalse(mp["afterHydration"]["playPending"])
        self.assertFalse(mp["afterHydration"]["switching"])

        # Works even when previous MediaSource had readyState='ended'.
        self.assertEqual(data["mobileEndedMs"]["duringHydration"]["pauseCalls"], 0)
        self.assertFalse(data["mobileEndedMs"]["duringHydration"]["activePaused"])
        self.assertAlmostEqual(data["mobileEndedMs"]["afterHydration"]["gainVal"], 1.0, places=4)

        # Mid-hydration instantPause commits synchronously (no 28ms fade timer) in both Mode 1 and Mode 2.
        for key, expect_anchor in (("mobilePauseM1", 0), ("mobilePauseM2", 1)):
            res = data[key]
            self.assertEqual(res["duringHydration"]["pauseCalls"], 0)
            self.assertFalse(res["duringHydration"]["activePaused"])
            self.assertEqual(res["afterInstantPause"]["pauseCalls"], 1)
            self.assertTrue(res["afterInstantPause"]["activePaused"])
            self.assertFalse(res["afterInstantPause"]["pauseCommitTimer"])
            self.assertTrue(res["afterInstantPause"]["wp"])
            self.assertTrue(res["afterInstantPause"]["preventAutoplay"])
            self.assertFalse(res["afterInstantPause"]["playPending"])
            self.assertEqual(res["afterInstantPause"]["anchorStarts"], expect_anchor)
            self.assertEqual(res["afterHydration"]["playCalls"], 0)
            self.assertTrue(res["afterHydration"]["activePaused"])
            self.assertAlmostEqual(res["afterHydration"]["gainVal"], 0.0001, places=4)

        # Gain init failure falls back safely to active.pause() with zero audio leak.
        self.assertEqual(data["mobileGainFail"]["duringHydration"]["pauseCalls"], 1)
        self.assertTrue(data["mobileGainFail"]["duringHydration"]["activePaused"])

        # Desktop never creates AudioContext and keeps calling active.pause().
        self.assertEqual(data["desktop"]["duringHydration"]["pauseCalls"], 1)
        self.assertTrue(data["desktop"]["duringHydration"]["activePaused"])
        self.assertEqual(data["desktop"]["duringHydration"]["audioCtxCtorCalls"], 0)

        # Explicit paused switch keeps calling active.pause() without touching GainNode.
        self.assertEqual(data["pausedIntent"]["duringHydration"]["pauseCalls"], 1)
        self.assertTrue(data["pausedIntent"]["duringHydration"]["activePaused"])
        self.assertEqual(data["pausedIntent"]["duringHydration"]["audioCtxCtorCalls"], 0)

    def test_mid_hydration_play_freeze_sync_pause_mode1_background_and_pause_next(self):
        """Mid-hydration play freezes rate at 0.00001 and stays silenced; sync pause sets _pauseCommitHandledAt; Mode 1 visibilitychange avoids forced rewrites; buffered Pause->Next stays unpaused."""
        class_match = re.search(
            r"(class DualAudioPingPong extends EventTarget \{[\s\S]*?\n    \})\n\s*const audioPlayer",
            self.dom_src,
        )
        self.assertIsNotNone(class_match)
        class_src = class_match.group(1)

        main_src = self.main_src
        # Both Mode 1 paused visibilitychange branches must omit force=true so OEM waves are not re-animated.
        vis_block = main_src[main_src.index('document.addEventListener("visibilitychange"'):main_src.index('window.addEventListener("pagehide"')]
        self.assertNotIn("updateMediaSessionPosition(pos, dur, 1.0, true);", vis_block)
        self.assertGreaterEqual(vis_block.count("updateMediaSessionPosition(pos, dur, 1.0);"), 2)

        # syncResumedPlaybackState must bail while switching, pendingSeek, or stalled.
        sync_match = re.search(r"(function syncResumedPlaybackState\([\s\S]*?\n    \})", self.ms_src)
        self.assertIsNotNone(sync_match)
        sync_src = sync_match.group(1)
        self.assertIn("if (audioPlayer.switching || audioPlayer._pendingSeek !== null || audioPlayer._isBufferStalled) return;", sync_src)

        pos_match = re.search(r"(function updateMediaSessionPosition\([\s\S]*?\n    \})\n\s*window\.updateMediaSessionPosition", self.ms_src)
        self.assertIsNotNone(pos_match)
        pos_src = pos_match.group(1)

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

(async () => {{
  const posCalls = [];
  let republishCalls = 0;
  let releaseFetch = null;
  let pauseCalls = 0;
  let playCalls = 0;
  const activeEl = new FakeTarget();
  activeEl.paused = true;
  activeEl.currentTime = 12;
  activeEl.duration = 180;
  activeEl.volume = 1.0;
  activeEl.muted = false;
  activeEl.playbackRate = 1.0;
  activeEl.readyState = 4;
  activeEl.src = 'blob:permanent-mse';
  activeEl.buffered = {{ length: 1, start: () => 0, end: () => 90 }};
  activeEl.pause = () => {{ pauseCalls++; activeEl.paused = true; }};
  activeEl.play = () => {{ playCalls++; activeEl.paused = false; return Promise.resolve(); }};
  activeEl.load = () => {{}};

  const gainParam = {{
    value: 1.0,
    cancelScheduledValues() {{}},
    setValueAtTime(v) {{ this.value = v; }},
    linearRampToValueAtTime(v) {{ this.value = v; }},
  }};
  const fakeCtx = {{
    state: 'running',
    currentTime: 5.0,
    destination: {{}},
    resume() {{ return Promise.resolve(); }},
    createMediaElementSource() {{ return {{ connect() {{}} }}; }},
    createGain() {{ return {{ gain: gainParam, connect() {{}} }}; }},
  }};
  const sb = {{
    updating: false,
    _listeners: {{}},
    buffered: {{ length: 1, start: () => 0, end: () => 90 }},
    addEventListener(t, fn) {{ (this._listeners[t] = this._listeners[t] || []).push(fn); }},
    removeEventListener(t, fn) {{ if (this._listeners[t]) this._listeners[t] = this._listeners[t].filter(x => x !== fn); }},
    abort() {{}},
    remove() {{
      this.buffered = {{ length: 0, start: () => 0, end: () => 0 }};
      const list = (this._listeners['updateend'] || []).slice();
      this._listeners['updateend'] = [];
      setTimeout(() => list.forEach(fn => fn()), 0);
    }},
    appendBuffer() {{
      this.buffered = {{ length: 1, start: () => 0, end: () => 180 }};
      const list = (this._listeners['updateend'] || []).slice();
      this._listeners['updateend'] = [];
      setTimeout(() => list.forEach(fn => fn()), 0);
    }},
  }};

  const fakeRes = {{
    ok: true,
    status: 200,
    headers: {{ get: () => null }},
    body: {{
      getReader() {{
        let sent = false;
        return {{
          read() {{
            if (!sent) {{
              sent = true;
              return new Promise(resolve => {{
                releaseFetch = () => resolve({{ value: new Uint8Array(45000), done: false }});
              }});
            }}
            return Promise.resolve({{ value: undefined, done: true }});
          }},
          cancel() {{ return Promise.resolve(); }},
        }};
      }},
    }},
  }};

  const sandbox = {{
    EventTarget: FakeTarget,
    Event: FakeEvent,
    AbortController,
    URL,
    Uint8Array,
    console,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    Date,
    Math,
    isFinite,
    isNaN,
    parseFloat,
    parseInt,
    isMobileDevice: true,
    hasMediaSession: true,
    MediaSource: FakeMediaSource,
    _lastPositionCheckTimestamp: 0,
    _lastSentPosition: -1,
    _lastSentTimestamp: 0,
    _lastSentRate: -1,
    _lastSentDuration: -1,
    _lastSentPausedState: null,
    _lastSentAudioPaused: null,
    _lastResumeTransitionAt: 0,
    _resumeLagOffsetSec: 0,
    _lastWaveResetTimestamp: 0,
    cancelMobileWaveRecovery: () => {{}},
    republishMediaMetadata: () => {{ republishCalls++; }},
    startLiveAudioAnchor: () => {{}},
    stopLiveAudioAnchor: () => {{}},
    cancelAutoKillWatchdog: () => {{}},
    seekBar: {{ max: '180' }},
    navigator: {{
      onLine: true,
      mediaSession: {{
        playbackState: 'paused',
        setPositionState(st) {{ posCalls.push(st); }},
      }},
    }},
    caches: null,
    fetch: () => Promise.resolve(fakeRes),
    window: {{
      MediaSource: FakeMediaSource,
      AudioContext: function() {{ return fakeCtx; }},
      wasPausedByUser: true,
      _wasExternallyInterrupted: false,
      isBtDisconnected: false,
      isCallActive: false,
      mediaSessionDestroyed: false,
      mode2HonestInterruptPause: false,
      playbackMode: 'mode1',
      _forceNextPosition: false,
      _waveResetInFlight: false,
      declaredPausedState: () => 'paused',
      addEventListener() {{}},
      removeEventListener() {{}},
    }},
    document: {{
      hidden: true,
      getElementById: (id) => id === 'audio-player-1' ? activeEl : null,
      addEventListener() {{}},
    }},
  }};
  sandbox.window.navigator = sandbox.navigator;
  vm.createContext(sandbox);
  vm.runInContext({json.dumps(class_src)} + '; globalThis.DualAudioPingPong = DualAudioPingPong;', sandbox);
  vm.runInContext({json.dumps(pos_src)} + '; globalThis.updateMediaSessionPosition = updateMediaSessionPosition;', sandbox);
  vm.runInContext({json.dumps(sync_src)} + '; globalThis.syncResumedPlaybackState = syncResumedPlaybackState;', sandbox);
  sandbox.window.updateMediaSessionPosition = sandbox.updateMediaSessionPosition;

  const p = new sandbox.DualAudioPingPong();
  p._mseEnabled = true;
  p._mseInitialized = true;
  p._isDirectAudio = false;
  p._mediaSourceUrl = 'blob:permanent-mse';
  p._mediaSource = {{ readyState: 'open', duration: 180, endOfStream() {{}} }};
  p._sourceBuffer = sb;
  p._mseReady = Promise.resolve();
  sandbox.audioPlayer = p;

  // 1. Pause -> Next with a buffered track: must silence via GainNode and silently start active.play() so active.paused becomes false.
  sandbox.window.wasPausedByUser = false;
  const swPromise = p.switchTrack('https://example.invalid/pause_next.webm', false, 180, null, false);
  for (let i = 0; i < 8 && !releaseFetch; i++) {{
    await new Promise(r => setTimeout(r, 5));
  }}
  const pauseNextDuring = {{
    playCalls,
    pauseCalls,
    activePaused: activeEl.paused,
    gainVal: gainParam.value,
    switching: p.switching,
  }};

  // 2. Mid-hydration Pause must set _pauseCommitHandledAt synchronously.
  p.instantPause();
  const afterMidPause = {{
    pauseCalls,
    activePaused: activeEl.paused,
    handledAt: p._pauseCommitHandledAt,
    wp: sandbox.window.wasPausedByUser,
  }};

  // 3. Mid-hydration Play must keep gain silenced (0.0001), clamp forcedRate=1.0 -> 0.00001, and skip syncResumedPlaybackState.
  sandbox.window.wasPausedByUser = false;
  p._preventAutoplay = false;
  sandbox.navigator.mediaSession.playbackState = 'playing';
  sandbox.updateMediaSessionPosition(0, 180, 1.0, true);
  await p.play();
  const midPlayRate = posCalls[posCalls.length - 1] ? posCalls[posCalls.length - 1].playbackRate : null;
  const midPlayGain = gainParam.value;
  sandbox.syncResumedPlaybackState(180);
  const midSyncRepublish = republishCalls;

  // 4. Finish hydration: switching clears, gain ramps to 1.0, and rate=1.0 is now honored.
  releaseFetch();
  await swPromise;
  await new Promise(r => setTimeout(r, 20));
  const postHydrationRate = posCalls[posCalls.length - 1] ? posCalls[posCalls.length - 1].playbackRate : null;
  const postHydrationGain = gainParam.value;

  // 5. Mode 2 paused -> Mode 1 transition followed by non-forced visibilitychange pause write drops duplicate IPC.
  sandbox.window.wasPausedByUser = true;
  p.instantPause();
  sandbox.navigator.mediaSession.playbackState = 'paused';
  sandbox.window._forceNextPosition = true;
  sandbox.updateMediaSessionPosition(0, 180, 1.0);
  const countAfterSwitch = posCalls.length;
  sandbox.updateMediaSessionPosition(0, 180, 1.0);
  const countAfterBg = posCalls.length;

  console.log(JSON.stringify({{ pauseNextDuring, afterMidPause, midPlayRate, midPlayGain, midSyncRepublish, postHydrationRate, postHydrationGain, countAfterSwitch, countAfterBg }}));
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        data = self._run_node(node_script)
        self.assertEqual(data["pauseNextDuring"]["playCalls"], 1)
        self.assertEqual(data["pauseNextDuring"]["pauseCalls"], 0)
        self.assertFalse(data["pauseNextDuring"]["activePaused"])
        self.assertAlmostEqual(data["pauseNextDuring"]["gainVal"], 0.0001, places=4)
        self.assertTrue(data["pauseNextDuring"]["switching"])

        self.assertEqual(data["afterMidPause"]["pauseCalls"], 1)
        self.assertTrue(data["afterMidPause"]["activePaused"])
        self.assertGreater(data["afterMidPause"]["handledAt"], 0)
        self.assertTrue(data["afterMidPause"]["wp"])

        self.assertAlmostEqual(data["midPlayRate"], 0.00001, places=5)
        self.assertAlmostEqual(data["midPlayGain"], 0.0001, places=4)
        self.assertEqual(data["midSyncRepublish"], 0)

        self.assertAlmostEqual(data["postHydrationRate"], 1.0, places=4)
        self.assertAlmostEqual(data["postHydrationGain"], 1.0, places=4)

        self.assertEqual(data["countAfterBg"], data["countAfterSwitch"])

    def test_mode2_to_mode1_paused_suspend_pulse(self):
        """Mode 2->1 paused switch triggers one GainNode-silenced play->pause cycle on active so Chromium MediaSessionImpl transitions ACTIVE->SUSPENDED."""
        class_match = re.search(
            r"(class DualAudioPingPong extends EventTarget \{[\s\S]*?\n    \})\n\s*const audioPlayer",
            self.dom_src,
        )
        self.assertIsNotNone(class_match)
        class_src = class_match.group(1)

        # togglePlaybackMode must tear down anchor + probe before invoking _pulseSuspendActiveSession on prevMode === 'mode2'.
        toggle_match = re.search(r"function\s+togglePlaybackMode[\s\S]*?\n    \}\n\s*window\.togglePlaybackMode", self.ms_src)
        self.assertIsNotNone(toggle_match)
        toggle_body = toggle_match.group(0)
        self.assertIn("const prevMode = window.playbackMode;", toggle_body)
        teardown_idx = toggle_body.find("teardownLiveAudioAnchor();")
        probe_idx = toggle_body.find("stopFocusProbe();")
        pulse_idx = toggle_body.find("audioPlayer._pulseSuspendActiveSession();")
        self.assertGreater(pulse_idx, teardown_idx)
        self.assertGreater(pulse_idx, probe_idx)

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

async function runPulse(opts) {{
  const {{ isMobile, readyState, ended, gainFail, userResumesMidPulse }} = opts;
  let playCalls = 0;
  let pauseCalls = 0;
  let fwdPlay = 0;
  let fwdPlaying = 0;
  let audioCtxCtors = 0;

  const activeEl = new FakeTarget();
  activeEl.paused = true;
  activeEl.ended = Boolean(ended);
  activeEl.currentTime = 37.2;
  activeEl.duration = 180;
  activeEl.volume = 1.0;
  activeEl.muted = false;
  activeEl.readyState = readyState !== undefined ? readyState : 4;
  activeEl.pause = () => {{ pauseCalls++; activeEl.paused = true; activeEl.dispatchEvent(new FakeEvent('pause')); }};
  activeEl.play = () => {{
    playCalls++;
    activeEl.paused = false;
    activeEl.dispatchEvent(new FakeEvent('play'));
    activeEl.dispatchEvent(new FakeEvent('playing'));
    return Promise.resolve();
  }};

  const gainParam = {{
    value: 1.0,
    cancelScheduledValues() {{}},
    setValueAtTime(v) {{ this.value = v; }},
    linearRampToValueAtTime(v) {{ this.value = v; }},
  }};
  const fakeCtx = {{
    state: 'running',
    currentTime: 2.0,
    destination: {{}},
    resume() {{ return Promise.resolve(); }},
    createMediaElementSource() {{ return {{ connect() {{}} }}; }},
    createGain() {{ return {{ gain: gainParam, connect() {{}} }}; }},
  }};

  const sandbox = {{
    EventTarget: FakeTarget,
    Event: FakeEvent,
    console,
    setTimeout,
    clearTimeout,
    Date,
    isFinite,
    isMobileDevice: isMobile,
    hasMediaSession: true,
    navigator: {{ mediaSession: {{ playbackState: 'paused' }} }},
    window: {{
      AudioContext: gainFail ? null : function() {{ audioCtxCtors++; return fakeCtx; }},
      playbackMode: 'mode1',
      wasPausedByUser: true,
      _wasExternallyInterrupted: false,
      isCallActive: false,
    }},
    document: {{
      getElementById: (id) => id === 'audio-player-1' ? activeEl : null,
      addEventListener() {{}},
    }},
  }};
  vm.createContext(sandbox);
  vm.runInContext({json.dumps(class_src)} + '; globalThis.DualAudioPingPong = DualAudioPingPong;', sandbox);

  const p = new sandbox.DualAudioPingPong();
  p._preventAutoplay = true;
  p._playSeq = 7;
  p._resumeRampUntilCtxTime = 500;
  p.addEventListener('play', () => {{ fwdPlay++; }});
  p.addEventListener('playing', () => {{ fwdPlaying++; }});

  const started = p._pulseSuspendActiveSession();
  if (userResumesMidPulse) {{
    sandbox.window.wasPausedByUser = false;
    p._preventAutoplay = false;
    p._playSeq++;
  }}
  await new Promise(r => setTimeout(r, 15));

  return {{
    started,
    playCalls,
    pauseCalls,
    fwdPlay,
    fwdPlaying,
    audioCtxCtors,
    activePaused: activeEl.paused,
    volume: activeEl.volume,
    muted: activeEl.muted,
    gainVal: gainParam.value,
    handledAt: p._pauseCommitHandledAt,
    msState: sandbox.navigator.mediaSession.playbackState,
    wp: sandbox.window.wasPausedByUser,
    pa: p._preventAutoplay,
  }};
}}

(async () => {{
  const mobileOk = await runPulse({{ isMobile: true }});
  const abortOnResume = await runPulse({{ isMobile: true, userResumesMidPulse: true }});
  const desktop = await runPulse({{ isMobile: false }});
  const noReady = await runPulse({{ isMobile: true, readyState: 0 }});
  const ended = await runPulse({{ isMobile: true, ended: true }});
  const gainFail = await runPulse({{ isMobile: true, gainFail: true }});
  console.log(JSON.stringify({{ mobileOk, abortOnResume, desktop, noReady, ended, gainFail }}));
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        data = self._run_node(node_script)

        ok = data["mobileOk"]
        self.assertTrue(ok["started"])
        self.assertEqual(ok["playCalls"], 1)
        self.assertEqual(ok["pauseCalls"], 1)
        self.assertEqual(ok["fwdPlay"], 0)
        self.assertEqual(ok["fwdPlaying"], 0)
        self.assertTrue(ok["activePaused"])
        self.assertEqual(ok["volume"], 1.0)
        self.assertFalse(ok["muted"])
        self.assertAlmostEqual(ok["gainVal"], 0.0001, places=4)
        self.assertGreater(ok["handledAt"], 0)
        self.assertEqual(ok["msState"], "paused")
        self.assertTrue(ok["wp"])
        self.assertTrue(ok["pa"])

        # If user resumes before finishPulse macrotask fires, never pause them.
        ab = data["abortOnResume"]
        self.assertTrue(ab["started"])
        self.assertEqual(ab["playCalls"], 1)
        self.assertEqual(ab["pauseCalls"], 0)
        self.assertFalse(ab["activePaused"])

        # Guarded exclusions: desktop, readyState=0, ended=true, gain init failure.
        for key in ("desktop", "noReady", "ended", "gainFail"):
            self.assertFalse(data[key]["started"], key)
            self.assertEqual(data[key]["playCalls"], 0, key)
            self.assertEqual(data[key]["pauseCalls"], 0, key)
        self.assertEqual(data["desktop"]["audioCtxCtors"], 0)


if __name__ == "__main__":
    unittest.main()
