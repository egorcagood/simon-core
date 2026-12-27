import io
import struct
import threading
import unittest
from steve.core import Audio
from steve.stream import FrameReader, encode_frame, SpeechSession, WireError
from steve.budget import BudgetLedger,BudgetedLLM
from steve.config import Settings
from pathlib import Path
import tempfile


class StreamTests(unittest.TestCase):
    def test_recognition_ack_precedes_client_but_never_acknowledges_noise(self):
        for text,expected in [('Саймон, привет', ['recognized','key']),('Привет',[])]:
            order=[]
            class STT:
                local_only=True
                def transcribe(self,a):return text
            class LLM:
                def reply(self,text):return 'Привет'
            class TTS:
                def synthesize(self,text):return Audio(b'\0\0'*160)
            def build():order.append('key');return LLM()
            s=SpeechSession(STT(),build,TTS(),lambda a:None,recognized=lambda:order.append('recognized'))
            s.set_muted(False);s.process(Audio(b'\0\0'*160));self.assertEqual(order,expected)
        self.assertEqual(FrameReader(io.BytesIO(encode_frame(4,b'\3'))).read(),(4,b'\3'))

    def test_fragmented_frames_decode_without_unbounded_buffer(self):
        class Fragmented:
            def __init__(self,data):self.data=io.BytesIO(data)
            def read(self,n):return self.data.read(min(n,3))
        pcm=b'\0\0'*160
        reader=FrameReader(Fragmented(encode_frame(1,pcm)+encode_frame(2,b'\0')))
        self.assertEqual(reader.read(),(1,pcm));self.assertEqual(reader.read(),(2,b'\0'))
        self.assertIsNone(reader.read())

    def test_oversize_truncated_unknown_and_invalid_pcm_are_rejected(self):
        for data in (struct.pack('!BI',1,480002),b'\x01',encode_frame(1,b'\0\0')[:-1],struct.pack('!BI',255,0)):
            with self.assertRaises(WireError):FrameReader(io.BytesIO(data)).read()
        for kind,payload in ((1,b'\0'),(2,b'\x02'),(3,b'bad'),(4,b'\0\0')):
            with self.assertRaises(WireError):encode_frame(kind,payload)

    def session(self,transcript='Саймон, привет',**kw):
        seen=[]
        class STT:
            local_only=True
            def transcribe(self,audio):seen.append('stt');return transcript
        class TTS:
            def synthesize(self,text):seen.append('tts');return Audio(b'\0\0'*160)
        class LLM:
            def reply(self,text):seen.append('llm');return 'Привет'
        session=SpeechSession(kw.get('stt',STT()),kw.get('llm_factory',lambda:LLM()),TTS(),
                              lambda audio:seen.append('play'),keyword='Саймон')
        return session,seen

    def test_stage_metrics_contain_numbers_and_no_speech(self):
        s,seen=self.session();s.set_muted(False)
        self.assertEqual(s.process(Audio(b'\0\0'*160)),'ok')
        self.assertEqual(set(s.last_latency_ms),{'stt','llm','tts','play','total'})
        self.assertTrue(all(type(v) is float and v>=0 for v in s.last_latency_ms.values()))

    def test_wake_diagnostic_distinguishes_silence_prefix_and_near_name_without_text(self):
        for text,expected in [('',True),('Саймон привет',False),('Привет, Саймон',False)]:
            s,_=self.session(text);s.set_muted(False);s.process(Audio(b'\0\0'*160))
            self.assertEqual(s.last_wake_diagnostic['empty'],expected)
            self.assertTrue(all(type(v) in (int,bool) for v in s.last_wake_diagnostic.values()))

    def test_numeric_diagnostic_identifies_dc_and_known_name_inflection(self):
        s,_=self.session('Саймона.');s.set_muted(False)
        s.process(Audio(struct.pack('<h',1000)*160))
        d=s.last_wake_diagnostic
        self.assertEqual((d['input_dc'],d['input_rms'],d['input_ac_rms'],d['input_peak']),(1000,1000,0,1000))
        self.assertEqual(d['name_candidate_code'],3)
        self.assertFalse(d['name_at_start']) # diagnostic never expands activation

    def test_unknown_mute_or_disconnect_does_not_transcribe(self):
        s,seen=self.session();a=Audio(b'\0\0'*160)
        self.assertEqual(s.process(a),'muted_or_disconnected');self.assertEqual(seen,[])
        s.set_muted(False);s.disconnect()
        self.assertEqual(s.process(a),'muted_or_disconnected');self.assertEqual(seen,[])

    def test_missing_or_substring_name_never_constructs_client(self):
        for text in ('Привет','Саймонов привет','Саймон_привет',''):
            s,seen=self.session(text,llm_factory=lambda:self.fail('key access'))
            s.set_muted(False);self.assertEqual(s.process(Audio(b'\0\0'*160)),'no_wake')
            self.assertEqual(seen,['stt'])

    def test_one_real_or_simulated_turn_uses_single_STT_and_gates_echo(self):
        s,seen=self.session();s.set_muted(False)
        self.assertEqual(s.process(Audio(b'\0\0'*160)),'ok')
        self.assertEqual(seen,['stt','llm','tts','play'])
        self.assertFalse(s.busy)

    def test_mute_during_STT_prevents_client_creation_even_after_unmute(self):
        ready=threading.Event();release=threading.Event()
        class STT:
            local_only=True
            def transcribe(self,a):ready.set();release.wait(2);return 'Саймон, привет'
        s,seen=self.session(stt=STT(),llm_factory=lambda:self.fail('key accessed'))
        s.set_muted(False);result=[]
        t=threading.Thread(target=lambda:result.append(s.process(Audio(b'\0\0'*160))));t.start()
        self.assertTrue(ready.wait(1));s.set_muted(True);s.set_muted(False);release.set();t.join(2)
        self.assertEqual(result,['cancelled']);self.assertEqual(seen,[])

    def test_busy_input_is_dropped_without_backlog(self):
        ready=threading.Event();release=threading.Event()
        class STT:
            local_only=True
            def transcribe(self,a):ready.set();release.wait(2);return 'без имени'
        s,seen=self.session(stt=STT());s.set_muted(False);a=Audio(b'\0\0'*160)
        t=threading.Thread(target=lambda:s.process(a));t.start();self.assertTrue(ready.wait(1))
        self.assertEqual(s.process(a),'busy');release.set();t.join(2)
        self.assertFalse(s.busy)

    def test_connection_loss_during_LLM_discards_old_answer(self):
        class LLM:
            def reply(self,text):s.disconnect();return 'Не проигрывать'
        s,seen=self.session(llm_factory=LLM);s.set_muted(False)
        self.assertEqual(s.process(Audio(b'\0\0'*160)),'cancelled')
        self.assertEqual(seen,['stt'])

    def test_remote_STT_is_refused(self):
        class STT:local_only=False
        with self.assertRaises(ValueError):self.session(stt=STT())

    def test_explicit_alias_only_at_start_not_in_background_sentence(self):
        class STT:
            local_only=True
            text='Сайман, привет'
            def transcribe(self,a):return self.text
        stt=STT();paid=[]
        class LLM:
            def reply(self,text):paid.append(1);return 'Привет'
        class TTS:
            def synthesize(self,text):return Audio(b'\0\0'*160)
        s=SpeechSession(stt,LLM,TTS(),lambda audio:None,keyword='Саймон',aliases=('Сайман',),prefix_only=True)
        s.set_muted(False);a=Audio(b'\0\0'*160)
        self.assertEqual(s.process(a),'ok')
        stt.text='В фильме Сайман сказал привет'
        self.assertEqual(s.process(a),'no_wake');self.assertEqual(paid,[1])
        stt.text='Сайманов привет'
        self.assertEqual(s.process(a),'no_wake')

    def test_mute_inside_budget_factory_is_cancelled_before_send(self):
        with tempfile.TemporaryDirectory() as d:
            settings=Settings(llm='openai',model='gpt-6-luna');sent=[]
            class Client:
                last_usage={}
                def reply(self,text):sent.append(1);return 'Ответ'
            c=Client();c.settings=settings
            def factory():s.set_muted(True);return c
            budgeted=BudgetedLLM(BudgetLedger(Path(d)/'ledger'),factory,settings)
            s,seen=self.session(llm_factory=lambda:budgeted);s.set_muted(False)
            self.assertEqual(s.process(Audio(b'\0\0'*320)),'cancelled');self.assertEqual(sent,[])
