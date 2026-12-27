import unittest

from steve.guest_mode import GuestMode, guest_command


class GuestModeTests(unittest.TestCase):
    def test_simple_chat_entry_is_explicit_and_bounded(self):
        for text in ('включи чат','Открой чат','запусти режим чата, пожалуйста'):
            self.assertEqual(guest_command(text),'open')
        for text in ('что такое чат','не включай чат','открой чат с другом','открой чат и удали файлы'):
            self.assertIsNone(guest_command(text))

    def start(self):
        mode = GuestMode()
        self.assertEqual(mode.open(0, ready=True, muted=False), ((1, 'pause_simon'),))
        self.assertEqual(mode.event(1, 'simon_paused', 1), ((1, 'open_guest'),))
        self.assertEqual(mode.event(1, 'guest_ready', 2), ())
        self.assertEqual(mode.phase, 'guest')
        return mode

    def test_only_explicit_entry_not_questions_quotes_or_negation(self):
        for text in ('Открой ChatGPT', 'включи чат джипити, пожалуйста',
                     'пожалуйста включи режим ChatGPT', 'открой чат gpt'):
            self.assertEqual(guest_command(text), 'open')
        for text in ('что такое ChatGPT', 'не открывай ChatGPT', 'открой ChatGPT и удали файлы',
                     'он сказал открой ChatGPT', '"открой ChatGPT"', '', None):
            self.assertIsNone(guest_command(text))

    def test_unready_or_unknown_mute_never_pauses_simon(self):
        for ready, muted in ((False, False), (True, True), (True, None)):
            m = GuestMode()
            self.assertEqual(m.open(0, ready=ready, muted=muted), ())
            self.assertEqual(m.phase, 'simon')

    def test_stop_waits_for_guest_release_before_restoring_simon(self):
        m = self.start()
        self.assertTrue(m.allows_guest_audio(1))
        self.assertEqual(m.stop(3), ((1, 'close_guest'),))
        self.assertFalse(m.allows_guest_audio(1))
        self.assertEqual(m.phase, 'closing')
        self.assertEqual(m.event(1, 'guest_closed', 4), ((1, 'restore_simon'),))
        self.assertEqual(m.phase, 'restoring')
        self.assertEqual(m.event(1, 'simon_ready', 5), ())
        self.assertEqual(m.phase, 'simon')
        self.assertEqual(m.open(6, ready=True, muted=False), ((2, 'pause_simon'),))
        self.assertEqual(m.event(1, 'guest_ready', 7), ())
        self.assertEqual(m.phase, 'pausing')

    def test_stop_during_pause_never_opens_guest_even_after_late_ack(self):
        m = GuestMode()
        m.open(0, ready=True, muted=False)
        self.assertEqual(m.stop(.1), ())
        self.assertEqual(m.event(1, 'simon_paused', .2), ((1, 'restore_simon'),))
        self.assertFalse(m.allows_guest_audio(1))

    def test_stop_during_connect_and_late_ready_cannot_reopen(self):
        m = GuestMode()
        m.open(0, ready=True, muted=False)
        m.event(1, 'simon_paused', .1)
        self.assertEqual(m.stop(.2), ((1, 'close_guest'),))
        self.assertEqual(m.event(1, 'guest_ready', .3), ())
        self.assertEqual(m.phase, 'closing')

    def test_network_failure_requires_close_confirmation(self):
        m = self.start()
        self.assertEqual(m.event(1, 'guest_failed', 3), ((1, 'close_guest'),))
        self.assertFalse(m.allows_guest_audio(1))
        self.assertEqual(m.event(1, 'guest_closed', 4), ((1, 'restore_simon'),))

    def test_duplicate_open_stop_and_ack_do_not_spawn_or_restore_twice(self):
        m = self.start()
        self.assertEqual(m.open(3, ready=True, muted=False), ())
        m.stop(4)
        self.assertEqual(m.stop(5), ())
        m.event(1, 'guest_closed', 6)
        self.assertEqual(m.event(1, 'guest_closed', 7), ())

    def test_transition_deadline_requires_guard_no_unverified_recovery(self):
        m = GuestMode()
        m.open(0, ready=True, muted=False)
        self.assertEqual(m.tick(9.9), ())
        self.assertEqual(m.tick(10), ((1, 'recover_exclusive'),))
        self.assertEqual(m.phase, 'recovering')
        self.assertEqual(m.tick(20), ((1, 'report_recovery_failed'),))
        self.assertEqual(m.phase, 'failed')
        self.assertEqual(m.open(21, ready=True, muted=False), ())
        self.assertFalse(m.allows_guest_audio(1))

    def test_connect_deadline_closes_before_recovery_and_does_not_retry_login(self):
        m = GuestMode()
        m.open(0, ready=True, muted=False)
        m.event(1, 'simon_paused', 1)
        self.assertEqual(m.tick(31), ((1, 'close_guest'),))
        self.assertEqual(m.tick(41), ((1, 'recover_exclusive'),))
        self.assertEqual(m.event(1, 'recovered', 42), ())
        self.assertEqual(m.phase, 'simon')

    def test_mute_and_unknown_mute_revoke_audio_and_require_new_entry(self):
        for value in (True, None):
            m = self.start()
            self.assertEqual(m.set_muted(value, 3), ((1, 'close_guest'),))
            self.assertFalse(m.allows_guest_audio(1))
            self.assertEqual(m.set_muted(False, 4), ())
            self.assertEqual(m.event(1, 'guest_ready', 5), ())

    def test_unprompted_close_returns_to_simon(self):
        m = self.start()
        self.assertEqual(m.event(1, 'guest_closed', 3), ((1, 'restore_simon'),))

    def test_out_of_order_or_unknown_events_cannot_grant_audio(self):
        m = GuestMode()
        m.open(0, ready=True, muted=False)
        for name in ('guest_ready', 'simon_ready', 'recovered', 'whatever'):
            self.assertEqual(m.event(1, name, .1), ())
        self.assertFalse(m.allows_guest_audio(1))

    def test_time_and_types_are_fail_closed(self):
        for value in (float('nan'), float('inf'), -1, True):
            with self.assertRaises(ValueError):
                GuestMode().open(value, ready=True, muted=False)
        for ready in (1, 'yes', None):
            with self.assertRaises(ValueError):
                GuestMode().open(0, ready=ready, muted=False)

    def test_late_ready_without_timer_poll_cannot_bypass_deadline(self):
        m = GuestMode()
        m.open(0, ready=True, muted=False)
        m.event(1, 'simon_paused', 1)
        self.assertEqual(m.event(1, 'guest_ready', 31), ((1, 'close_guest'),))
        self.assertFalse(m.allows_guest_audio(1))

    def test_normal_turn_cannot_be_intercepted_by_close_intent(self):
        self.assertEqual(guest_command('верни Саймона'), 'close')
        self.assertEqual(guest_command('закрой ChatGPT'), 'close')
        self.assertIsNone(guest_command('зачем ты говоришь верни Саймона'))

    def test_cyrillic_gpt_spelling_from_owner_command(self):
        for text in ('открой чат гпт', 'Открой чатгпт', 'включи режим чат гпт'):
            self.assertEqual(guest_command(text), 'open')
        self.assertEqual(guest_command('закрой чат гпт'), 'close')
        self.assertIsNone(guest_command('не открывай чат гпт'))
        self.assertIsNone(guest_command('расскажи про чат гпт'))


if __name__ == '__main__':
    unittest.main()
