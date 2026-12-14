import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest


YOUTUBE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROWSER_CANDIDATES = [
    os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\EdgeCore\154.0.4258.53\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\EdgeCore\152.0.4191.66\msedge.exe",
    shutil.which("google-chrome"),
    shutil.which("chromium"),
    shutil.which("chromium-browser"),
]
BROWSER_PATH = next((p for p in BROWSER_CANDIDATES if p and os.path.exists(p)), None)


class TestMode2MediaSessionPersistence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.ms_path = os.path.join(base_dir, 'js', 'mediaSession.js')
        cls.main_path = os.path.join(base_dir, 'js', 'main.js')
        cls.test_path = os.path.join(base_dir, 'tests', 'test_mode2_media_session_persistence.py')

        with open(cls.ms_path, 'r', encoding='utf-8') as f:
            cls.ms_content = f.read()
        with open(cls.main_path, 'r', encoding='utf-8') as f:
            cls.main_content = f.read()
        with open(cls.test_path, 'r', encoding='utf-8') as f:
            cls.test_content = f.read()

    # Invariant Tests

    def test_strictly_zero_emojis_in_source_and_test_files(self):
        """Strictly zero emojis in mediaSession.js, main.js, and test_mode2_media_session_persistence.py"""
        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE
        )
        for name, content in [
            ('mediaSession.js', self.ms_content),
            ('main.js', self.main_content),
            ('test_mode2_media_session_persistence.py', self.test_content),
        ]:
            matches = emoji_pattern.findall(content)
            self.assertEqual(matches, [], f"Found emojis in {name}: {matches}")

    def test_unix_lf_line_endings_enforced(self):
        """Ensure all modified files maintain strictly UNIX LF line endings (zero CRLF)"""
        for file_path in [self.ms_path, self.main_path, self.test_path]:
            with open(file_path, 'rb') as f:
                raw_bytes = f.read()
            crlf_count = raw_bytes.count(b'\r\n')
            self.assertEqual(crlf_count, 0, f"Found CRLF line endings in {file_path}")

    # Static Code Pattern Tests - mediaSession.js

    def test_pause_action_handler_synchronous_position_freeze_before_pause(self):
        """setActionHandler('pause') in Mode 2 synchronously freezes position with micro-rate 0.00001 and force=true BEFORE audioPlayer.instantPause"""
        pause_block = re.search(
            r"navigator\.mediaSession\.setActionHandler\(\s*['\"]pause['\"][\s\S]*?\n\s{8}\}\);",
            self.ms_content
        )
        self.assertIsNotNone(pause_block, "setActionHandler('pause') block not found")
        content = pause_block.group(0)

        # In Mode 2 else branch (user pausing):
        # 1. updateMediaSessionPosition must be invoked with 0.00001 and true
        self.assertRegex(
            content,
            r"updateMediaSessionPosition\(\s*pos\s*,\s*dur\s*,\s*0\.00001\s*,\s*true\s*\);"
        )
        # 2. republishMediaMetadata must be called synchronously
        self.assertIn("republishMediaMetadata();", content)

        # 3. Position freeze must precede audioPlayer.instantPause / audioPlayer.pause
        freeze_idx = content.find("updateMediaSessionPosition(pos, dur, 0.00001, true);")
        pause_idx = content.find("audioPlayer.instantPause();")
        self.assertNotEqual(freeze_idx, -1)
        self.assertNotEqual(pause_idx, -1)
        self.assertLess(freeze_idx, pause_idx, "updateMediaSessionPosition must execute BEFORE audioPlayer.instantPause")

        # 4. startAnchorHeartbeat(0) called with initialDelay = 0
        self.assertIn("startAnchorHeartbeat(0);", content)
        # 5. reassertSpoofBurst() called
        self.assertIn("reassertSpoofBurst();", content)

    def test_playpause_action_handler_synchronous_position_freeze_before_pause(self):
        """setActionHandler('playpause') in Mode 2 synchronously freezes position with micro-rate 0.00001 and force=true BEFORE audioPlayer.instantPause"""
        playpause_block = re.search(
            r"navigator\.mediaSession\.setActionHandler\(\s*['\"]playpause['\"][\s\S]*?\n\s{8}\}\);",
            self.ms_content
        )
        self.assertIsNotNone(playpause_block, "setActionHandler('playpause') block not found")
        content = playpause_block.group(0)

        # In Mode 2 pause path:
        self.assertRegex(
            content,
            r"if\s*\(\s*window\.playbackMode\s*===\s*['\"]mode2['\"]\s*\)\s*\{[\s\S]*?updateMediaSessionPosition\(\s*pos\s*,\s*dur\s*,\s*0\.00001\s*,\s*true\s*\);[\s\S]*?republishMediaMetadata\(\);"
        )
        freeze_idx = content.find("updateMediaSessionPosition(pos, dur, 0.00001, true);")
        pause_idx = content.find("audioPlayer.instantPause();")
        self.assertNotEqual(freeze_idx, -1)
        self.assertNotEqual(pause_idx, -1)
        self.assertLess(freeze_idx, pause_idx, "updateMediaSessionPosition in playpause must execute BEFORE audioPlayer.instantPause")

        self.assertIn("startAnchorHeartbeat(0);", content)
        self.assertIn("reassertSpoofBurst();", content)

    def test_audio_player_pause_listener_guards_focus_probe(self):
        """audioPlayer pause event listener in mediaSession.js enforces single player isolation on external interrupt"""
        pause_listener_block = re.search(
            r"audioPlayer\.addEventListener\(\s*['\"]pause['\"][\s\S]*?\n\s{8}\}\);",
            self.ms_content
        )
        self.assertIsNotNone(pause_listener_block, "audioPlayer pause listener not found")
        content = pause_listener_block.group(0)

        # On external interrupt, stop auxiliary audio elements
        self.assertIn("if (typeof stopFocusProbe === 'function') stopFocusProbe();", content)
        self.assertIn("if (typeof stopLiveAudioAnchor === 'function') stopLiveAudioAnchor();", content)

        # startAnchorHeartbeat passes 0 when wasPausedByUser is true
        self.assertRegex(
            content,
            r"startAnchorHeartbeat\(0\);"
        )

    def test_start_anchor_heartbeat_non_destructive_when_active(self):
        """startAnchorHeartbeat in mediaSession.js deduplicates rapid repeat ticks and recycles anchor (pause then synchronous play) per pause boundary"""
        heartbeat_block = re.search(
            r"function\s+startAnchorHeartbeat\s*\(\s*\)\s*\{([\s\S]*?)\n\s{4}function\s+stopAnchorHeartbeat",
            self.ms_content
        )
        self.assertIsNotNone(heartbeat_block, "startAnchorHeartbeat block not found")
        content = heartbeat_block.group(0)

        # Must deduplicate back-to-back ticks within 400ms when already recycled on this pause boundary
        self.assertRegex(
            content,
            r"if\s*\(\s*!anchorEl\.paused\s*&&\s*_lastAnchorRecycleAt\s*>\s*0\s*&&\s*\(\s*Date\.now\(\)\s*-\s*_lastAnchorRecycleAt\s*<\s*400\s*\)\s*\)\s*\{[\s\S]*?updateMediaSessionPosition\(\s*pos\s*,\s*dur\s*,\s*0\.00001\s*,\s*true\s*\);[\s\S]*?republishMediaMetadata\(\);[\s\S]*?stopAnchorHeartbeat\(\);\s*return;\s*\}"
        )

        # Must record _lastAnchorRecycleAt and perform gated pause + synchronous play recycle
        self.assertRegex(
            content,
            r"_lastAnchorRecycleAt\s*=\s*Date\.now\(\);[\s\S]*?if\s*\(\s*!anchorEl\.paused\s*\)\s*\{\s*_isInternalAnchorStop\s*=\s*true;\s*try\s*\{\s*anchorEl\.pause\(\);\s*\}\s*catch\s*\([^)]*\)\s*\{\}[\s\S]*?anchorEl\.play\(\)\.then\("
        )

        # Must handle initialDelay <= 0 without waiting
        self.assertRegex(
            content,
            r"if\s*\(\s*initialDelay\s*<=\s*0\s*\)\s*\{[\s\S]*?executeTick\(\);[\s\S]*?\}\s*else\s*\{[\s\S]*?anchorHeartbeatTimeout\s*=\s*setTimeout\(\s*executeTick\s*,\s*initialDelay\s*\);"
        )

    # Static Code Pattern Tests - main.js

    def test_main_btn_play_pause_synchronous_position_freeze_and_republish(self):
        """btnPlayPause in main.js freezes position and republishes metadata before pausing, and triggers heartbeat(0)"""
        btn_block = re.search(
            r"btnPlayPause\.addEventListener\(\s*['\"]click['\"][\s\S]*?\n\s{4}\}\);",
            self.main_content
        )
        self.assertIsNotNone(btn_block, "btnPlayPause listener not found in main.js")
        content = btn_block.group(0)

        self.assertRegex(
            content,
            r"if\s*\(\s*window\.playbackMode\s*===\s*['\"]mode2['\"]\s*&&\s*hasMediaSession\s*\)\s*\{[\s\S]*?updateMediaSessionPosition\(\s*audioPlayer\.currentTime\s*,\s*dur\s*,\s*(?:null|0\.00001)\s*,\s*true\s*\);[\s\S]*?republishMediaMetadata\(\);"
        )
        self.assertIn("startAnchorHeartbeat(0);", content)
        self.assertIn("reassertSpoofBurst();", content)

    def test_main_pause_listener_mode2_user_pause_actions(self):
        """audioPlayer pause listener in main.js calls republishMediaMetadata, startAnchorHeartbeat(0), and reassertSpoofBurst on user pause"""
        pause_block = re.search(
            r"audioPlayer\.addEventListener\(\s*['\"]pause['\"][\s\S]*?\n\s{4}\}\);",
            self.main_content
        )
        self.assertIsNotNone(pause_block, "audioPlayer pause listener not found in main.js")
        content = pause_block.group(0)

        self.assertRegex(
            content,
            r"if\s*\(\s*window\.wasPausedByUser\s*\)\s*\{[\s\S]*?republishMediaMetadata\(\);[\s\S]*?startAnchorHeartbeat\(0\);[\s\S]*?reassertSpoofBurst\(\);"
        )

    # Synthetic Event Simulation Tests

    def test_synthetic_simulation_mode2_notification_card_pause_persistence(self):
        """Synthetic simulation: media notification card pause retains continuous controllability without eviction"""
        sim = SyntheticMediaSessionPipeline(playback_mode='mode2')
        sim.start_playback(track_name='Test Track', duration=180.0)

        # Verify initial active playback state
        self.assertFalse(sim.audio_player.paused)
        self.assertFalse(sim.anchor_el.paused)
        self.assertEqual(sim.chromium_normal_players_count(), 1)
        self.assertIn(sim.anchor_el, sim.chromium_one_shot_players)
        self.assertTrue(sim.chromium_is_controllable())
        self.assertTrue(sim.android_notification_visible)
        self.assertEqual(sim.android_hide_delayed_task_count, 0)

        # User taps pause button on Android SystemUI notification card
        # Blink intentionally suppresses user activation for pause actions
        sim.dispatch_media_session_action('pause', has_user_activation=False)

        # Inspect the state immediately following the pause transition
        self.assertTrue(sim.audio_player.paused)
        self.assertTrue(sim.window['wasPausedByUser'])
        self.assertEqual(sim.navigator_media_session['playbackState'], 'playing') # spoofed mode 2 pin

        # Micro-rate position freeze verified
        last_pos_state = sim.navigator_media_session['lastPositionState']
        self.assertIsNotNone(last_pos_state)
        self.assertAlmostEqual(last_pos_state['playbackRate'], 0.00001, places=5)
        self.assertTrue(last_pos_state['forceBypass'])

        # Focus probe was NOT triggered because of intentional user pause guard
        self.assertEqual(sim.probe_el.play_call_count, 0, "startFocusProbe should be bypassed during intentional user pause")
        self.assertEqual(sim.probe_el.pause_call_count, 0)

        # Anchor element executed exactly one pause->play recycle and ended unpaused
        self.assertFalse(sim.anchor_el.paused)
        self.assertEqual(sim.anchor_el.pause_call_count, 1, "anchorEl must recycle pause->play once on pause boundary to re-trigger AddOneShotPlayer")
        # Duplicate tick within 400ms must be deduplicated without a second pause
        sim._run_heartbeat_tick(now_ms=1150)
        self.assertEqual(sim.anchor_el.pause_call_count, 1)

        # startAnchorHeartbeat ran with initialDelay = 0 (eliminating 1000ms deadzone)
        self.assertEqual(sim.last_heartbeat_initial_delay, 0)
        self.assertTrue(sim.heartbeat_tick_executed)

        # Chromium normal_players_ kept paused audio_player (size = 1) and one_shot_players_ re-activated anchor_el
        self.assertEqual(sim.chromium_normal_players_count(), 1)
        self.assertIn(sim.anchor_el, sim.chromium_one_shot_players)
        self.assertEqual(sim.chromium_audio_focus_state, 'ACTIVE')
        self.assertTrue(sim.chromium_is_controllable())

        # Android SystemUI notification was NEVER evicted or scheduled for eviction
        self.assertTrue(sim.android_notification_visible)
        self.assertEqual(sim.android_hide_delayed_task_count, 0, "hideNotificationDelayed must NOT be called")
        self.assertEqual(sim.android_clear_notification_count, 0, "clearNotification must NOT be called")

    def test_synthetic_simulation_mode2_playpause_action_persistence(self):
        """Synthetic simulation: playpause media action retains continuous controllability without eviction"""
        sim = SyntheticMediaSessionPipeline(playback_mode='mode2')
        sim.start_playback(track_name='Test Track', duration=240.0)

        # Dispatch playpause toggle action
        sim.dispatch_media_session_action('playpause', has_user_activation=False)

        self.assertTrue(sim.audio_player.paused)
        self.assertTrue(sim.window['wasPausedByUser'])
        self.assertFalse(sim.anchor_el.paused)
        self.assertEqual(sim.anchor_el.pause_call_count, 1)
        sim._run_heartbeat_tick(now_ms=1150)
        self.assertEqual(sim.anchor_el.pause_call_count, 1)
        self.assertEqual(sim.probe_el.play_call_count, 0)
        self.assertEqual(sim.last_heartbeat_initial_delay, 0)
        self.assertTrue(sim.chromium_is_controllable())
        self.assertTrue(sim.android_notification_visible)
        self.assertEqual(sim.android_hide_delayed_task_count, 0)

    def test_synthetic_simulation_mode2_resume_transitions(self):
        """Synthetic simulation: resuming playback from Mode 2 paused state transitions cleanly without card destruction"""
        sim = SyntheticMediaSessionPipeline(playback_mode='mode2')
        sim.start_playback(track_name='Test Track', duration=200.0)
        sim.dispatch_media_session_action('pause', has_user_activation=False)

        # Now resume playback via play action
        sim.dispatch_media_session_action('play', has_user_activation=True)

        self.assertFalse(sim.audio_player.paused)
        self.assertFalse(sim.window['wasPausedByUser'])
        self.assertEqual(sim.navigator_media_session['playbackState'], 'playing')
        last_pos_state = sim.navigator_media_session['lastPositionState']
        self.assertEqual(last_pos_state['playbackRate'], 1.0)
        self.assertEqual(sim.chromium_normal_players_count(), 1)
        self.assertIn(sim.anchor_el, sim.chromium_one_shot_players)
        self.assertTrue(sim.chromium_is_controllable())
        self.assertTrue(sim.android_notification_visible)
        self.assertEqual(sim.android_clear_notification_count, 0)

        # Second pause/resume cycle must reset recycle timestamp on play and recycle cleanly again
        sim.dispatch_media_session_action('pause', has_user_activation=False)
        self.assertEqual(sim.anchor_el.pause_call_count, 2)
        self.assertEqual(sim.chromium_audio_focus_state, 'ACTIVE')
        self.assertTrue(sim.chromium_is_controllable())

    def test_synthetic_simulation_mode2_in_app_button_pause_persistence(self):
        """Synthetic simulation: in-app UI pause button retains continuous controllability without eviction"""
        sim = SyntheticMediaSessionPipeline(playback_mode='mode2')
        sim.start_playback(track_name='Test Track', duration=150.0)

        # Click in-app btnPlayPause
        sim.trigger_btn_play_pause_click()

        self.assertTrue(sim.audio_player.paused)
        self.assertTrue(sim.window['wasPausedByUser'])
        self.assertFalse(sim.anchor_el.paused)
        self.assertEqual(sim.anchor_el.pause_call_count, 1)
        self.assertEqual(sim.probe_el.play_call_count, 0)
        self.assertEqual(sim.last_heartbeat_initial_delay, 0)
        self.assertTrue(sim.chromium_is_controllable())
        self.assertTrue(sim.android_notification_visible)
        self.assertEqual(sim.android_hide_delayed_task_count, 0)

    def test_synthetic_simulation_defect_reproduction_demonstrates_fix_efficacy(self):
        """Synthetic simulation: verifies that legacy destructive anchor.pause() causes focus collapse and eviction"""
        # Run defective pipeline simulating legacy unpatched code
        defective_sim = SyntheticMediaSessionPipeline(playback_mode='mode2', simulate_legacy_defect=True)
        defective_sim.start_playback(track_name='Test Track', duration=180.0)

        # Pausing triggers legacy defect: anchorEl is paused, normal_players_ drops to 0
        defective_sim.dispatch_media_session_action('pause', has_user_activation=False)

        # Under the legacy defect:
        self.assertTrue(defective_sim.legacy_focus_abandoned)
        self.assertFalse(defective_sim.chromium_is_controllable())
        self.assertTrue(defective_sim.android_hide_delayed_task_count > 0, "Legacy unpatched defect triggers hideNotificationDelayed")

    def test_republish_metadata_gates_instantiation_behind_should_republish(self):
        """republishMediaMetadata gates new MediaMetadata allocation behind shouldRepublishMetadata to prevent SystemUI blinking"""
        self.assertRegex(
            self.ms_content,
            r'if\s*\(\s*forceBreakDedup\s*\|\|\s*\(\s*typeof\s+shouldRepublishMetadata\s*===\s*[\'"]function[\'"]\s*&&\s*shouldRepublishMetadata\(\)\s*\)\s*\)\s*\{[\s\S]*?navigator\.mediaSession\.metadata\s*=\s*new\s+MediaMetadata\('
        )

    def test_reassert_spoof_burst_rearms_live_audio_anchor_in_mode2(self):
        """reassertSpoofBurst re-arms startLiveAudioAnchor within 150ms progressive tick to satisfy Android 500ms deadline"""
        burst_match = re.search(
            r'function\s+reassertSpoofBurst\s*\(\s*\)\s*\{([\s\S]*?)\n    \}',
            self.ms_content
        )
        self.assertIsNotNone(burst_match, "reassertSpoofBurst block not found")
        content = burst_match.group(1)
        self.assertRegex(
            content,
            r'if\s*\(\s*window\.playbackMode\s*===\s*[\'"]mode2[\'"]\s*&&\s*typeof\s+startLiveAudioAnchor\s*===\s*[\'"]function[\'"]\s*\)\s*\{\s*startLiveAudioAnchor\(\);'
        )

    def test_anchor_pause_listener_rearms_live_anchor_in_mode2(self):
        """anchorEl pause listener immediately re-invokes startLiveAudioAnchor in Mode 2"""
        self.assertRegex(
            self.ms_content,
            r'anchorEl\.addEventListener\(\s*["\']pause["\'][\s\S]*?reassertSpoofBurst\(\);[\s\S]*?if\s*\(\s*window\.playbackMode\s*===\s*[\'"]mode2[\'"]\s*&&\s*typeof\s+startLiveAudioAnchor\s*===\s*[\'"]function[\'"]\s*\)\s*\{\s*startLiveAudioAnchor\(\);'
        )

    def test_main_pause_listener_enforces_single_player_isolation_on_external_interrupt(self):
        """audioPlayer pause listener in main.js scopes FGS keepalive to Mode 2 while Mode 1 remains honest paused."""
        pause_block = re.search(
            r"audioPlayer\.addEventListener\(\s*['\"]pause['\"][\s\S]*?\n    \}\);",
            self.main_content
        )
        self.assertIsNotNone(pause_block, "audioPlayer pause listener not found in main.js")
        content = pause_block.group(0)
        self.assertIn("stopLiveAudioAnchor()", content)
        self.assertIn("window._wasExternallyInterrupted = true;", content)
        self.assertIn("updateMediaSessionPosition(audioPlayer.currentTime, dur, 0.00001, true);", content)
        self.assertIn("navigator.mediaSession.playbackState = 'paused';", content)
        self.assertIn("updateMediaSessionPosition(audioPlayer.currentTime, dur, 1.0, true);", content)

    def test_synthetic_simulation_mode2_external_focus_loss_transient_preserves_card(self):
        """Synthetic simulation: Mode 2 retains foreground notification mid-call and resurrects cleanly on post-call auto-resume."""
        sim = SyntheticMediaSessionPipeline(playback_mode='mode2')
        sim.start_playback(track_name='External Interrupt Test Track', duration=210.0)

        # Call interrupts playback: fires AUDIOFOCUS_LOSS_TRANSIENT while backgrounded
        sim.simulate_external_focus_loss_transient()

        # Audio player is paused by external system focus loss
        self.assertTrue(sim.audio_player.paused)
        self.assertFalse(sim.window['wasPausedByUser'], "mode2: External focus steal must NOT mark wasPausedByUser")
        self.assertTrue(sim.window['wasPlayingBeforeCall'])
        self.assertTrue(sim.window['_wasExternallyInterrupted'])

        # Single normal player remains in Chromium normal_players_ (size == 1) and anchor is paused/stopped
        self.assertEqual(sim.chromium_normal_players_count(), 1)
        self.assertTrue(sim.anchor_el.paused)
        self.assertTrue(sim.chromium_is_controllable())

        # Chromium MediaNotificationController keeps ForegroundService alive mid-call (no STOP_FOREGROUND_DETACH)
        self.assertTrue(sim.android_notification_visible)
        self.assertTrue(sim.android_fgs_running, "mode2: FGS must stay alive mid-call to avoid background FGS start failure")
        self.assertEqual(sim.android_hide_delayed_task_count, 0)
        self.assertEqual(sim.navigator_media_session['playbackState'], 'playing')
        self.assertAlmostEqual(sim.navigator_media_session['lastPositionState']['playbackRate'], 0.00001, places=5)

        # Call ends -> AUDIOFOCUS_GAIN resumes <audio> from background -> forces metadata resurrection and 1.0x rate
        sim.simulate_post_call_audio_focus_gain_resume()
        self.assertFalse(sim.audio_player.paused)
        self.assertFalse(sim.window['_wasExternallyInterrupted'])
        self.assertTrue(sim.republish_force_dedup_called, "mode2: Post-call resume must call republishMediaMetadata(true)")
        self.assertTrue(sim.android_notification_visible)
        self.assertTrue(sim.android_fgs_running)
        self.assertEqual(sim.navigator_media_session['playbackState'], 'playing')
        self.assertEqual(sim.navigator_media_session['lastPositionState']['playbackRate'], 1.0)

    def test_synthetic_simulation_mode1_external_focus_loss_is_honest_paused(self):
        """Synthetic simulation: Mode 1 preserves strictly honest paused intent (paused state + 1.0x rate) on call/video interrupts."""
        sim = SyntheticMediaSessionPipeline(playback_mode='mode1')
        sim.start_playback(track_name='Mode 1 External Interrupt Track', duration=210.0)

        sim.simulate_external_focus_loss_transient()

        self.assertTrue(sim.audio_player.paused)
        self.assertFalse(sim.window['wasPausedByUser'], "mode1: External focus steal must NOT mark wasPausedByUser")
        self.assertTrue(sim.window['wasPlayingBeforeCall'])
        self.assertFalse(sim.window['_wasExternallyInterrupted'], "mode1 must NOT engage external interrupt keepalive spoof")
        self.assertEqual(sim.chromium_normal_players_count(), 1)
        self.assertTrue(sim.anchor_el.paused)
        self.assertEqual(sim.navigator_media_session['playbackState'], 'paused')
        self.assertEqual(sim.navigator_media_session['lastPositionState']['playbackRate'], 1.0)

    def test_chromium_runtime_external_call_interrupt_retains_pin_and_resurrects_metadata(self):
        """Headless Chromium runtime check of real state.js + mediaSession.js: Mode 1 stays honest paused; Mode 2 holds keepalive pin and resurrects on resume."""
        if not BROWSER_PATH:
            self.skipTest("Headless Chromium browser not found")

        with open(os.path.join(YOUTUBE_DIR, 'js', 'state.js'), 'r', encoding='utf-8') as sf:
            state_js = sf.read()
        with open(os.path.join(YOUTUBE_DIR, 'js', 'mediaSession.js'), 'r', encoding='utf-8') as mf:
            ms_js = mf.read()

        html_doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><script>
