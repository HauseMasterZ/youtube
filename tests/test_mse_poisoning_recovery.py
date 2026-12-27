import json
import os
import re
import subprocess
import unittest


class TestMsePoisoningRecovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.base_dir = base_dir
        with open(os.path.join(base_dir, "js", "dom.js"), "r", encoding="utf-8") as f:
            cls.dom_src = f.read()
        with open(os.path.join(base_dir, "js", "main.js"), "r", encoding="utf-8") as f:
            cls.main_src = f.read()
        with open(__file__, "r", encoding="utf-8") as f:
            cls.test_src = f.read()

    def _run_node(self, script):
        proc = subprocess.run(
            ["node"],
            input=script,
            cwd=self.base_dir,
            capture_output=True,
            text=True,
            timeout=20,
        )
        if proc.returncode != 0:
            self.fail(f"Node script failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def _extract_player_class(self):
        match = re.search(
            r"(class DualAudioPingPong extends EventTarget \{[\s\S]*?\n    \})\n\s*const audioPlayer",
            self.dom_src,
        )
        self.assertIsNotNone(match, "DualAudioPingPong class not found in dom.js")
        return match.group(1)

    def test_zero_emojis(self):
        emoji_re = re.compile(
            r"[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]",
            flags=re.UNICODE,
        )
        for name, src in [
            ("dom.js", self.dom_src),
            ("main.js", self.main_src),
            ("test_mse_poisoning_recovery.py", self.test_src),
        ]:
            self.assertEqual(emoji_re.findall(src), [], f"Found emoji in {name}")

    def test_init_append_error_cancels_stream_resets_ended_mse_and_recovers_next_track(self):
        class_src = self._extract_player_class()
        node_script = f"""
const vm = require('vm');
class FakeEvent {{ constructor(type) {{ this.type = type; }} }}
class FakeTarget {{
  constructor() {{ this._listeners = new Map(); }}
  addEventListener(t, fn, opts) {{
    if (!this._listeners.has(t)) this._listeners.set(t, []);
    this._listeners.get(t).push({{ fn, once: Boolean(opts && opts.once) }});
  }}
  removeEventListener(t, fn) {{
    const arr = this._listeners.get(t);
    if (!arr) return;
    const i = arr.findIndex(e => e.fn === fn);
    if (i >= 0) arr.splice(i, 1);
  }}
  dispatchEvent(ev) {{
    const arr = (this._listeners.get(ev.type) || []).slice();
    for (const e of arr) {{
      if (e.once) this.removeEventListener(ev.type, e.fn);
      e.fn.call(this, ev);
    }}
  }}
}}

let activeEl = new FakeTarget();
activeEl.src = 'blob:mse-1';
activeEl.paused = false;
activeEl.currentTime = 0;
activeEl.duration = 180;
activeEl.volume = 1;
activeEl.muted = false;
activeEl.playbackRate = 1;
activeEl.readyState = 4;
activeEl.error = null;
activeEl.pause = () => {{ activeEl.paused = true; }};
activeEl.play = () => {{ activeEl.paused = false; return Promise.resolve(); }};

let msCounter = 0;
let sbMode = 'fail_corrupt';
let readerCanceled = 0;
let fetchAborted = 0;
let fetchUrls = [];
let resetCount = 0;
let errorEvents = 0;
let loadedMetaEvents = 0;

class FakeMediaSource extends FakeTarget {{
  constructor() {{
    super();
    this.id = ++msCounter;
    this.readyState = 'open';
    this.duration = NaN;
  }}
  static isTypeSupported() {{ return true; }}
  addSourceBuffer() {{
    const ms = this;
    const sb = new FakeTarget();
    sb.updating = false;
    sb.buffered = {{ length: 0, start: () => 0, end: () => 0 }};
    sb.abort = () => {{}};
    sb.remove = () => {{}};
    sb.appendBuffer = () => {{
      if (sbMode === 'fail_corrupt') {{
        // Simulate Chromium WebM demux failure transitioning MediaSource to ended (not closed)
        ms.readyState = 'ended';
        activeEl.error = {{ code: 3 }};
        sb.dispatchEvent(new FakeEvent('error'));
        return;
      }}
      sb.buffered = {{ length: 1, start: () => 0, end: () => 180 }};
      sb.dispatchEvent(new FakeEvent('updateend'));
    }};
    return sb;
  }}
  removeSourceBuffer() {{}}
  endOfStream() {{ this.readyState = 'ended'; }}
}}

const fakeCache = {{
  async match() {{ return null; }},
  async put() {{}},
}};

const origURL = URL;
const FakeURL = {{
  createObjectURL(ms) {{
    const u = 'blob:mse-' + ms.id;
    setTimeout(() => ms.dispatchEvent(new FakeEvent('sourceopen')), 0);
    return u;
  }},
  revokeObjectURL() {{}},
}};

async function fakeFetch(u, opts) {{
  fetchUrls.push(u);
  if (opts && opts.signal) {{
    opts.signal.addEventListener('abort', () => {{ fetchAborted++; }});
  }}
  let sent = false;
  return {{
    ok: true,
    status: 200,
    headers: {{ get: (k) => k === 'Content-Type' ? 'video/webm' : '50000' }},
    body: {{
      getReader() {{
        return {{
          async read() {{
            if (!sent) {{
              sent = true;
              return {{ value: new Uint8Array(45000), done: false }};
            }}
            return {{ value: undefined, done: true }};
          }},
          async cancel() {{ readerCanceled++; }},
        }};
      }},
    }},
  }};
}}

const sandbox = {{
  EventTarget: FakeTarget,
  Event: FakeEvent,
  AbortController,
  URL: FakeURL,
  fetch: fakeFetch,
  console: {{ warn() {{}}, log() {{}}, error: console.error }},
  setTimeout,
  clearTimeout,
  setInterval,
  clearInterval,
  isMobileDevice: true,
  hasMediaSession: false,
  MediaSource: FakeMediaSource,
  caches: {{ open: async () => fakeCache }},
  navigator: {{ onLine: true }},
  window: {{
    wasPausedByUser: false,
    _wasExternallyInterrupted: false,
    isBtDisconnected: false,
    isCallActive: false,
    playbackMode: 'mode1',
    caches: {{ open: async () => fakeCache }},
    addEventListener() {{}},
    removeEventListener() {{}},
  }},
  document: {{
    hidden: false,
    getElementById: (id) => id === 'audio-player-1' ? activeEl : null,
    addEventListener() {{}},
  }},
}};
sandbox.window.MediaSource = FakeMediaSource;
sandbox.window.navigator = sandbox.navigator;
vm.createContext(sandbox);
vm.runInContext({json.dumps(class_src)} + '; globalThis.DualAudioPingPong = DualAudioPingPong;', sandbox);

(async () => {{
  const player = new sandbox.DualAudioPingPong();
  const origReset = player._resetMSE.bind(player);
  player._resetMSE = () => {{
    resetCount++;
    activeEl.error = null;
    return origReset();
  }};
  player.addEventListener('error', () => {{ errorEvents++; }});
  player.addEventListener('loadedmetadata', () => {{ loadedMetaEvents++; }});

  await player.switchTrack('https://example.invalid/corrupt.webm', false, 180);
  await new Promise(r => setTimeout(r, 25));

  const afterCorrupt = {{
    readerCanceled,
    fetchAborted,
    resetCount,
    errorEvents,
    msePoisoned: player._msePoisoned,
    msState: player._mediaSource ? player._mediaSource.readyState : null,
    msId: player._mediaSource ? player._mediaSource.id : 0,
  }};

  // Switch to valid track: must succeed on clean fresh MediaSource without cascading error
  sbMode = 'ok';
  await player.switchTrack('https://example.invalid/valid.webm', false, 180);
  await new Promise(r => setTimeout(r, 25));

  console.log(JSON.stringify({{
    afterCorrupt,
    loadedMetaEvents,
    finalErrorEvents: errorEvents,
    finalPoisoned: player._msePoisoned,
    finalMsId: player._mediaSource ? player._mediaSource.id : 0,
    fetchUrls,
  }}));
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        data = self._run_node(node_script)
        self.assertGreaterEqual(data["afterCorrupt"]["readerCanceled"], 1)
        self.assertGreaterEqual(data["afterCorrupt"]["fetchAborted"], 1)
        # First switch initializes via _initMSE; poison recovery calls _resetMSE once (id 1 -> 2)
        self.assertEqual(data["afterCorrupt"]["resetCount"], 1)
        self.assertEqual(data["afterCorrupt"]["msId"], 2)
        self.assertEqual(data["afterCorrupt"]["errorEvents"], 1)
        self.assertFalse(data["afterCorrupt"]["msePoisoned"])
        self.assertEqual(data["afterCorrupt"]["msState"], "open")
        self.assertGreaterEqual(data["loadedMetaEvents"], 1)
        self.assertEqual(data["finalErrorEvents"], 1)
        self.assertFalse(data["finalPoisoned"])
        self.assertEqual(data["finalMsId"], 2)

    def test_healthy_ended_mse_reused_while_unexpected_ended_or_error_resets(self):
        class_src = self._extract_player_class()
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
activeEl.src = 'blob:keep-1';
activeEl.paused = true;
activeEl.currentTime = 0;
activeEl.duration = 180;
activeEl.volume = 1;
activeEl.muted = false;
activeEl.playbackRate = 1;
activeEl.readyState = 4;
activeEl.error = null;
activeEl.pause = () => {{ activeEl.paused = true; }};
activeEl.play = () => {{ activeEl.paused = false; return Promise.resolve(); }};

class FakeMediaSource extends FakeTarget {{
  static isTypeSupported() {{ return true; }}
}}
const fakeCache = {{ async match() {{ return null; }}, async put() {{}} }};

const sandbox = {{
  EventTarget: FakeTarget,
  Event: FakeEvent,
  AbortController,
  URL: {{ createObjectURL: () => 'blob:new', revokeObjectURL() {{}} }},
  fetch: async () => ({{
    ok: true,
    status: 200,
    headers: {{ get: (k) => k === 'Content-Type' ? 'video/webm' : (k === 'Content-Length' ? '45000' : null) }},
    body: {{
      getReader() {{
        let sent = false;
        return {{
          async read() {{
            if (!sent) {{
              sent = true;
              return {{ value: new Uint8Array(45000), done: false }};
            }}
            return {{ value: undefined, done: true }};
          }},
          async cancel() {{}},
        }};
      }},
    }},
  }}),
  console: {{ warn() {{}}, log() {{}}, error: console.error }},
  setTimeout,
  clearTimeout,
  setInterval,
  clearInterval,
  isMobileDevice: true,
  hasMediaSession: false,
  MediaSource: FakeMediaSource,
  caches: {{ open: async () => fakeCache }},
  navigator: {{ onLine: true }},
  window: {{
    wasPausedByUser: true,
    isBtDisconnected: false,
    isCallActive: false,
    playbackMode: 'mode1',
    caches: {{ open: async () => fakeCache }},
    addEventListener() {{}},
    removeEventListener() {{}},
  }},
  document: {{
    hidden: false,
    getElementById: (id) => id === 'audio-player-1' ? activeEl : null,
    addEventListener() {{}},
  }},
}};
sandbox.window.MediaSource = FakeMediaSource;
sandbox.window.navigator = sandbox.navigator;
vm.createContext(sandbox);
vm.runInContext({json.dumps(class_src)} + '; globalThis.DualAudioPingPong = DualAudioPingPong;', sandbox);

(async () => {{
  const player = new sandbox.DualAudioPingPong();
  let resetCalls = 0;
  const makeSb = () => {{
    const sb = new FakeTarget();
    sb.updating = false;
    sb.buffered = {{ length: 0, start: () => 0, end: () => 0 }};
    sb.abort = () => {{}};
    sb.remove = () => {{}};
    sb.appendBuffer = () => {{ sb.dispatchEvent(new FakeEvent('updateend')); }};
    return sb;
  }};
  player._resetMSE = () => {{
    resetCalls++;
    player._msePoisoned = false;
    activeEl.error = null;
    player._mediaSource = {{ readyState: 'open', duration: 180, addEventListener() {{}}, endOfStream() {{ this.readyState = 'ended'; }} }};
    player._sourceBuffer = makeSb();
    player._mseReady = Promise.resolve();
    player._mseEnabled = true;
    player._mseInitialized = true;
    player._mediaSourceUrl = activeEl.src;
  }};
  player._mseInitialized = true;
  player._mseEnabled = true;
  player._mseReady = Promise.resolve();
  player._mediaSourceUrl = 'blob:keep-1';
  player._mediaSource = {{ readyState: 'ended', duration: 180, addEventListener() {{}}, endOfStream() {{ this.readyState = 'ended'; }} }};
  player._sourceBuffer = makeSb();

  // 1) Healthy ended MediaSource without _msePoisoned or active.error: must NOT reset MSE
  player._streamDone = true;
  player._msePoisoned = false;
  await player.switchTrack('https://example.invalid/t2.webm', true, 180);
  const afterNormalEnd = resetCalls;

  // 2) Explicitly poisoned MediaSource (_msePoisoned=true, readyState='ended'): MUST reset MSE
  player._streamDone = false;
  player._msePoisoned = true;
  player._mediaSource = {{ readyState: 'ended', duration: 180, addEventListener() {{}} }};
  await player.switchTrack('https://example.invalid/t3.webm', true, 180);
  const afterPoisonedEnd = resetCalls;

  // 3) active.error non-null even when readyState='open': MUST reset MSE
  player._mediaSource = {{ readyState: 'open', duration: 180, addEventListener() {{}} }};
  activeEl.error = {{ code: 3 }};
  await player.switchTrack('https://example.invalid/t4.webm', true, 180);
  const afterActiveError = resetCalls;

  // 4) QuotaExceededError in _appendToSourceBuffer must NOT mark _msePoisoned
  let quotaErrCaught = false;
  player._sourceBuffer = {{
    updating: false,
    buffered: {{ length: 0 }},
    addEventListener() {{}},
    removeEventListener() {{}},
    appendBuffer() {{
      const err = new Error('quota');
      err.name = 'QuotaExceededError';
      throw err;
    }},
  }};
  try {{
    await player._appendToSourceBuffer(new Uint8Array(10).buffer);
  }} catch (e) {{
    quotaErrCaught = true;
  }}

  console.log(JSON.stringify({{
    afterNormalEnd,
    afterPoisonedEnd,
    afterActiveError,
    quotaErrCaught,
    poisonedAfterQuota: player._msePoisoned,
  }}));
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        data = self._run_node(node_script)
        self.assertEqual(data["afterNormalEnd"], 0)
        self.assertEqual(data["afterPoisonedEnd"], 1)
        self.assertEqual(data["afterActiveError"], 2)
        self.assertTrue(data["quotaErrCaught"])
        self.assertFalse(data["poisonedAfterQuota"])

    def test_background_poisoned_append_resets_mse_without_retry_loop(self):
        class_src = self._extract_player_class()
        node_script = f"""
const vm = require('vm');
class FakeEvent {{ constructor(type) {{ this.type = type; }} }}
class FakeTarget {{
  constructor() {{ this._listeners = new Map(); }}
  addEventListener(t, fn, opts) {{
    if (!this._listeners.has(t)) this._listeners.set(t, []);
    this._listeners.get(t).push({{ fn, once: Boolean(opts && opts.once) }});
  }}
  removeEventListener(t, fn) {{
    const arr = this._listeners.get(t);
    if (!arr) return;
    const i = arr.findIndex(e => e.fn === fn);
    if (i >= 0) arr.splice(i, 1);
  }}
  dispatchEvent(ev) {{
    for (const e of (this._listeners.get(ev.type) || []).slice()) {{
      if (e.once) this.removeEventListener(ev.type, e.fn);
      e.fn.call(this, ev);
    }}
  }}
}}
const activeEl = new FakeTarget();
activeEl.src = 'blob:mse-1';
activeEl.paused = false;
activeEl.currentTime = 0;
activeEl.duration = 180;
activeEl.volume = 1;
activeEl.muted = false;
activeEl.playbackRate = 1;
activeEl.readyState = 4;
activeEl.error = null;
activeEl.pause = () => {{ activeEl.paused = true; }};
activeEl.play = () => {{ activeEl.paused = false; return Promise.resolve(); }};

let appendNum = 0;
let readerCancels = 0;
let fetchCount = 0;
let resetCount = 0;
let errorEvents = 0;

class FakeMediaSource extends FakeTarget {{
  constructor() {{
    super();
    this.readyState = 'open';
    this.duration = NaN;
  }}
  static isTypeSupported() {{ return true; }}
  addSourceBuffer() {{
    const sb = new FakeTarget();
    sb.updating = false;
    sb.buffered = {{ length: 1, start: () => 0, end: () => 2 }};
    sb.abort = () => {{}};
    sb.remove = () => {{}};
    sb.appendBuffer = () => {{
      appendNum++;
      if (appendNum === 2) {{
        sb.dispatchEvent(new FakeEvent('error'));
        return;
      }}
      sb.dispatchEvent(new FakeEvent('updateend'));
    }};
    return sb;
  }}
  removeSourceBuffer() {{}}
  endOfStream() {{ this.readyState = 'ended'; }}
}}

const fakeCache = {{ async match() {{ return null; }}, async put() {{}} }};
const sandbox = {{
  EventTarget: FakeTarget,
  Event: FakeEvent,
  AbortController,
  URL: {{
    createObjectURL(ms) {{
      setTimeout(() => ms.dispatchEvent(new FakeEvent('sourceopen')), 0);
      return 'blob:mse-fresh';
    }},
    revokeObjectURL() {{}},
  }},
  fetch: async () => {{
    fetchCount++;
    let step = 0;
    return {{
      ok: true,
      status: 200,
      headers: {{ get: (k) => k === 'Content-Type' ? 'video/webm' : '200000' }},
      body: {{
        getReader() {{
          return {{
            async read() {{
              step++;
              if (step === 1) return {{ value: new Uint8Array(45000), done: false }};
              if (step === 2) return {{ value: new Uint8Array(45000), done: false }};
              return {{ value: new Uint8Array(45000), done: false }};
            }},
            async cancel() {{ readerCancels++; }},
          }};
        }},
      }},
    }};
  }},
  console: {{ warn() {{}}, log() {{}}, error: console.error }},
  setTimeout,
  clearTimeout,
  setInterval,
  clearInterval,
  isMobileDevice: true,
  hasMediaSession: false,
  MediaSource: FakeMediaSource,
  caches: {{ open: async () => fakeCache }},
  navigator: {{ onLine: true }},
  window: {{
    wasPausedByUser: false,
    isBtDisconnected: false,
    isCallActive: false,
    playbackMode: 'mode1',
    caches: {{ open: async () => fakeCache }},
    addEventListener() {{}},
    removeEventListener() {{}},
  }},
  document: {{
    hidden: false,
    getElementById: (id) => id === 'audio-player-1' ? activeEl : null,
    addEventListener() {{}},
  }},
}};
sandbox.window.MediaSource = FakeMediaSource;
sandbox.window.navigator = sandbox.navigator;
vm.createContext(sandbox);
vm.runInContext({json.dumps(class_src)} + '; globalThis.DualAudioPingPong = DualAudioPingPong;', sandbox);

(async () => {{
  const player = new sandbox.DualAudioPingPong();
  const origReset = player._resetMSE.bind(player);
  player._resetMSE = () => {{ resetCount++; return origReset(); }};
  player.addEventListener('error', () => {{ errorEvents++; }});

  await player.switchTrack('https://example.invalid/mid-corrupt.webm', false, 180);
  await new Promise(r => setTimeout(r, 40));

  console.log(JSON.stringify({{ fetchCount, readerCancels, resetCount, errorEvents, msePoisoned: player._msePoisoned }}));
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        data = self._run_node(node_script)
        self.assertEqual(data["fetchCount"], 1)
        self.assertGreaterEqual(data["readerCancels"], 1)
        # First switch initializes via _initMSE; poisoned background append calls _resetMSE once
        self.assertEqual(data["resetCount"], 1)
        self.assertEqual(data["errorEvents"], 1)
        self.assertFalse(data["msePoisoned"])

    def test_main_recovery_on_meta_cleanup_and_url_guard(self):
        self.assertIn("function clearActiveRecoveryMetaListener()", self.main_src)
        self.assertIn("if (audioPlayer._currentUrl && audioPlayer._currentUrl !== recoveryUrl)", self.main_src)
        self.assertIn("activeRecoveryMetaCleanup = () => {", self.main_src)
        self.assertGreaterEqual(self.main_src.count("clearActiveRecoveryMetaListener();"), 6)


if __name__ == "__main__":
    unittest.main()
