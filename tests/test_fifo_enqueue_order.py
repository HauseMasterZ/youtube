import json
import os
import subprocess
import unittest


ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestFifoEnqueueOrder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT_DIR, "js", "playback.js"), "r", encoding="utf-8") as f:
            cls.playback_js = f.read()
        start = cls.playback_js.index("    window.queuePlayNext = function(playlist, originalIndex) {")
        end = cls.playback_js.index("    async function playTrackSelection(", start)
        cls.queue_fn_src = cls.playback_js[start:end]

    def _run_node(self, script_body):
        harness = f"""
const window = {{ enqueuedTrackKeys: new Set() }};
let shuffleMode = 0;
let crossShuffleHistory = [];
let crossShufflePos = -1;
let crossShuffleFrontier = -1;
let playQueue = [];
let queueIndex = -1;
let playQueueFrontier = -1;
let queueBasePlaylist = 'Gym';
let globalActivePlaylist = 'Gym';
const playlistSelect = {{ value: 'Gym' }};
const preloadCalls = [];
function getNextQueuedTrackForPreload() {{
    if (shuffleMode === 1) return crossShuffleHistory[crossShufflePos + 1] || null;
    return playQueue[queueIndex + 1] ?? null;
}}
function reconcileNextTrackPreload(prev, had) {{
    preloadCalls.push({{ prev, next: getNextQueuedTrackForPreload(), had }});
}}
{self.queue_fn_src}
{script_body}
"""
        proc = subprocess.run(
            ["node", "-e", harness],
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        return json.loads(proc.stdout.strip())

    def test_single_playlist_linear_and_shuffle_fifo_order(self):
        out = self._run_node("""
shuffleMode = 2;
playQueue = [0, 1, 2, 3, 4, 5];
queueIndex = 0;
window.queuePlayNext('Gym', 4);
window.queuePlayNext('Gym', 2);
window.queuePlayNext('Gym', 5);
const afterThree = playQueue.slice();
const firstNextAfterSecond = preloadCalls[1].next;
// Unqueue middle enqueued track (2) and enqueue another (3)
const unq = window.queuePlayNext('Gym', 2);
window.queuePlayNext('Gym', 3);
const afterUnqueueAndAppend = playQueue.slice();
// Consume first enqueued track (4), then enqueue 1 behind remaining enqueued tracks (5, 3)
queueIndex = 1;
window.enqueuedTrackKeys.delete('Gym:4');
window.queuePlayNext('Gym', 1);
const afterConsumeAndAppend = playQueue.slice();
console.log(JSON.stringify({ afterThree, firstNextAfterSecond, unq, afterUnqueueAndAppend, afterConsumeAndAppend, keys: Array.from(window.enqueuedTrackKeys) }));
""")
        self.assertEqual(out["afterThree"], [0, 4, 2, 5, 1, 3])
        self.assertEqual(out["firstNextAfterSecond"], 4)
        self.assertEqual(out["unq"], {"unqueued": True})
        self.assertEqual(out["afterUnqueueAndAppend"], [0, 4, 5, 3, 1])
        self.assertEqual(out["afterConsumeAndAppend"], [0, 4, 5, 3, 1])
        self.assertEqual(out["keys"], ["Gym:5", "Gym:3", "Gym:1"])

    def test_single_playlist_mixed_cross_objects_and_not_started_queue(self):
        out = self._run_node("""
shuffleMode = 0;
playQueue = [0, 1, 2];
queueIndex = -1;
window.queuePlayNext('Other', 7);
window.queuePlayNext('Gym', 2);
window.queuePlayNext('Other', 9);
console.log(JSON.stringify({ playQueue, keys: Array.from(window.enqueuedTrackKeys) }));
""")
        self.assertEqual(
            out["playQueue"],
            [{"playlist": "Other", "index": 7}, 2, {"playlist": "Other", "index": 9}, 0, 1],
        )
        self.assertEqual(out["keys"], ["Other:7", "Gym:2", "Other:9"])

    def test_cross_playlist_shuffle_fifo_order_and_unqueue(self):
        out = self._run_node("""
shuffleMode = 1;
crossShuffleHistory = [
    { playlist: 'Gym', index: 0 },
    { playlist: 'Gym', index: 1 },
    { playlist: 'Driving', index: 0 },
    { playlist: 'Driving', index: 1 },
    { playlist: 'Songs', index: 0 }
];
crossShufflePos = 1;
window.queuePlayNext('Songs', 0);
window.queuePlayNext('Driving', 1);
// Re-enqueue already-played track from before crossShufflePos
window.queuePlayNext('Gym', 0);
const afterThree = crossShuffleHistory.slice();
const unqMiddle = window.queuePlayNext('Driving', 1);
window.queuePlayNext('Driving', 0);
const afterUnqueueAndAppend = crossShuffleHistory.slice();
console.log(JSON.stringify({ crossShufflePos, afterThree, unqMiddle, afterUnqueueAndAppend, keys: Array.from(window.enqueuedTrackKeys) }));
""")
        self.assertEqual(out["crossShufflePos"], 0)
        self.assertEqual(
            out["afterThree"],
            [
                {"playlist": "Gym", "index": 1},
                {"playlist": "Songs", "index": 0},
                {"playlist": "Driving", "index": 1},
                {"playlist": "Gym", "index": 0},
                {"playlist": "Driving", "index": 0},
            ],
        )
        self.assertEqual(out["unqMiddle"], {"unqueued": True})
        self.assertEqual(
            out["afterUnqueueAndAppend"],
            [
                {"playlist": "Gym", "index": 1},
                {"playlist": "Songs", "index": 0},
                {"playlist": "Gym", "index": 0},
                {"playlist": "Driving", "index": 0},
            ],
        )
        self.assertEqual(out["keys"], ["Songs:0", "Gym:0", "Driving:0"])


if __name__ == "__main__":
    unittest.main()
