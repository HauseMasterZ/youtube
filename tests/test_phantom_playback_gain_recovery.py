import json
import os
import subprocess
import unittest


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestPhantomPlaybackGainRecovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT_DIR, "js", "dom.js"), "r", encoding="utf-8") as f:
            cls.dom_js = f.read()

    def _run_node(self, script_body):
        start = self.dom_js.index("    class DualAudioPingPong extends EventTarget {")
        end = self.dom_js.index("    const audioPlayer = new DualAudioPingPong();", start)
        class_src = self.dom_js[start:end]
        harness = f"""
const listeners = new Map();
const docListeners = new Map();
let isMobileDevice = true;
let hasMediaSession = true;
const mockAudioEl = {{
    paused: false,
    muted: false,
    volume: 1.0,
    currentTime: 10.0,
    duration: 200.0,
    readyState: 4,
    seeking: false,
    ended: false,
    src: 'blob:mse',
    buffered: {{ length: 1, start: () => 0, end: () => 180 }},
    addEventListener(type, fn) {{
        if (!listeners.has(type)) listeners.set(type, []);
        listeners.get(type).push(fn);
    }},
    removeEventListener(type, fn) {{
        const arr = listeners.get(type) || [];
        listeners.set(type, arr.filter(x => x !== fn));
    }},
    dispatch(type) {{
        for (const fn of (listeners.get(type) || []).slice()) fn({{ type }});
    }},
    play() {{ this.paused = false; return Promise.resolve(); }},
    pause() {{ this.paused = true; }},
    load() {{}},
}};
const document = {{
    hidden: false,
    getElementById(id) {{ return id === 'audio-player-1' ? mockAudioEl : null; }},
    addEventListener(type, fn) {{
        if (!docListeners.has(type)) docListeners.set(type, []);
        docListeners.get(type).push(fn);
    }},
}};
let paramOps = [];
let ctxResumeCalls = 0;
const mockGainParam = {{
    value: 1.0,
    cancelScheduledValues(t) {{ paramOps.push(['cancel', t]); }},
    // Intentionally do NOT mutate .value synchronously to model Chromium's 1-quantum audio-thread lag
    setValueAtTime(v, t) {{ paramOps.push(['set', v, t]); }},
    linearRampToValueAtTime(v, t) {{ paramOps.push(['ramp', v, t]); }},
}};
const mockCtx = {{
    state: 'running',
    currentTime: 10.0,
    destination: {{}},
    resume() {{ ctxResumeCalls++; this.state = 'running'; return Promise.resolve(); }},
    createMediaElementSource() {{ return {{ connect() {{}} }}; }},
    createGain() {{ return {{ gain: mockGainParam, connect() {{}} }}; }},
}};
const window = {{
    wasPausedByUser: false,
    isCallActive: false,
    isBtDisconnected: false,
    mode2HonestInterruptPause: false,
    _wasExternallyInterrupted: false,
    playbackMode: 'mode1',
    AudioContext: function() {{ return mockCtx; }},
}};
const navigator = {{ mediaSession: {{ playbackState: 'playing' }}, onLine: true }};
const seekBar = {{ max: '200' }};
const URL = {{ createObjectURL: () => 'blob:mse', revokeObjectURL: () => {{}} }};
const MediaSource = {{ isTypeSupported: () => true }};
{class_src}
const player = new DualAudioPingPong();
{script_body}
"""
        proc = subprocess.run(
            ["node"],
            input=harness,
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        return json.loads(proc.stdout.strip())

    def test_stale_gain_readback_after_switch_and_pulse_restores_audio(self):
        out = self._run_node("""
(async () => {
    player._ensureGainGraph();
    player._mseEnabled = true;
    player._mediaSource = { readyState: 'open', duration: 200 };
    player._sourceBuffer = { buffered: { length: 1, start: () => 0, end: () => 180 }, updating: false };
    player._mediaSourceUrl = 'blob:mse';

    // Simulate mobile MSE switchTrack setting floor without updating .value synchronously
    mockGainParam.value = 1.0;
    player._gainSilenced = 'floor';
    player._resumeRampUntilCtxTime = 0;
    mockGainParam.cancelScheduledValues(10.0);
    mockGainParam.setValueAtTime(0.0001, 10.0);

    // Even with stale gain.value === 1.0, _resumeGainIfNeeded must cancel floor and ramp from 0.0001 -> 1.0
    paramOps = [];
    player._resumeGainIfNeeded(false);
    const afterSwitchOps = paramOps.slice();
    const silencedAfterSwitch = player._gainSilenced;

    // Simulate _pulseSuspendActiveSession leaving floor active with stale gain.value === 1.0
    mockAudioEl.paused = true;
    window.wasPausedByUser = true;
    player._preventAutoplay = true;
    player._pulseSuspendActiveSession();
    const silencedAfterPulse = player._gainSilenced;

    window.wasPausedByUser = false;
    player._preventAutoplay = false;
    mockAudioEl.paused = false;
    mockGainParam.value = 1.0; // stale readback
    paramOps = [];
    player._resumeGainIfNeeded(false);
    const afterPulseResumeOps = paramOps.slice();
    const silencedAfterPulseResume = player._gainSilenced;

    // Simulate suspended AudioContext and silenced flag surviving into timeupdate during active playback
    mockCtx.state = 'suspended';
    player._gainSilenced = 'floor';
    mockGainParam.value = 1.0;
    player.switching = false;
    player._pendingSeek = null;
    ctxResumeCalls = 0;
    paramOps = [];
    mockAudioEl.dispatch('timeupdate');
    const resumeCallsOnTimeupdate = ctxResumeCalls;
    const opsOnTimeupdate = paramOps.slice();
    const silencedAfterTimeupdate = player._gainSilenced;

    console.log(JSON.stringify({
        afterSwitchOps, silencedAfterSwitch,
        silencedAfterPulse, afterPulseResumeOps, silencedAfterPulseResume,
        resumeCallsOnTimeupdate, opsOnTimeupdate, silencedAfterTimeupdate,
    }));
})();
""")
        self.assertEqual(out["afterSwitchOps"][0][0], "cancel")
        self.assertEqual(out["afterSwitchOps"][1], ["set", 0.0001, 10])
        self.assertEqual(out["afterSwitchOps"][2][0], "ramp")
        self.assertEqual(out["afterSwitchOps"][2][1], 1.0)
        self.assertFalse(out["silencedAfterSwitch"])

        self.assertEqual(out["silencedAfterPulse"], "floor")
        self.assertEqual(out["afterPulseResumeOps"][0][0], "cancel")
        self.assertEqual(out["afterPulseResumeOps"][1], ["set", 0.0001, 10])
        self.assertEqual(out["afterPulseResumeOps"][2][1], 1.0)
        self.assertFalse(out["silencedAfterPulseResume"])

        self.assertGreaterEqual(out["resumeCallsOnTimeupdate"], 1)
        self.assertEqual(out["opsOnTimeupdate"][0][0], "cancel")
        self.assertEqual(out["opsOnTimeupdate"][2][1], 1.0)
        self.assertFalse(out["silencedAfterTimeupdate"])

    def test_desktop_switch_clears_fade_interval_and_restores_volume(self):
        out = self._run_node("""
(async () => {
    isMobileDevice = false;
    player._gainCtx = null;
    player._gainNode = null;
    player._gainInitFailed = false;
    let fadeTicks = 0;
    player.fadeInterval = setInterval(() => { fadeTicks++; mockAudioEl.volume = 0.1; }, 5);
    mockAudioEl.volume = 0.2;
    mockAudioEl.muted = true;
    await player._executeSwitchTrack('', false, 0, null, true);
    const fadeCleared = (player.fadeInterval === null);
    await new Promise(r => setTimeout(r, 25));
    console.log(JSON.stringify({ fadeCleared, fadeTicks, volAfter: mockAudioEl.volume, mutedAfter: mockAudioEl.muted }));
})();
""")
        self.assertTrue(out["fadeCleared"])
        self.assertEqual(out["fadeTicks"], 0)
        self.assertEqual(out["volAfter"], 1.0)
        self.assertFalse(out["mutedAfter"])

    def test_source_guards_present(self):
        self.assertIn("this._gainSilenced = 'floor';", self.dom_js)
        self.assertIn("this._gainSilenced = 'ramp';", self.dom_js)
        self.assertIn("const hadPendingPauseFade = Boolean(this._pauseCommitTimer);", self.dom_js)
        self.assertIn("if (hadPendingPauseFade || curVal < 0.99)", self.dom_js)
        self.assertIn("if (!hadPendingPauseFade && !this._gainSilenced && this._resumeRampUntilCtxTime > now) return;", self.dom_js)


if __name__ == "__main__":
    unittest.main()