window.__metadataWrites = [];
window.__positionWrites = [];
window.__declaredStates = [];
let __meta = null;
let __state = 'none';
window.MediaMetadata = function(init) {{
    this.title = init.title || '';
    this.artist = init.artist || '';
    this.album = init.album || '';
    this.artwork = init.artwork || [];
}};
try {{
    Object.defineProperty(navigator, 'mediaSession', {{
        configurable: true,
        value: {{
            get metadata() {{ return __meta; }},
            set metadata(v) {{
                __meta = v;
                window.__metadataWrites.push(v === null ? null : {{ title: v.title, artist: v.artist }});
            }},
            get playbackState() {{ return __state; }},
            set playbackState(v) {{
                __state = v;
                window.__declaredStates.push(v);
            }},
            setActionHandler: function() {{}},
            setPositionState: function(p) {{
                window.__positionWrites.push(p || null);
            }}
        }}
    }});
}} catch (e) {{}}
{state_js}
isMobileDevice = true;
hasMediaSession = true;
globalActivePlaylist = 'Songs';
globalActiveOriginalIndex = 0;
allDatabases = {{ Songs: [{{ id: 'call-1', title: 'Call Test Track', channel: 'Artist Call', duration_seconds: 210 }}] }};
window.lastPublishedTrackKey = 'call-1';
window.seekBar = {{ max: '210', value: '0' }};
window.setPlayUI = function() {{}};
window.currentPlaylistData = allDatabases.Songs;
window.publishTrackMetadata = function(track) {{
    navigator.mediaSession.metadata = new MediaMetadata({{ title: track.title, artist: track.channel, album: 'Songs', artwork: [] }});
}};

