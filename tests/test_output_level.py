import math
import struct
import unittest
from steve.core import Audio
from steve.output_level import SpeechLevel


def tone(peak,seconds=.2,dc=0):
    return Audio(b''.join(struct.pack('<h',round(dc+peak*math.sin(2*math.pi*200*i/16000))) for i in range(int(seconds*16000))))


def values(audio):return [x[0] for x in struct.iter_unpack('<h',audio.pcm)]
def rms(audio,skip=0):
    a=values(audio)[skip:];return math.sqrt(sum(x*x for x in a)/len(a))


class OutputLevelTests(unittest.TestCase):
    def test_quiet_and_loud_parts_have_comparable_active_level(self):
        level=SpeechLevel();quiet=level.process(tone(400));loud=level.process(tone(14000))
        self.assertLess(abs(rms(quiet,800)/rms(loud,800)-1),.04)
        self.assertGreater(rms(quiet),900)
        self.assertLessEqual(max(map(abs,values(loud))),3000)

    def test_silence_and_low_noise_are_not_amplified(self):
        level=SpeechLevel();level.process(tone(400))
        self.assertEqual(level.process(Audio(bytes(16000))).pcm,bytes(16000))
        self.assertLessEqual(rms(level.process(tone(20))),15)

    def test_dc_and_full_scale_are_bounded_and_sample_count_preserved(self):
        level=SpeechLevel();a=level.process(Audio(struct.pack('<h',1000)*320))
        self.assertEqual(a.pcm,bytes(640))
        raw=Audio(struct.pack('<hh',-32768,32767)*4000);a=level.process(raw)
        self.assertEqual(len(a.pcm),len(raw.pcm));self.assertLessEqual(max(map(abs,values(a))),3000)

    def test_no_whole_reply_buffer_and_reset_does_not_keep_previous_gain(self):
        level=SpeechLevel();a=level.process(tone(12000))
        level.process(tone(400));level.reset()
        self.assertEqual(level.process(tone(12000)).pcm,a.pcm)
        with self.assertRaises(ValueError):level.process(b'not_audio')

    def test_existing_volume_percent_still_scales_output_proportionally(self):
        a=SpeechLevel().process(tone(16000));data=values(a)
        # Actual old native: peak <=3276 bypasses its per-frame attenuation.
        peak=max(map(abs,data));self.assertLess(peak,3276)
        for percent in (0,50,100):
            gain=(3276/peak if peak>3276 else 1)*percent/100
            out=[round(x*gain) for x in data]
            self.assertLessEqual(max(map(abs,out)),3000*percent/100)
        self.assertGreater(rms(a),1000)

    def test_setting_requires_boolean_and_default_is_off(self):
        from steve.config import Settings
        self.assertFalse(Settings().speech_leveling)
        self.assertTrue(Settings(speech_leveling=True).speech_leveling)
        for value in (1,'true',None):
            with self.assertRaises(ValueError):Settings(speech_leveling=value)
