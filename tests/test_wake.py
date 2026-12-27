import struct
import unittest
from steve.core import Audio,Activation
from steve.wake import LocalKeywordWake,UtteranceBuffer


class WakeTests(unittest.TestCase):
    def test_local_keyword_boundaries_no_remote_stt(self):
        class Local:
            simulated=False
            local_only=True
            def __init__(self,text):self.text=text
            def transcribe(self,audio):return self.text
        for text,expected in [('Стив, привет',True),('Привет СТИВ!',True),('Стивен привет',False),('красивый',False)]:
            self.assertEqual(LocalKeywordWake(Local(text)).detect(Audio(b'\0\0'),Activation()),expected)
        Local.local_only=False
        with self.assertRaises(ValueError):LocalKeywordWake(Local('Стив'))

    def test_vad_preroll_segments_after_silence_and_cooldown(self):
        b=UtteranceBuffer(frame_ms=20,pre_roll_ms=40,silence_ms=60,max_ms=200,cooldown_ms=40)
        silence=b'\0\0'*320
        voice=struct.pack('<h',2000)*320
        self.assertIsNone(b.feed(silence));self.assertIsNone(b.feed(silence))
        self.assertIsNone(b.feed(voice));self.assertIsNone(b.feed(voice))
        self.assertIsNone(b.feed(silence));self.assertIsNone(b.feed(silence))
        clip=b.feed(silence)
        self.assertIsInstance(clip,Audio)
        self.assertLessEqual(len(clip.pcm),32000*.2)
        self.assertIsNone(b.feed(voice))

    def test_mute_clears_preroll_and_never_returns_audio(self):
        b=UtteranceBuffer()
        voice=struct.pack('<h',2000)*320
        for _ in range(20):self.assertIsNone(b.feed(voice,muted=True))
        self.assertEqual(b.buffered_bytes,0)

    def test_bad_frame_and_limits_refused(self):
        with self.assertRaises(ValueError):UtteranceBuffer(max_ms=16000)
        with self.assertRaises(ValueError):UtteranceBuffer().feed(b'x')

    def test_preroll_must_leave_room_for_a_voiced_frame(self):
        with self.assertRaises(ValueError):
            UtteranceBuffer(frame_ms=40,pre_roll_ms=40,silence_ms=80,max_ms=41)

class NamedWakeTests(unittest.TestCase):
    def test_simon_is_configurable_and_does_not_accept_old_name(self):
        class Recognizer:
            local_only=True
            simulated=False
            def transcribe(self,audio):return self.text
        r=Recognizer();w=LocalKeywordWake(r,keyword='Саймон')
        r.text='Саймон, привет';self.assertTrue(w.detect(Audio(b'\0\0'),Activation()))
        r.text='Стив, привет';self.assertFalse(w.detect(Audio(b'\0\0'),Activation()))
