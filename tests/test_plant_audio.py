import struct, threading, time, unittest
from steve.core import Audio
from steve.plant_audio import phrase_frames, CancellableCall, CallCancelled, CallBusy

def pcm(seconds,value):return struct.pack('<h',value)*int(seconds*16000)

class PlantAudioTests(unittest.TestCase):
    def test_short_audio_is_one_frame_and_sample_identical(self):
        raw=pcm(12,2000)
        parts=tuple(Audio(raw[i:i+160000]) for i in range(0,len(raw),160000))
        result=phrase_frames(parts)
        self.assertEqual(len(result),1);self.assertEqual(result[0].pcm,raw)

    def test_long_splits_at_pause_not_five_second_word(self):
        raw=pcm(11,2000)+pcm(.3,0)+pcm(12,1800)
        result=phrase_frames(tuple(Audio(raw[i:i+160000]) for i in range(0,len(raw),160000)))
        self.assertEqual(len(result),2)
        self.assertEqual(b''.join(x.pcm for x in result),raw)
        self.assertLessEqual(max(len(x.pcm) for x in result),480000)
        self.assertEqual(result[0].pcm[-1600:],b'\0'*1600)
        self.assertEqual(result[1].pcm[:1600],b'\0'*1600)

    def test_no_safe_pause_never_silently_cuts_word(self):
        with self.assertRaisesRegex(ValueError,'pause'):
            phrase_frames((Audio(pcm(15,2000)),Audio(pcm(1,2000))))

    def test_pause_crossing_fifteen_second_boundary_is_usable(self):
        raw=pcm(14.8,2000)+pcm(.8,0)+pcm(5,2000)
        parts=tuple(Audio(raw[i:i+160000]) for i in range(0,len(raw),160000))
        output=phrase_frames(parts)
        self.assertEqual(len(output),2)
        self.assertEqual(b''.join(a.pcm for a in output),raw)
        self.assertLessEqual(len(output[0].pcm),480000)

    def test_bad_audio_rejected_and_total_bound(self):
        for parts in [(),(None,),[Audio(pcm(1,0))],(Audio(pcm(15,0)),)*3]:
            with self.assertRaises(ValueError):phrase_frames(parts)

    def test_cancel_returns_quickly_blocks_overlap_discards_late_result(self):
        call=CancellableCall();entered=threading.Event();release=threading.Event();active=[True];out=[]
        def slow():entered.set();release.wait(2);return 'late'
        def run():
            try:out.append(call.run(slow,lambda:active[0]))
            except CallCancelled:out.append('cancelled')
        t=threading.Thread(target=run);t.start();self.assertTrue(entered.wait(1))
        start=time.monotonic();active[0]=False;t.join(.3)
        self.assertFalse(t.is_alive());self.assertEqual(out,['cancelled'])
        self.assertLess(time.monotonic()-start,.3)
        with self.assertRaises(CallBusy):call.run(lambda:'overlap',lambda:True)
        release.set()
        for _ in range(100):
            if not call.busy:break
            time.sleep(.01)
        self.assertEqual(call.run(lambda:'new',lambda:True),'new')
