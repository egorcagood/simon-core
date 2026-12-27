import threading
import unittest
from steve.core import Audio, Activation, Assistant, MockDevice, Busy
from steve.providers import MockWake, MockSTT, MockLLM, MockTTS


class CoreTests(unittest.TestCase):
    def make(self, **changes):
        ports = dict(device=MockDevice(), wake=MockWake(), stt=MockSTT('Столица Британии?'),
                     llm=MockLLM(), tts=MockTTS())
        ports.update(changes)
        return Assistant(**ports)

    def clip(self):
        return Audio(b'\0\0' * 1600)

    def activation(self):
        return Activation(name='Стив', score=.95, simulated=True)

    def test_end_to_end_pcm_and_states(self):
        a = self.make()
        r = a.run(self.clip(), self.activation())
        self.assertTrue(r.simulation)
        self.assertEqual(r.status, 'ok')
        self.assertIn('Лондон', r.reply)
        self.assertGreater(len(a.device.played[0].pcm), 0)
        self.assertEqual(a.device.states, ['idle','listening','thinking','speaking','idle'])

    def test_mute_and_missing_wake_never_call_stt(self):
        class Never:
            simulated = False
            def transcribe(self, audio):
                raise AssertionError('privacy gate failed')
        a = self.make(stt=Never())
        a.device.muted = True
        self.assertEqual(a.run(self.clip(), self.activation()).status, 'muted')
        a.device.muted = False
        self.assertEqual(a.run(self.clip(), Activation()).status, 'no_wake')

    def test_mock_does_not_claim_acoustic_wake(self):
        self.assertFalse(MockWake().detect(self.clip(), Activation(name='Стив', score=1)))

    def test_error_restores_idle_and_does_not_echo_exception(self):
        class Broken:
            simulated = False
            def reply(self, text):
                raise RuntimeError('secret-key-and-private-text')
        a = self.make(llm=Broken())
        r = a.run(self.clip(), self.activation())
        self.assertEqual(r.status, 'error')
        self.assertNotIn('secret', repr(r))
        self.assertEqual(a.device.states[-2:], ['error', 'idle'])
        self.assertEqual(a.device.played, [])

    def test_stop_during_stt_prevents_llm_and_tts(self):
        a = self.make()
        class Cancel:
            simulated = False
            def transcribe(self, audio):
                a.cancel()
                return 'private'
        a.stt = Cancel()
        self.assertEqual(a.run(self.clip(), self.activation()).status, 'cancelled')
        self.assertEqual(a.device.played, [])
        self.assertEqual(a.device.states[-1], 'idle')

    def test_mute_during_llm_prevents_playback(self):
        a = self.make()
        class Mute:
            simulated = False
            def reply(self, text):
                a.device.muted = True
                return 'reply'
        a.llm = Mute()
        self.assertEqual(a.run(self.clip(), self.activation()).status, 'muted')
        self.assertEqual(a.device.played, [])

    def test_concurrent_turn_rejected(self):
        a = self.make()
        started, release = threading.Event(), threading.Event()
        class Wait:
            simulated = False
            def transcribe(self, audio):
                started.set()
                release.wait(2)
                return 'hello'
        a.stt = Wait()
        t = threading.Thread(target=a.run, args=(self.clip(),self.activation()))
        t.start()
        self.assertTrue(started.wait(1))
        try:
            with self.assertRaises(Busy):
                a.run(self.clip(), self.activation())
        finally:
            release.set()
            t.join(3)

    def test_pcm_bounds(self):
        for args in [(b'',), (b'1',), (b'\0\0', 48000), (b'\0\0',16000,2),
                     (b'\0\0'*240001,)]:
            with self.subTest(args_length=len(args[0])), self.assertRaises(ValueError):
                Audio(*args)
