import json
import os
import re
import subprocess
import unittest


class TestInitialFetchDiagAndTimeout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_dir = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(cls.base_dir, "js", "dom.js"), "r", encoding="utf-8") as f:
            cls.dom_js = f.read()

    def _extract_player_class(self):
        match = re.search(
            r"(class DualAudioPingPong extends EventTarget \{[\s\S]*?\n    \})\n\s*const audioPlayer",
            self.dom_js,
        )
        self.assertIsNotNone(match, "DualAudioPingPong class not found in dom.js")
        return match.group(1)

    def _run_node(self, script):
        proc = subprocess.run(
            ["node"],
            input=script,
            cwd=self.base_dir,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            self.fail(f"Node script failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_zero_emojis_and_lf(self):
        emoji_re = re.compile(
            r"[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]",
            flags=re.UNICODE,
        )
        with open(__file__, "rb") as f:
            self.assertEqual(f.read().count(b"\r\n"), 0)
        with open(__file__, "r", encoding="utf-8") as f:
            self.assertEqual(emoji_re.findall(f.read()), [])
        self.assertEqual(emoji_re.findall(self.dom_js), [])

    def test_adaptive_timeout_and_diag_capture_on_failure_and_slow_headers(self):
        class_src = self._extract_player_class()
        script = f"""
const vm = require('vm');
class FakeEvent {{ constructor(type) {{ this.type = type; }} }}
class FakeTarget {{
  constructor() {{ this._ls = new Map(); }}
  addEventListener(t, fn, opts) {{
    if (!this._ls.has(t)) this._ls.set(t, []);
    this._ls.get(t).push({{ fn, once: Boolean(opts && opts.once) }});
  }}
  removeEventListener(t, fn) {{
    const arr = this._ls.get(t);
    if (!arr) return;
    const i = arr.findIndex(e => e.fn === fn);
    if (i >= 0) arr.splice(i, 1);
  }}
  dispatchEvent(ev) {{
    const arr = (this._ls.get(ev.type) || []).slice();
    for (const e of arr) {{
      if (e.once) this.removeEventListener(ev.type, e.fn);
      e.fn.call(this, ev);
    }}
  }}
}}
const makeAudioEl = () => {{
  const el = new FakeTarget();
  el.src = '';
  el.paused = true;
  el.currentTime = 0;
  el.duration = 180;
  el.volume = 1;
  el.muted = false;
  el.playbackRate = 1;
  el.readyState = 4;
  el.error = null;
  el.pause = () => {{ el.paused = true; }};
  el.play = () => {{ el.paused = false; return Promise.resolve(); }};
  return el;
}};
class FakeSourceBuffer extends FakeTarget {{
  constructor() {{
    super();
    this.updating = false;
    this.timestampOffset = 0;
    this.buffered = {{ length: 0, start: () => 0, end: () => 0 }};
  }}
  abort() {{}}
  remove() {{
    this.updating = true;
    setImmediate(() => {{ this.updating = false; this.dispatchEvent(new FakeEvent('updateend')); }});
  }}
  appendBuffer() {{
    this.updating = true;
    setImmediate(() => {{
      this.updating = false;
      this.buffered = {{ length: 1, start: () => 0, end: () => 12 }};
      this.dispatchEvent(new FakeEvent('updateend'));
    }});
  }}
}}
class FakeMediaSource extends FakeTarget {{
  static isTypeSupported() {{ return true; }}
  constructor() {{
    super();
    this.readyState = 'closed';
    this.duration = NaN;
    setImmediate(() => {{
      this.readyState = 'open';
      this.dispatchEvent(new FakeEvent('sourceopen'));
    }});
  }}
  addSourceBuffer() {{ return new FakeSourceBuffer(); }}
  removeSourceBuffer() {{}}
  endOfStream() {{ this.readyState = 'ended'; }}
}}
class FakeHeaders {{
  constructor(init = {{}}) {{ this._m = Object.assign({{}}, init); }}
  get(k) {{
    const lk = String(k).toLowerCase();
    for (const [key, val] of Object.entries(this._m)) {{
      if (key.toLowerCase() === lk) return val;
    }}
    return null;
  }}
}}

const warns = [];
const timeoutDelays = [];
let mockNow = 1000;
let fetchImpl = async () => {{ throw new Error('unset'); }};
const sandbox = {{
  console: {{ log() {{}}, warn: (...a) => warns.push(a), error() {{}} }},
  EventTarget: FakeTarget,
  Event: FakeEvent,
  AbortController,
  MediaSource: FakeMediaSource,
  Headers: FakeHeaders,
  Response: class Response {{ constructor(b, o = {{}}) {{ this.body = b; this.status = o.status || 200; this.headers = o.headers; }} }},
  Blob,
  Uint8Array,
  URL,
  Promise,
  Error,
  Map,
  Set,
  Array,
  Object,
  Number,
  String,
  Boolean,
  Math,
  Date: {{ now: () => mockNow }},
  setTimeout: (fn, ms, ...args) => {{
    if (ms === 5000 || ms === 10000) timeoutDelays.push(ms);
    if (ms >= 300 && ms <= 2000) return setTimeout(fn, 1, ...args);
    return setTimeout(fn, ms, ...args);
  }},
  clearTimeout,
  setInterval,
  clearInterval,
  isMobileDevice: false,
  hasMediaSession: false,
  document: {{ createElement: makeAudioEl, getElementById: makeAudioEl, addEventListener() {{}}, removeEventListener() {{}} }},
  navigator: {{ onLine: true, mediaSession: {{ playbackState: 'none' }} }},
  performance: {{
    getEntriesByName: () => [{{
      nextHopProtocol: 'h3',
      domainLookupStart: 10,
      domainLookupEnd: 15,
      connectStart: 15,
      connectEnd: 40,
      secureConnectionStart: 25,
      startTime: 0,
      responseStart: 5120,
      transferSize: 0,
    }}],
  }},
  caches: null,
  fetch: (...args) => fetchImpl(...args),
  window: null,
  wasPausedByUser: false,
  addEventListener() {{}},
  removeEventListener() {{}},
}};
sandbox.URL.createObjectURL = () => 'blob:mock-mse';
sandbox.URL.revokeObjectURL = () => {{}};
sandbox.window = sandbox;
sandbox.window.isSlowNetwork = () => false;
vm.createContext(sandbox);
vm.runInContext({json.dumps(class_src)} + '; globalThis.DualAudioPingPong = DualAudioPingPong;', sandbox);

const makeOkRes = () => ({{
  ok: true,
  status: 200,
  headers: new FakeHeaders({{ 'Content-Type': 'video/webm', 'X-Edge-Cache': 'MISS', 'Server-Timing': 'edge;dur=2, upstream;dur=310' }}),
  body: {{
    getReader: () => {{
      let sent = false;
      return {{
        read: async () => {{
          if (!sent) {{ sent = true; return {{ value: new Uint8Array(45000), done: false }}; }}
          return {{ value: undefined, done: true }};
        }},
        cancel: async () => {{}},
      }};
    }},
  }},
}});

(async () => {{
  // 1. Slow network: attempt 0 MUST use 10000ms, fail once to log diag, then succeed
  sandbox.window.isSlowNetwork = () => true;
  sandbox._audioFetchDiag = [];
  let calls = 0;
  fetchImpl = async () => {{
    calls++;
    if (calls === 1) throw new Error('Simulated stall');
    return makeOkRes();
  }};
  const p1 = new sandbox.DualAudioPingPong(makeAudioEl(), makeAudioEl());
  await p1.switchTrack('https://example.invalid/Driving/uNqMukFq3as.webm', false, 10, 0);
  const slowDelays = timeoutDelays.slice();
  const diagAfterSlow = sandbox._audioFetchDiag.slice();

  // 2. Fast network: attempt 0 uses 5000ms, fast success records ZERO diag entries
  timeoutDelays.length = 0;
  sandbox.window.isSlowNetwork = () => false;
  sandbox._audioFetchDiag = [];
  calls = 0;
  fetchImpl = async () => makeOkRes();
  const p2 = new sandbox.DualAudioPingPong(makeAudioEl(), makeAudioEl());
  await p2.switchTrack('https://example.invalid/Driving/g3tDx7Jud3E.webm', false, 10, 0);
  const fastDelays = timeoutDelays.slice();
  const diagAfterFast = sandbox._audioFetchDiag.slice();

  // 3. Fast network with attempt 0 failure -> retry attempt 1 uses 10000ms
  timeoutDelays.length = 0;
  sandbox._audioFetchDiag = [];
  calls = 0;
  fetchImpl = async () => {{
    calls++;
    if (calls === 1) throw new Error('Initial fetch timeout');
    return makeOkRes();
  }};
  const p3 = new sandbox.DualAudioPingPong(makeAudioEl(), makeAudioEl());
  await p3.switchTrack('https://example.invalid/Driving/LB0_QLJ4ZV8.webm', false, 10, 0);
  const fastRetryDelays = timeoutDelays.slice();
  const diagAfterFastRetry = sandbox._audioFetchDiag.slice();

  // 4. Slow header arrival (>= 3000ms) records diag even on HTTP 200
  sandbox._audioFetchDiag = [];
  fetchImpl = async () => {{
    mockNow += 3200;
    return makeOkRes();
  }};
  const p4 = new sandbox.DualAudioPingPong(makeAudioEl(), makeAudioEl());
  await p4.switchTrack('https://example.invalid/Driving/slowHdr.webm', false, 10, 0);
  const diagAfterSlowHdr = sandbox._audioFetchDiag.slice();

  // 5. Ring buffer caps at 20 entries
  sandbox._audioFetchDiag = Array.from({{ length: 20 }}, (_, i) => ({{ i }}));
  calls = 0;
  fetchImpl = async () => {{
    calls++;
    if (calls === 1) throw new Error('Cap test');
    return makeOkRes();
  }};
  const p5 = new sandbox.DualAudioPingPong(makeAudioEl(), makeAudioEl());
  await p5.switchTrack('https://example.invalid/Driving/capTest.webm', false, 10, 0);
  const capLen = sandbox._audioFetchDiag.length;
  const capLast = sandbox._audioFetchDiag[sandbox._audioFetchDiag.length - 1];

  console.log(JSON.stringify({{
    slowDelays,
    diagAfterSlow,
    fastDelays,
    diagAfterFast,
    fastRetryDelays,
    diagAfterFastRetry,
    diagAfterSlowHdr,
    capLen,
    capLast,
    warnCount: warns.length,
  }}));
  process.exit(0);
}})().catch(err => {{
  console.error(err && (err.stack || err.message || String(err)));
  process.exit(1);
}});
"""
        data = self._run_node(script)
        self.assertEqual(data["slowDelays"][0], 10000)
        self.assertEqual(len(data["diagAfterSlow"]), 1)
        rec = data["diagAfterSlow"][0]
        self.assertEqual(rec["file"], "uNqMukFq3as.webm")
        self.assertEqual(rec["attempt"], 0)
        self.assertEqual(rec["timeoutMs"], 10000)
        self.assertEqual(rec["proto"], "h3")
        self.assertEqual(rec["ttfbMs"], 5120)
        self.assertTrue(rec["isSlow"])

        self.assertEqual(data["fastDelays"][0], 5000)
        self.assertEqual(data["diagAfterFast"], [])

        self.assertEqual(data["fastRetryDelays"][0], 5000)
        self.assertIn(10000, data["fastRetryDelays"])
        self.assertEqual(len(data["diagAfterFastRetry"]), 1)
        self.assertEqual(data["diagAfterFastRetry"][0]["file"], "LB0_QLJ4ZV8.webm")
        self.assertEqual(data["diagAfterFastRetry"][0]["timeoutMs"], 5000)

        self.assertEqual(len(data["diagAfterSlowHdr"]), 1)
        self.assertEqual(data["diagAfterSlowHdr"][0]["file"], "slowHdr.webm")
        self.assertEqual(data["diagAfterSlowHdr"][0]["edgeCache"], "MISS")
        self.assertEqual(data["diagAfterSlowHdr"][0]["serverTiming"], "edge;dur=2, upstream;dur=310")
        self.assertIsNone(data["diagAfterSlowHdr"][0]["err"])

        self.assertEqual(data["capLen"], 20)
        self.assertEqual(data["capLast"]["file"], "capTest.webm")
        self.assertEqual(data["warnCount"], 4)


if __name__ == "__main__":
    unittest.main()
