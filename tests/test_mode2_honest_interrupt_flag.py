import os
import re
import unittest


class TestMode2HonestInterruptFlag(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.base_dir = base_dir
        with open(os.path.join(base_dir, 'js', 'state.js'), 'r', encoding='utf-8') as f:
            cls.state_content = f.read()
        with open(os.path.join(base_dir, 'js', 'main.js'), 'r', encoding='utf-8') as f:
            cls.main_content = f.read()
        with open(os.path.join(base_dir, 'js', 'mediaSession.js'), 'r', encoding='utf-8') as f:
            cls.ms_content = f.read()

    def test_unix_lf_and_zero_emojis(self):
        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE
        )
        paths = [
            os.path.join(self.base_dir, 'js', 'state.js'),
            os.path.join(self.base_dir, 'js', 'main.js'),
            os.path.join(self.base_dir, 'js', 'mediaSession.js'),
            __file__,
        ]
        for path in paths:
            with open(path, 'rb') as f:
                raw = f.read()
            self.assertNotIn(b'\r\n', raw, f"CRLF detected in {path}")
            self.assertEqual(emoji_pattern.findall(raw.decode('utf-8')), [], f"Emoji detected in {path}")

    def test_flag_defined_and_declared_paused_state_honors_it(self):
        """state.js enables mode2HonestInterruptPause by default and declares honest paused on external interrupts."""
        self.assertIn("window.mode2HonestInterruptPause = true;", self.state_content)
        self.assertRegex(
            self.state_content,
            r"const\s+isHonestMode2Interrupt\s*=\s*Boolean\(\s*window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser\s*\);"
        )

    def test_main_pause_and_visibility_honor_honest_interrupt_flag(self):
        """main.js pause listener and visibilitychange foreground/background stay honest paused during Mode 2 interrupts."""
        self.assertRegex(
            self.main_content,
            r"if\s*\(\s*window\.mode2HonestInterruptPause\s*\)\s*\{\s*if\s*\(\s*typeof\s+cancelAutoKillWatchdog\s*===\s*['\"]function['\"]\s*\)\s*cancelAutoKillWatchdog\(\);\s*navigator\.mediaSession\.playbackState\s*=\s*['\"]paused['\"];\s*updateMediaSessionPosition\(\s*audioPlayer\.currentTime\s*,\s*dur\s*,\s*1\.0\s*,\s*true\s*\);\s*return;\s*\}"
        )
        self.assertRegex(
            self.main_content,
            r"window\.playbackMode\s*===\s*['\"]mode2['\"]\s*&&\s*!window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted"
        )
        self.assertRegex(
            self.main_content,
            r"window\.playbackMode\s*===\s*['\"]mode2['\"]\s*&&\s*!window\.isCallActive\s*&&\s*!audioPlayer\.switching\s*&&\s*!window\.mediaSessionDestroyed\s*&&\s*!\(\s*window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser\s*\)"
        )
        self.assertRegex(
            self.main_content,
            r"navigator\.mediaSession\.playbackState\s*=\s*window\.mode2HonestInterruptPause\s*\?\s*['\"]paused['\"]\s*:\s*['\"]playing['\"];[\s\S]*?updateMediaSessionPosition\(\s*audioPlayer\.currentTime\s*,\s*dur\s*,\s*window\.mode2HonestInterruptPause\s*\?\s*1\.0\s*:\s*0\.00001\s*,\s*true\s*\);"
        )

    def test_mediasession_suppresses_anchor_and_forces_rate_1_during_honest_interrupt(self):
        """mediaSession.js suppresses anchor init/start, uses 1.0x rate, cancels watchdog, and sets _forceNextMetadata on manual resume."""
        self.assertRegex(
            self.ms_content,
            r"function\s+initLiveAudioAnchor\s*\(\s*\)\s*\{[\s\S]*?window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser"
        )
        self.assertRegex(
            self.ms_content,
            r"function\s+startLiveAudioAnchor\s*\(\s*\)\s*\{[\s\S]*?if\s*\(\s*window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser\s*\)\s*return;"
        )
        self.assertRegex(
            self.ms_content,
            r"if\s*\(\s*window\.isBtDisconnected\s*\|\|\s*\(\s*window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser\s*\)\s*\)\s*\{\s*rate\s*=\s*1\.0;"
        )
        self.assertRegex(
            self.ms_content,
            r"window\.playbackMode\s*===\s*['\"]mode2['\"]\s*&&\s*!window\.mode2HonestInterruptPause\s*&&\s*window\._wasExternallyInterrupted\s*&&\s*!window\.wasPausedByUser"
        )
        self.assertEqual(
            self.ms_content.count("if (wasExtIntResume) window._forceNextMetadata = true;"),
            3,
            "handlePlayAction, pause resume, and playpause resume must arm _forceNextMetadata when resuming from honest interrupt"
        )
        self.assertIn("if (wasExtIntResume) window._forceNextMetadata = true;", self.main_content)

    def test_mode2_honest_call_and_video_interrupt_roundtrip_simulation(self):
        """Simulate call (AUTO-RESUME) and external video (MANUAL-RESUME) while staying in mode2 throughout."""
        state = {
            'mode': 'mode2',
            'mode2HonestInterruptPause': True,
            'wasPausedByUser': False,
            'wasPlayingBeforeCall': False,
            '_wasExternallyInterrupted': False,
            'active_paused': False,
            'anchor_paused': False,
            'playbackState': 'playing',
            'rate': 1.0,
            'watchdog_armed': False,
        }

        def declared_paused():
            honest_int = state['mode2HonestInterruptPause'] and state['_wasExternallyInterrupted'] and not state['wasPausedByUser']
            return 'playing' if (state['mode'] == 'mode2' and not honest_int) else 'paused'

        def on_pause_event():
            if state['mode'] == 'mode2' and not state['wasPausedByUser']:
                state['_wasExternallyInterrupted'] = True
                state['wasPlayingBeforeCall'] = True
                state['anchor_paused'] = True
                if state['mode2HonestInterruptPause']:
                    state['watchdog_armed'] = False
                    state['playbackState'] = 'paused'
                    state['rate'] = 1.0
                else:
                    state['playbackState'] = 'playing'
                    state['rate'] = 0.00001
            elif state['mode'] == 'mode2' and state['wasPausedByUser']:
                state['_wasExternallyInterrupted'] = False
                state['anchor_paused'] = False
                state['watchdog_armed'] = True
                state['playbackState'] = declared_paused()
                state['rate'] = 0.00001

        def on_play_event():
            state['wasPausedByUser'] = False
            state['_wasExternallyInterrupted'] = False
            state['active_paused'] = False
            if state['mode'] == 'mode2':
                state['anchor_paused'] = False
            state['watchdog_armed'] = False
            state['playbackState'] = 'playing'
            state['rate'] = 1.0

        # 1. Phone call interrupts active Mode 2 playback
        state['active_paused'] = True
        on_pause_event()
        self.assertEqual(state['mode'], 'mode2')
        self.assertFalse(state['wasPausedByUser'])
        self.assertTrue(state['_wasExternallyInterrupted'])
        self.assertTrue(state['anchor_paused'])
        self.assertFalse(state['watchdog_armed'])
        self.assertEqual(state['playbackState'], 'paused')
        self.assertEqual(state['rate'], 1.0)
        self.assertEqual(declared_paused(), 'paused')

        # 2. Call ends -> AUDIOFOCUS_GAIN auto-resumes normally in Mode 2
        on_play_event()
        self.assertEqual(state['mode'], 'mode2')
        self.assertFalse(state['active_paused'])
        self.assertFalse(state['anchor_paused'])
        self.assertFalse(state['_wasExternallyInterrupted'])
        self.assertEqual(state['playbackState'], 'playing')
        self.assertEqual(state['rate'], 1.0)

        # 3. External video interrupts Mode 2 playback -> honest paused -> manual user Play -> normal Mode 2
        state['active_paused'] = True
        on_pause_event()
        self.assertEqual(state['playbackState'], 'paused')
        self.assertEqual(state['rate'], 1.0)
        on_play_event()
        self.assertFalse(state['anchor_paused'])
        self.assertEqual(state['playbackState'], 'playing')

        # 4. Subsequent manual user pause in Mode 2 STILL pins the card as normal
        state['wasPausedByUser'] = True
        state['active_paused'] = True
        on_pause_event()
        self.assertEqual(state['playbackState'], 'playing')
        self.assertEqual(state['rate'], 0.00001)
        self.assertFalse(state['anchor_paused'])


if __name__ == '__main__':
    unittest.main()
