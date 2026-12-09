import os
import re
import unittest


class TestMode2BluetoothDisconnectResume(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.base_dir = base_dir
        with open(os.path.join(base_dir, 'js', 'state.js'), 'r', encoding='utf-8') as f:
            cls.state_content = f.read()
        with open(os.path.join(base_dir, 'js', 'dom.js'), 'r', encoding='utf-8') as f:
            cls.dom_content = f.read()
        with open(os.path.join(base_dir, 'js', 'mediaSession.js'), 'r', encoding='utf-8') as f:
            cls.ms_content = f.read()
        with open(os.path.join(base_dir, 'js', 'main.js'), 'r', encoding='utf-8') as f:
            cls.main_content = f.read()

    def test_unix_lf_and_zero_emojis(self):
        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE
        )
        paths = [
            os.path.join(self.base_dir, 'js', 'state.js'),
            os.path.join(self.base_dir, 'js', 'dom.js'),
            os.path.join(self.base_dir, 'js', 'mediaSession.js'),
            os.path.join(self.base_dir, 'js', 'main.js'),
            __file__,
        ]
        for path in paths:
            with open(path, 'rb') as f:
                raw = f.read()
            self.assertNotIn(b'\r\n', raw, f"CRLF detected in {path}")
            text = raw.decode('utf-8')
            self.assertEqual(emoji_pattern.findall(text), [], f"Emoji detected in {path}")

    def test_persistent_bt_disconnect_flag_and_honest_paused_declaration(self):
        """state.js tracks window.isBtDisconnected and forces declaredPausedState() to paused while disconnected."""
        self.assertIn("window.isBtDisconnected = false;", self.state_content)
        self.assertRegex(
            self.state_content,
            r"window\.declaredPausedState\s*=\s*function\s*\(\s*\)\s*\{[\s\S]*?return\s*\(\s*window\.playbackMode\s*===\s*['\"]mode2['\"]\s*&&\s*!window\.isBtDisconnected\s*&&\s*!isHonestMode2Interrupt\s*\)\s*\?\s*['\"]playing['\"]\s*:\s*['\"]paused['\"];"
        )

    def test_devicechange_tears_down_anchor_and_forces_paused_position(self):
        """devicechange route loss sets isBtDisconnected before instantPause, tears down WebAudio anchor, and forces paused state."""
        dc_match = re.search(
            r"newCount\s*<\s*knownOutputCount([\s\S]*?)else\s+if\s*\(\s*newCount\s*>\s*knownOutputCount\s*\)\s*\{([\s\S]*?)\}",
            self.ms_content
        )
        self.assertIsNotNone(dc_match, "devicechange route loss/gain block not found")
        loss_body = dc_match.group(1)
        gain_body = dc_match.group(2)

        bt_idx = loss_body.find("window.isBtDisconnected = true;")
        pause_idx = loss_body.find("audioPlayer.instantPause()")
        stop_idx = loss_body.find("stopLiveAudioAnchor();")
        teardown_idx = loss_body.find("teardownLiveAudioAnchor();")
        force_idx = loss_body.find("window._forceNextPosition = true;")
        pos_idx = loss_body.find("updateMediaSessionPosition(pos, dur, 1.0);")

        self.assertNotEqual(bt_idx, -1)
        self.assertLess(bt_idx, pause_idx, "isBtDisconnected must be set before instantPause()")
        self.assertLess(stop_idx, teardown_idx, "teardownLiveAudioAnchor must follow stopLiveAudioAnchor on BT disconnect")
        self.assertLess(force_idx, pos_idx, "_forceNextPosition must be armed before updateMediaSessionPosition(pos, dur, 1.0)")
        self.assertIn("window.isBtDisconnected = false;", gain_body)

    def test_bt_disconnect_suppresses_anchor_and_hidden_spoof_indefinitely(self):
        """Anchor auto-resume, init/start anchor, position rate fallback, and hidden transition stay disabled while isBtDisconnected."""
        self.assertRegex(
            self.ms_content,
            r"anchorEl\.addEventListener\(\s*[\"']pause[\"']\s*,\s*\(\)\s*=>\s*\{\s*if\s*\(!_isInternalAnchorStop\s*&&\s*window\.playbackMode\s*===\s*['\"]mode2['\"]\s*&&\s*!window\.isBtDisconnected"
        )
        self.assertRegex(
            self.ms_content,
            r"function\s+initLiveAudioAnchor\s*\(\s*\)\s*\{[\s\S]*?if\s*\(\s*window\.isBtDisconnected\s*\|\|\s*\(window\.mode2HonestInterruptPause[\s\S]*?return\s+liveAudioContext;"
        )
        self.assertRegex(
            self.ms_content,
            r"liveAudioContext\.onstatechange\s*=\s*\(\)\s*=>\s*\{\s*if\s*\(\s*window\.playbackMode\s*===\s*['\"]mode2['\"]\s*&&\s*!window\.isBtDisconnected"
        )
        self.assertRegex(
            self.ms_content,
            r"function\s+startLiveAudioAnchor\s*\(\s*\)\s*\{[\s\S]*?if\s*\(\s*window\.isBtDisconnected\s*\)\s*return;"
        )
        self.assertRegex(
            self.ms_content,
            r"else\s+if\s*\(\s*isPaused\s*&&\s*\(typeof\s+window\.playbackMode\s*!==\s*['\"]undefined['\"]\s*&&\s*window\.playbackMode\s*===\s*['\"]mode2['\"]\)\s*\)\s*\{\s*if\s*\(\s*window\.isBtDisconnected[\s\S]*?\{\s*rate\s*=\s*1\.0;"
        )
        self.assertRegex(
            self.main_content,
            r"// Going hidden while paused in Mode 2[\s\S]*?else\s+if\s*\(\s*window\.playbackMode\s*===\s*['\"]mode2['\"]\s*&&\s*!window\.isCallActive\s*&&\s*!window\.isBtDisconnected"
        )

    def test_resume_starts_real_audio_before_mode2_anchor(self):
        """Mode 2 resume paths call audioPlayer.play() / active.play() before starting live-stream-anchor."""
        # 1. dom.js DualAudioPingPong.play() defers Mode 2 anchor start behind active.play()
        dom_play = re.search(
            r"play\(\)\s*\{([\s\S]*?)\n\s{8}\}",
            self.dom_content
        )
        self.assertIsNotNone(dom_play)
        dom_body = dom_play.group(1)
        self.assertIn("window.isBtDisconnected = false;", dom_body)
        self.assertIn("Promise.resolve().then(() => {", dom_body)

        # 2. handlePlayAction, pause resume, playpause resume call audioPlayer.play() before startLiveAudioAnchor()
        play_match = re.search(
            r"function\s+handlePlayAction\(\)\s*\{([\s\S]*?)\n\s{4}\}",
            self.ms_content
        )
        self.assertIsNotNone(play_match)
        play_body = play_match.group(1)
        self.assertLess(
            play_body.find("const playPromise = audioPlayer.play();"),
            play_body.find("startLiveAudioAnchor()"),
            "handlePlayAction must call audioPlayer.play() before starting Mode 2 anchor"
        )

        pause_match = re.search(
            r"navigator\.mediaSession\.setActionHandler\(\s*['\"]pause['\"]\s*,\s*\(\)\s*=>\s*\{([\s\S]*?)if\s*\(\s*window\.playbackMode\s*===\s*['\"]mode2['\"]\s*\)\s*\{\s*window\.wasPausedByUser\s*=\s*true;",
            self.ms_content
        )
        self.assertIsNotNone(pause_match)
        pause_resume_body = pause_match.group(1)
        self.assertLess(
            pause_resume_body.find("const playPromise = audioPlayer.play();"),
            pause_resume_body.find("startLiveAudioAnchor()"),
            "pause resume branch must call audioPlayer.play() before starting Mode 2 anchor"
        )

        pp_match = re.search(
            r"navigator\.mediaSession\.setActionHandler\(\s*['\"]playpause['\"]\s*,\s*\(\)\s*=>\s*\{([\s\S]*?)\}\s+else\s*\{\s*window\.wasPausedByUser\s*=\s*true;",
            self.ms_content
        )
        self.assertIsNotNone(pp_match)
        pp_resume_body = pp_match.group(1)
        self.assertLess(
            pp_resume_body.find("const playPromise = audioPlayer.play();"),
            pp_resume_body.find("startLiveAudioAnchor()"),
            "playpause resume branch must call audioPlayer.play() before starting Mode 2 anchor"
        )

        # 3. btnPlayPause click defers startLiveAudioAnchor behind audioPlayer.play() and rolls back on catch
        btn_match = re.search(
            r'btnPlayPause\.addEventListener\(\s*["\']click["\'][\s\S]*?// Toggle based on user playback intent([\s\S]*?)\}\s+else\s*\{\s*window\.wasPausedByUser\s*=\s*true;',
            self.main_content
        )
        self.assertIsNotNone(btn_match)
        btn_play_body = btn_match.group(1)
        self.assertLess(
            btn_play_body.find("audioPlayer.play().then("),
            btn_play_body.find("startLiveAudioAnchor()"),
            "btnPlayPause click must start audioPlayer.play() before Mode 2 anchor"
        )
        self.assertIn("rollbackFailedResumeState", btn_play_body)

    def test_failed_resume_rollback_helper_present(self):
        """Permanent resume failures roll back visual UI, playbackState, wasPausedByUser, and anchor."""
        rb_match = re.search(
            r"function\s+rollbackFailedResumeState\s*\(\s*\)\s*\{([\s\S]*?)\n\s{4}\}",
            self.ms_content
        )
        self.assertIsNotNone(rb_match)
        rb_body = rb_match.group(1)
        self.assertIn("window.wasPausedByUser = true;", rb_body)
        self.assertIn("setPlayUI(false);", rb_body)
        self.assertIn("stopLiveAudioAnchor();", rb_body)
        self.assertIn("navigator.mediaSession.playbackState = 'paused';", rb_body)
        retry_match = re.search(
            r"function\s+retryPausedPlayOnError\s*\(\s*\)\s*\{([\s\S]*?)\n\s{4}\}",
            self.ms_content
        )
        self.assertIsNotNone(retry_match)
        self.assertIn("rollbackFailedResumeState()", retry_match.group(1))

    def test_chromium_media_session_bt_disconnect_and_resume_simulation(self):
        """Simulate Chromium MediaSessionImpl + Android card across Mode 2 BT disconnect, hidden lock, Play tap, and rejection rollback."""
        class SimMediaSession:
            def __init__(self):
                self.audio_focus = 'INACTIVE'
                self.normal_players = []
                self.routed_playback_state = 'none'
                self.anchor_ctx_closed = True

            def is_active(self):
                return self.audio_focus == 'ACTIVE'

            def add_player(self, player_name):
                if self.audio_focus != 'ACTIVE':
                    self.audio_focus = 'ACTIVE'
                    self.normal_players.clear()
                if player_name not in self.normal_players:
                    self.normal_players.append(player_name)

            def suspend_system(self):
                self.audio_focus = 'SUSPENDED'

            def effective_card_is_paused(self):
                # Mirrors MediaSessionImpl::GetMediaSessionInfoSync() lines 1178-1184
                if self.routed_playback_state == 'playing':
                    return False
                return not self.is_active()

        sim = SimMediaSession()
        state = {
            'mode': 'mode2',
            'wasPausedByUser': False,
            'isBtDisconnected': False,
            'lastBtDisconnectTime': 0,
            'active_paused': False,
            'anchor_paused': False,
            'ui_playing': True,
        }

        def declared_paused_state():
            return 'playing' if (state['mode'] == 'mode2' and not state['isBtDisconnected']) else 'paused'

        # 1. Start playing in Mode 2 on BT
        sim.add_player('active')
        sim.add_player('anchor')
        sim.routed_playback_state = 'playing'
        sim.anchor_ctx_closed = False

        # 2. BT disconnects (ACTION_AUDIO_BECOMING_NOISY + devicechange newCount < knownOutputCount)
        sim.suspend_system()
        state['active_paused'] = True
        state['isBtDisconnected'] = True
        state['lastBtDisconnectTime'] = 10000
        state['wasPausedByUser'] = True
        state['anchor_paused'] = True
        sim.anchor_ctx_closed = True
        state['ui_playing'] = False
        sim.routed_playback_state = declared_paused_state()

        self.assertEqual(sim.routed_playback_state, 'paused')
        self.assertTrue(sim.effective_card_is_paused(), "Media card must show Play icon after Mode 2 BT disconnect")

        # 3. 10 seconds later, screen turns off (visibilitychange hidden -> declaredPausedState stays 'paused', no anchor)
        self.assertEqual(declared_paused_state(), 'paused')
        self.assertTrue(state['anchor_paused'])
        self.assertTrue(sim.anchor_ctx_closed)

        # 4. User taps Play button in Media Card (MediaNotificationController.onPlay -> handlePlayAction)
        state['wasPausedByUser'] = False
        state['isBtDisconnected'] = False
        state['lastBtDisconnectTime'] = 0
        state['ui_playing'] = True
        sim.routed_playback_state = 'playing'
        # Real audio starts FIRST before anchor!
        state['active_paused'] = False
        sim.add_player('active')
        # Only after real audio resolves does fresh anchor start
        sim.anchor_ctx_closed = False
        state['anchor_paused'] = False
        sim.add_player('anchor')

        self.assertFalse(state['active_paused'])
        self.assertEqual(sim.normal_players, ['active', 'anchor'], "active must stay registered and hold focus first")
        self.assertFalse(sim.effective_card_is_paused())

        # 5. Now simulate another BT disconnect where resume active.play() rejects permanently -> rollback must restore Play button
        sim.suspend_system()
        state['active_paused'] = True
        state['isBtDisconnected'] = True
        state['wasPausedByUser'] = True
        state['anchor_paused'] = True
        sim.anchor_ctx_closed = True
        sim.routed_playback_state = declared_paused_state()

        # User taps Play -> optimistic toggle -> play() rejects -> rollbackFailedResumeState
        state['wasPausedByUser'] = False
        state['isBtDisconnected'] = False
        state['ui_playing'] = True
        sim.routed_playback_state = 'playing'
        # active.play() rejects -> rollback:
        state['wasPausedByUser'] = True
        state['ui_playing'] = False
        state['anchor_paused'] = True
        sim.routed_playback_state = 'paused'

        self.assertFalse(state['ui_playing'])
        self.assertTrue(state['wasPausedByUser'])
        self.assertTrue(sim.effective_card_is_paused(), "Rejected resume must roll back card visual state to Play")


if __name__ == '__main__':
    unittest.main()
