import json
import os
import re
import subprocess
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN_JS = os.path.join(REPO_ROOT, "js", "main.js")


def extract_update_site_block():
    with open(MAIN_JS, "r", encoding="utf-8") as f:
        src = f.read()
    m = re.search(
        r'(let isUpdatingSite = false;[\s\S]*?window\.updateSiteApp = updateSiteApp;)',
        src,
    )
    if not m:
        raise AssertionError("Could not extract updateSiteApp block from js/main.js")
    return m.group(1)


def run_node_scenario(scenario_js):
    block = extract_update_site_block()
    harness = f"""
const vm = require('vm');
const assert = require('assert');

function createEventTarget() {{
    const map = new Map();
    return {{
        addEventListener(type, fn, opts) {{
            const list = map.get(type) || [];
            list.push({{ fn, once: Boolean(opts && opts.once) }});
            map.set(type, list);
        }},
        removeEventListener(type, fn) {{
            const list = map.get(type) || [];
            map.set(type, list.filter(item => item.fn !== fn));
        }},
        dispatchEvent(type) {{
            const list = (map.get(type) || []).slice();
            for (const item of list) {{
                if (item.once) this.removeEventListener(type, item.fn);
                item.fn({{ type }});
            }}
        }},
        listenerCount(type) {{
            return (map.get(type) || []).length;
        }},
    }};
}}

function createEnv(opts = {{}}) {{
    const armedTimers = [];
    const clearedTimers = [];
    let nextTimerId = 1;
    const replacedUrls = [];
    const deletedCaches = [];
    const sentMessages = [];
    const events = [];
    let dbReloadCalls = 0;

    const swTarget = createEventTarget();
    const initialCtrl = {{
        postMessage(msg) {{ sentMessages.push({{ target: 'controller', msg }}); }},
    }};
    const swObj = {{
        controller: opts.initialController === null ? null : initialCtrl,
        addEventListener: swTarget.addEventListener.bind(swTarget),
        removeEventListener: swTarget.removeEventListener.bind(swTarget),
        dispatchControllerChange(newCtrl) {{
            if (newCtrl !== undefined) swObj.controller = newCtrl;
            events.push('controllerchange');
            swTarget.dispatchEvent('controllerchange');
        }},
        listenerCount: swTarget.listenerCount.bind(swTarget),
        getRegistration: async () => opts.registration || null,
    }};

    const elements = {{
        'btn-modal-update': {{
            disabled: false,
            style: {{}},
            classList: {{
                add() {{}},
                remove() {{}},
            }},
        }},
        'text-modal-update': {{ textContent: 'Update Site' }},
    }};

    const sandbox = {{
        URL,
        console: {{ warn() {{}}, error() {{}}, log() {{}} }},
        document: {{
            getElementById(id) {{ return elements[id] || null; }},
        }},
        navigator: {{
            onLine: true,
            serviceWorker: swObj,
        }},
        window: {{
            location: {{
                href: 'https://music.hausemaster.tech/',
                origin: 'https://music.hausemaster.tech',
                pathname: '/',
                replace(u) {{
                    events.push('replace');
                    replacedUrls.push(u);
                }},
            }},
            caches: {{
                async keys() {{
                    events.push('caches.keys');
                    if (opts.onCachesKeys) await opts.onCachesKeys(swObj, events);
                    return ['yt-player-cache-v140', 'yt-player-cache-v153', 'yt-player-cache-main-abc', 'yt-player-shell-v1', 'yt-player-media'];
                }},
                async delete(name) {{
                    deletedCaches.push(name);
                    return true;
                }},
            }},
        }},
        caches: null,
        setTimeout(fn, ms) {{
            const id = nextTimerId++;
            armedTimers.push({{ id, ms, fn }});
            return id;
        }},
        clearTimeout(id) {{
            clearedTimers.push(id);
        }},
        flushLastPlayedState() {{ events.push('flush'); }},
        reloadPlaylistDatabases() {{
            dbReloadCalls++;
            return Promise.resolve();
        }},
        setDownloadButtonState() {{}},
    }};
    sandbox.caches = sandbox.window.caches;

    vm.createContext(sandbox);
    vm.runInContext({json.dumps(block)}, sandbox);
    return {{
        sandbox,
        swObj,
        armedTimers,
        clearedTimers,
        replacedUrls,
        deletedCaches,
        sentMessages,
        events,
        getDbReloadCalls: () => dbReloadCalls,
    }};
}}

function makeWorker(initialState, label, sentMessages) {{
    const tgt = createEventTarget();
    const w = {{
        state: initialState,
        addEventListener: tgt.addEventListener.bind(tgt),
        removeEventListener: tgt.removeEventListener.bind(tgt),
        postMessage(msg) {{
            sentMessages.push({{ target: label, msg }});
        }},
        setState(s) {{
            w.state = s;
            tgt.dispatchEvent('statechange');
        }},
    }};
    return w;
}}

(async () => {{
    {scenario_js}
}})().catch((err) => {{
    console.error(err);
    process.exit(1);
}});
"""
    res = subprocess.run(
        ["node", "-e", harness],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if res.returncode != 0:
        raise AssertionError(f"Node scenario failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
    return json.loads(res.stdout.strip())


class TestUpdateSiteSpeed(unittest.TestCase):
    def test_no_update_reloads_immediately_without_timers_or_db_teardown(self):
        out = run_node_scenario("""
            const reg = {
                waiting: null,
                installing: null,
                updated: 0,
                async update() { reg.updated++; },
            };
            const env = createEnv({ registration: reg });
            await env.sandbox.window.updateSiteApp();
            console.log(JSON.stringify({
                updated: reg.updated,
                armedMs: env.armedTimers.map(t => t.ms),
                replaced: env.replacedUrls.length,
                replaceUrl: env.replacedUrls[0] || '',
                dbReloadCalls: env.getDbReloadCalls(),
                deletedCaches: env.deletedCaches,
            }));
        """)
        self.assertEqual(out["updated"], 1)
        self.assertNotIn(1500, out["armedMs"])
        self.assertNotIn(2000, out["armedMs"])
        self.assertEqual(out["replaced"], 1)
        self.assertIn("?v=", out["replaceUrl"])
        self.assertEqual(out["dbReloadCalls"], 0)
        self.assertEqual(out["deletedCaches"], ["yt-player-cache-v140"])

    def test_fast_skip_waiting_race_during_cache_purge_reloads_without_2s_wait(self):
        out = run_node_scenario("""
            const sentMessages = [];
            const newWorker = makeWorker('installed', 'installing', sentMessages);
            const reg = {
                waiting: null,
                installing: newWorker,
                async update() {},
            };
            const env = createEnv({
                registration: reg,
                onCachesKeys: async (swObj) => {
                    swObj.dispatchControllerChange(newWorker);
                },
            });
            env.sentMessages.push = Array.prototype.push.bind(env.sentMessages);
            await env.sandbox.window.updateSiteApp();
            console.log(JSON.stringify({
                armedMs: env.armedTimers.map(t => t.ms),
                replaced: env.replacedUrls.length,
                events: env.events,
                skipSent: sentMessages.some(m => m.target === 'installing' && m.msg.type === 'SKIP_WAITING'),
            }));
        """)
        self.assertTrue(out["skipSent"])
        self.assertNotIn(3500, out["armedMs"])
        self.assertNotIn(2000, out["armedMs"])
        self.assertEqual(out["replaced"], 1)
        self.assertLess(out["events"].index("controllerchange"), out["events"].index("replace"))

    def test_delayed_controllerchange_after_cache_purge_reloads_and_clears_timer(self):
        out = run_node_scenario("""
            const sentMessages = [];
            const newWorker = makeWorker('installing', 'installing', sentMessages);
            const reg = {
                waiting: null,
                installing: newWorker,
                async update() {},
            };
            const env = createEnv({ registration: reg });
            const p = env.sandbox.window.updateSiteApp();
            await new Promise(r => setImmediate(r));
            await new Promise(r => setImmediate(r));
            newWorker.setState('installed');
            await p;
            const beforeCtrl = env.replacedUrls.length;
            const fallbackTimer = env.armedTimers.find(t => t.ms === 2000);
            env.swObj.dispatchControllerChange(newWorker);
            console.log(JSON.stringify({
                beforeCtrl,
                afterCtrl: env.replacedUrls.length,
                hadFallback: Boolean(fallbackTimer),
                clearedFallback: fallbackTimer ? env.clearedTimers.includes(fallbackTimer.id) : false,
                skipSent: sentMessages.some(m => m.target === 'installing' && m.msg.type === 'SKIP_WAITING'),
            }));
        """)
        self.assertTrue(out["skipSent"])
        self.assertEqual(out["beforeCtrl"], 0)
        self.assertEqual(out["afterCtrl"], 1)
        self.assertTrue(out["hadFallback"])
        self.assertTrue(out["clearedFallback"])

    def test_redundant_installing_worker_skips_skip_waiting_and_reloads_immediately(self):
        out = run_node_scenario("""
            const sentMessages = [];
            const badWorker = makeWorker('installing', 'installing', sentMessages);
            const reg = {
                waiting: null,
                installing: badWorker,
                async update() {},
            };
            const env = createEnv({ registration: reg });
            const p = env.sandbox.window.updateSiteApp();
            await new Promise(r => setImmediate(r));
            await new Promise(r => setImmediate(r));
            badWorker.setState('redundant');
            await p;
            console.log(JSON.stringify({
                armedMs: env.armedTimers.map(t => t.ms),
                replaced: env.replacedUrls.length,
                skipSent: sentMessages.some(m => m.msg.type === 'SKIP_WAITING'),
            }));
        """)
        self.assertFalse(out["skipSent"])
        self.assertNotIn(2000, out["armedMs"])
        self.assertEqual(out["replaced"], 1)

    def test_waiting_worker_race_during_cache_purge_reloads_immediately(self):
        out = run_node_scenario("""
            const waitingWorker = makeWorker('installed', 'waiting', []);
            const origPost = waitingWorker.postMessage;
            let skipSent = false;
            const reg = {
                waiting: waitingWorker,
                installing: null,
                async update() {},
            };
            let envRef = null;
            waitingWorker.postMessage = (msg) => {
                if (msg && msg.type === 'SKIP_WAITING') {
                    skipSent = true;
                    envRef.swObj.dispatchControllerChange(waitingWorker);
                }
                origPost(msg);
            };
            const env = createEnv({ registration: reg });
            envRef = env;
            await env.sandbox.window.updateSiteApp();
            console.log(JSON.stringify({
                skipSent,
                armedMs: env.armedTimers.map(t => t.ms),
                replaced: env.replacedUrls.length,
            }));
        """)
        self.assertTrue(out["skipSent"])
        self.assertNotIn(2000, out["armedMs"])
        self.assertEqual(out["replaced"], 1)


if __name__ == "__main__":
    unittest.main()