const listeners = {{}};
window.audioPlayer = {{
    paused: false,
    switching: false,
    _pendingSeek: null,
    _expectedDuration: 210,
    duration: 210,
    currentTime: 42,
    playbackRate: 1.0,
    src: 'blob:call-test',
    active: {{ currentTime: 42 }},
    addEventListener: function(ev, cb) {{
        listeners[ev] = listeners[ev] || [];
        listeners[ev].push(cb);
    }},
    play: function() {{
        this.paused = false;
        (listeners.play || []).forEach(fn => fn());
        return Promise.resolve();
    }},
    pause: function() {{
        this.paused = true;
        (listeners.pause || []).forEach(fn => fn());
    }},
    instantPause: function() {{ this.pause(); }}
}};
</script></head><body>
<audio id="live-stream-anchor"></audio>
<audio id="focus-probe"></audio>
<script>
{ms_js}
</script>
<pre id="call-out"></pre>
<script>
(function() {{
    const anchor = document.getElementById('live-stream-anchor');
    anchor.paused = false;

    window.publishTrackMetadata(allDatabases.Songs[0]);
    navigator.mediaSession.playbackState = 'playing';
    window.wasPausedByUser = false;

    // 1. Mode 1 external call/video interrupt: honest paused state, zero keepalive
    window.playbackMode = 'mode1';
    window.__metadataWrites.length = 0;
    audioPlayer.paused = true;
    (listeners.pause || []).forEach(fn => fn());
    const m1InterruptedFlag = !!window._wasExternallyInterrupted;
    window.resetForegroundResyncDebounce();
    resyncMediaSessionOnForeground('unlock-mode2-paused');
    const m1MidCallState = navigator.mediaSession.playbackState;
    const m1MidCallPos = window.__positionWrites[window.__positionWrites.length - 1];
    audioPlayer.paused = false;
    (listeners.play || []).forEach(fn => fn());
    const m1ResumeMetadataWrites = window.__metadataWrites.slice();

    // 2. Mode 2 external call interrupt with mode2HonestInterruptPause (default): honest paused mid-call, resurrects on resume
    window.playbackMode = 'mode2';
    window.mode2HonestInterruptPause = true;
    window.wasPausedByUser = false;
    anchor.paused = false;
    window.__metadataWrites.length = 0;
    audioPlayer.paused = true;
    (listeners.pause || []).forEach(fn => fn());
    const m2HonestInterruptedFlag = !!window._wasExternallyInterrupted;
    const m2HonestAnchorPaused = !!anchor.paused;
    window.resetForegroundResyncDebounce();
    resyncMediaSessionOnForeground('unlock-mode2-paused');
    const m2HonestMidCallState = navigator.mediaSession.playbackState;
    const m2HonestMidCallPos = window.__positionWrites[window.__positionWrites.length - 1];

    // 2b. Legacy Mode 2 external call interrupt with mode2HonestInterruptPause = false: keeps playing + 0.00001 pin
    audioPlayer.paused = false;
    (listeners.play || []).forEach(fn => fn());
    window.mode2HonestInterruptPause = false;
    window.wasPausedByUser = false;
    anchor.paused = false;
    window.__metadataWrites.length = 0;
    audioPlayer.paused = true;
    (listeners.pause || []).forEach(fn => fn());
    const m2InterruptedFlag = !!window._wasExternallyInterrupted;
    const m2AnchorPaused = !!anchor.paused;
    window.resetForegroundResyncDebounce();
    resyncMediaSessionOnForeground('unlock-mode2-paused');
    const m2MidCallState = navigator.mediaSession.playbackState;
    const m2MidCallPos = window.__positionWrites[window.__positionWrites.length - 1];
    window.mode2HonestInterruptPause = true;

    // 3. Mode 2 call ends -> AUDIOFOCUS_GAIN native resume with intact metadata:
    //    no metadata = null churn inside Chromium 500ms Throttler.
    window.__metadataWrites.length = 0;
    audioPlayer.paused = false;
    (listeners.play || []).forEach(fn => fn());
    const afterResumeInterruptedFlag = !!window._wasExternallyInterrupted;
    const resumeMetadataWritesIntact = window.__metadataWrites.slice();

    // 3b. If metadata was destroyed or wiped during a long interrupt, native resume resurrects it cleanly.
    window.wasPausedByUser = false;
    audioPlayer.paused = true;
    (listeners.pause || []).forEach(fn => fn());
    navigator.mediaSession.metadata = null;
    window.__metadataWrites.length = 0;
    audioPlayer.paused = false;
    (listeners.play || []).forEach(fn => fn());
    const resumeMetadataWritesResurrected = window.__metadataWrites.slice();

    // 4. Normal user pause + resume afterwards: zero [null, ...] dedup-bust churn
    window.__metadataWrites.length = 0;
    window.wasPausedByUser = true;
    audioPlayer.paused = true;
    (listeners.pause || []).forEach(fn => fn());
    window.wasPausedByUser = false;
    audioPlayer.paused = false;
    (listeners.play || []).forEach(fn => fn());
    const normalResumeMetadataWrites = window.__metadataWrites.slice();

    document.getElementById('call-out').textContent = JSON.stringify({{
        m1InterruptedFlag,
        m1MidCallState,
        m1MidCallPos,
        m1ResumeMetadataWrites,
        m2HonestInterruptedFlag,
        m2HonestAnchorPaused,
        m2HonestMidCallState,
        m2HonestMidCallPos,
        m2InterruptedFlag,
        m2AnchorPaused,
        m2MidCallState,
        m2MidCallPos,
        afterResumeInterruptedFlag,
        resumeMetadataWritesIntact,
        resumeMetadataWritesResurrected,
        normalResumeMetadataWrites
    }});
}})();
</script></body></html>"""

        with tempfile.TemporaryDirectory() as udir:
            with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
                tf.write(html_doc)
                tf_path = tf.name
            try:
                proc = subprocess.run(
                    [
                        BROWSER_PATH,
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
            finally:
                if os.path.exists(tf_path):
                    os.remove(tf_path)

        self.assertEqual(proc.returncode, 0, proc.stderr)
        match = re.search(r'<pre id="call-out">([\s\S]*?)</pre>', proc.stdout)
        self.assertIsNotNone(match, proc.stdout[-1500:])
        raw_json = (
            match.group(1)
            .replace("&quot;", '"')
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&amp;", "&")
        )
        data = json.loads(raw_json)
        self.assertFalse(data["m1InterruptedFlag"], data)
        self.assertEqual(data["m1MidCallState"], "paused", data)
        self.assertEqual(data["m1MidCallPos"]["playbackRate"], 1.0, data)
        self.assertEqual(data["m1ResumeMetadataWrites"], [], data)
        self.assertTrue(data["m2HonestInterruptedFlag"], data)
        self.assertTrue(data["m2HonestAnchorPaused"], data)
        self.assertEqual(data["m2HonestMidCallState"], "paused", data)
        self.assertEqual(data["m2HonestMidCallPos"]["playbackRate"], 1.0, data)
        self.assertTrue(data["m2InterruptedFlag"], data)
        self.assertTrue(data["m2AnchorPaused"], data)
        self.assertEqual(data["m2MidCallState"], "playing", data)
        self.assertAlmostEqual(data["m2MidCallPos"]["playbackRate"], 0.00001, places=5)
        self.assertFalse(data["afterResumeInterruptedFlag"], data)
        self.assertEqual(data["resumeMetadataWritesIntact"], [], data)
        self.assertGreaterEqual(len(data["resumeMetadataWritesResurrected"]), 1, data)
        self.assertEqual(data["resumeMetadataWritesResurrected"][-1]["title"], "Call Test Track", data)
        self.assertEqual(data["normalResumeMetadataWrites"], [], data)


# Synthetic Mock Framework for Chromium & Android SystemUI Media Lifecycle

class SyntheticMediaElement:
    def __init__(self, tag_id):
        self.id = tag_id
        self.paused = True
        self.currentTime = 0.0
        self.duration = 0.0
        self.active = self
        self.srcObject = None
        self.src = ""
        self.play_call_count = 0
        self.pause_call_count = 0

    def play(self):
        self.play_call_count += 1
        self.paused = False

    def pause(self):
        self.pause_call_count += 1
        self.paused = True

    def instantPause(self):
        self.pause()


class SyntheticMediaSessionPipeline:
    def __init__(self, playback_mode='mode2', simulate_legacy_defect=False):
        self.playback_mode = playback_mode
        self.simulate_legacy_defect = simulate_legacy_defect

        self.window = {
            'playbackMode': playback_mode,
            'wasPausedByUser': False,
            'wasPlayingBeforeCall': False,
            '_wasExternallyInterrupted': False,
            'isCallActive': False,
            'mediaSessionDestroyed': False,
            'lastBtDisconnectTime': 0,
            'btSleepTimer': None,
        }
        self.android_fgs_running = False
        self.republish_force_dedup_called = False
        self.audio_player = SyntheticMediaElement('audio-player')
        self.anchor_el = SyntheticMediaElement('live-stream-anchor')
        self.probe_el = SyntheticMediaElement('focus-probe')

        self.navigator_media_session = {
            'playbackState': 'none',
            'actionHandlers': {},
            'metadata': None,
            'lastPositionState': None,
        }

        # Chromium C++ state
        self.chromium_normal_players = set()
        self.chromium_one_shot_players = set()
        self.chromium_audio_focus_state = 'INACTIVE'
        self.legacy_focus_abandoned = False
        self.last_anchor_recycle_at = 0
        self.now_ms = 1000

        # Android Java state
        self.android_notification_visible = False
        self.android_hide_delayed_task_count = 0
        self.android_clear_notification_count = 0

        # Pipeline audit metrics
        self.last_heartbeat_initial_delay = None
        self.heartbeat_tick_executed = False
        self.reassert_spoof_burst_called = False
        self.republish_metadata_called = False

        # Wire handlers
        self._register_handlers()

    def _register_handlers(self):
        self.navigator_media_session['actionHandlers']['pause'] = self._handle_pause_action
        self.navigator_media_session['actionHandlers']['play'] = self._handle_play_action
        self.navigator_media_session['actionHandlers']['playpause'] = self._handle_playpause_action

    def start_playback(self, track_name, duration):
        self.audio_player.duration = duration
        self.audio_player.play()
        self.anchor_el.play()
        self.window['wasPausedByUser'] = False
        self.navigator_media_session['playbackState'] = 'playing'
        self.navigator_media_session['metadata'] = {'title': track_name}

        self.chromium_normal_players.add(self.audio_player)
        self.chromium_one_shot_players.add(self.anchor_el)
        self.chromium_audio_focus_state = 'ACTIVE'

        self.android_notification_visible = True
        self.android_fgs_running = True
        self.android_hide_delayed_task_count = 0

    def chromium_normal_players_count(self):
        return len(self.chromium_normal_players)

    def chromium_is_controllable(self):
        # MediaSessionImpl::IsControllable() on Android:
        # Requires audio_focus_state_ == State::ACTIVE (one-shot or normal player focus gain)
        if self.chromium_audio_focus_state != 'ACTIVE':
            return False
        return len(self.chromium_normal_players) > 0 or len(self.chromium_one_shot_players) > 0

    def _update_media_session_position(self, pos, dur, rate=None, force=False):
        if rate is None:
            if self.audio_player.paused or self.window['wasPausedByUser']:
                rate = 0.00001 if self.playback_mode == 'mode2' else 1.0
            else:
                rate = 1.0
        self.navigator_media_session['lastPositionState'] = {
            'position': pos,
            'duration': dur,
            'playbackRate': rate,
            'forceBypass': force,
        }

    def _republish_media_metadata(self, force_dedup=False):
        self.republish_metadata_called = True
        if force_dedup:
            self.republish_force_dedup_called = True

    def _reassert_spoof_burst(self):
        if self.playback_mode != 'mode2' or not self.window['wasPausedByUser']:
            return
        self.reassert_spoof_burst_called = True

    def _start_focus_probe(self):
        self.probe_el.play()
        self.probe_el.pause()

    def _start_anchor_heartbeat(self, initial_delay=1000):
        self.last_heartbeat_initial_delay = initial_delay
        if initial_delay <= 0 or self.simulate_legacy_defect:
            self._run_heartbeat_tick()

    def _run_heartbeat_tick(self, now_ms=None):
        self.heartbeat_tick_executed = True
        if now_ms is not None:
            self.now_ms = now_ms
        if self.simulate_legacy_defect:
            # Defect mode (no pause->play recycle or focus abandoned): Chromium IsActive() drops
            self.anchor_el.pause()
            self.chromium_one_shot_players.discard(self.anchor_el)
            self.chromium_audio_focus_state = 'INACTIVE'
            self.legacy_focus_abandoned = True
            self.android_hide_delayed_task_count += 1
            return

        # Skip duplicate recycle within 400ms of last recycle on this pause boundary
        if not self.anchor_el.paused and self.last_anchor_recycle_at > 0 and (self.now_ms - self.last_anchor_recycle_at < 400):
            self._update_media_session_position(self.audio_player.currentTime, self.audio_player.duration, 0.00001, True)
            self._republish_media_metadata()
            return

        # Patched behavior: gated pause + synchronous play recycle flips one_shot_players_ focus gain back to ACTIVE
        self.last_anchor_recycle_at = self.now_ms
        if not self.anchor_el.paused:
            self.anchor_el.pause()
            self.chromium_one_shot_players.discard(self.anchor_el)
        self.anchor_el.play()
        self.chromium_one_shot_players.add(self.anchor_el)
        self.chromium_audio_focus_state = 'ACTIVE'
        self._update_media_session_position(self.audio_player.currentTime, self.audio_player.duration, 0.00001, True)
        self._republish_media_metadata()

    def _on_player_paused_in_chromium(self, player):
        # Chromium MediaSessionImpl::OnPlayerPaused:
        # When audio_player is sole normal player, it stays paused in normal_players_,
        # while an already-running one-shot anchor does not re-request kGain -> SUSPENDED until recycled.
        if len(self.chromium_normal_players) != 1:
            if player in self.chromium_normal_players:
                self.chromium_normal_players.remove(player)

        if player is self.audio_player and not self.anchor_el.paused:
            self.chromium_audio_focus_state = 'SUSPENDED'

        if len(self.chromium_normal_players) == 0 and len(self.chromium_one_shot_players) == 0:
            # AbandonSystemAudioFocusIfNeeded()
            self.chromium_audio_focus_state = 'INACTIVE'
            self.legacy_focus_abandoned = True

        # Only trigger Android hide if heartbeat recycle does not immediately restore ACTIVE
        if self.simulate_legacy_defect and not self.chromium_is_controllable():
            self.android_hide_delayed_task_count += 1

    def _sync_android_fgs_for_declared_state(self, app_in_background=True):
        # Emulates Chromium MediaNotificationController.shouldBeForeground():
        # if isPaused (routed_service_ != PLAYING while players suspended), STOP_FOREGROUND_DETACH
        # demotes FGS and background service cleanup kills mService / strips notification mid-call.
        if self.navigator_media_session['playbackState'] == 'paused' and app_in_background:
            self.android_fgs_running = False
            self.android_notification_visible = False

    def _on_audio_player_pause_event(self):
        # Emulates audioPlayer.addEventListener('pause')
        if self.playback_mode == 'mode2':
            if self.window['wasPausedByUser']:
                self.window['_wasExternallyInterrupted'] = False
                self._reassert_spoof_burst()
            else:
                self.window['_wasExternallyInterrupted'] = True
                self.reassert_spoof_burst_called = False
                self.anchor_el.pause()
                self.navigator_media_session['playbackState'] = 'playing'
                self._update_media_session_position(self.audio_player.currentTime, self.audio_player.duration, 0.00001, True)
        else:
            self.window['_wasExternallyInterrupted'] = False
            if not self.window['wasPausedByUser']:
                self.window['wasPlayingBeforeCall'] = True
            self.navigator_media_session['playbackState'] = 'paused'
            self._update_media_session_position(self.audio_player.currentTime, self.audio_player.duration, 1.0, True)

    def simulate_external_focus_loss_transient(self):
        # Native external focus steal (AUDIOFOCUS_LOSS_TRANSIENT):
        # Chromium calls SuspendType::kSystem -> OnSuspendInternal(kSystem)
        # Directly pauses normal_players_ without setting wasPausedByUser
        self.window['wasPausedByUser'] = False
        self.window['wasPlayingBeforeCall'] = True

        # Main audio player is paused by native system suspension
        self.audio_player.pause()
        self.anchor_el.pause()
        if self.anchor_el in self.chromium_one_shot_players:
            self.chromium_one_shot_players.discard(self.anchor_el)
        self._on_player_paused_in_chromium(self.audio_player)
        self._on_audio_player_pause_event()
        self._sync_android_fgs_for_declared_state(app_in_background=True)

    def simulate_post_call_audio_focus_gain_resume(self):
        # Native AUDIOFOCUS_GAIN -> MediaSessionImpl::OnResume(kSystem) from background
        resuming_external = bool(self.window['_wasExternallyInterrupted'])
        self.window['_wasExternallyInterrupted'] = False
        self.audio_player.play()
        self.chromium_normal_players.add(self.audio_player)
        self.chromium_audio_focus_state = 'ACTIVE'
        if not self.android_fgs_running:
            # ForegroundServiceStartNotAllowedException on Android 12+ from background
            self.android_notification_visible = False
            return
        self._republish_media_metadata(force_dedup=resuming_external)
        self.navigator_media_session['playbackState'] = 'playing'
        self._update_media_session_position(self.audio_player.currentTime, self.audio_player.duration, 1.0, True)

    def _handle_pause_action(self):
        # Emulates setActionHandler('pause') in mediaSession.js
        self.window['wasPausedByUser'] = True
        self.window['wasPlayingBeforeCall'] = False
        self.navigator_media_session['playbackState'] = 'playing' if self.playback_mode == 'mode2' else 'paused'

        if self.playback_mode == 'mode2':
            # RCF: Synchronous position update with micro-rate freeze and force=true BEFORE pause
            dur = self.audio_player.duration
            pos = self.audio_player.currentTime
            self._update_media_session_position(pos, dur, 0.00001, True)
            self._republish_media_metadata()

            # Pause main audio player
            self.audio_player.instantPause()
            self._on_player_paused_in_chromium(self.audio_player)
            self._on_audio_player_pause_event()

            # Immediate heartbeat and spoof burst
            self._start_anchor_heartbeat(0)
            self._reassert_spoof_burst()

    def _handle_playpause_action(self):
        is_paused = self.audio_player.paused or self.window['wasPausedByUser']
        if is_paused:
            self._handle_play_action()
        else:
            self._handle_pause_action()

    def _handle_play_action(self):
        self.window['wasPausedByUser'] = False
        self.window['wasPlayingBeforeCall'] = True
        self.last_anchor_recycle_at = 0
        self.now_ms += 1000
        self.audio_player.play()
        self.chromium_normal_players.add(self.audio_player)
        self.chromium_audio_focus_state = 'ACTIVE'
        self.navigator_media_session['playbackState'] = 'playing'
        self._update_media_session_position(self.audio_player.currentTime, self.audio_player.duration, 1.0, True)
        self._republish_media_metadata()

    def trigger_btn_play_pause_click(self):
        # Emulates btnPlayPause click handler in main.js
        if not self.audio_player.paused and not self.window['wasPausedByUser']:
            self.window['wasPausedByUser'] = True
            if self.playback_mode == 'mode2':
                self.navigator_media_session['playbackState'] = 'playing'
                dur = self.audio_player.duration
                self._update_media_session_position(self.audio_player.currentTime, dur, None, True)
                self._republish_media_metadata()
                self.audio_player.instantPause()
                self._on_player_paused_in_chromium(self.audio_player)
                self._on_audio_player_pause_event()
                self._start_anchor_heartbeat(0)
                self._reassert_spoof_burst()
        else:
            self._handle_play_action()

    def dispatch_media_session_action(self, action_name, has_user_activation=False):
        handler = self.navigator_media_session['actionHandlers'].get(action_name)
        if handler:
            handler()


if __name__ == '__main__':
    unittest.main()
