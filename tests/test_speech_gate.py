from pathlib import Path
import tempfile,unittest,struct
from steve.core import Audio
from steve.speech_gate import SpeechFilteredSTT,FvadClassifier,normalize_dialogue_audio

class SpeechGateTests(unittest.TestCase):
 def test_noise_never_reaches_slow_STT_and_voice_is_preserved(self):
  calls=[]
  class STT:
   local_only=True
   def transcribe(self,a):calls.append(a);return 'Саймон, привет'
  a=Audio(b'\0\0'*16000)
  self.assertEqual(SpeechFilteredSTT(STT(),lambda a:False).transcribe(a),'');self.assertEqual(calls,[])
  self.assertEqual(SpeechFilteredSTT(STT(),lambda a:True).transcribe(a),'Саймон, привет');self.assertEqual(calls,[a])
 def test_unknown_or_failed_gate_is_closed_and_remote_STT_rejected(self):
  class STT:
   local_only=True
   def transcribe(self,a):raise AssertionError('STT must not run')
  a=Audio(b'\0\0'*16000)
  for result in (None,1,'voice'):
   with self.assertRaises(ValueError):SpeechFilteredSTT(STT(),lambda a:result).transcribe(a)
  with self.assertRaises(ValueError):SpeechFilteredSTT(object(),lambda a:True)
 def test_unverified_library_refused_before_native_load(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'lib.so';p.write_bytes(b'not a library')
   with self.assertRaises(ValueError):FvadClassifier(p,'0'*64)
   with self.assertRaises(ValueError):FvadClassifier(p,'not a digest')

 def test_diagnostic_gate_decision_retains_only_boolean_and_resets_on_error(self):
  class STT:
   local_only=True
   def transcribe(self,a):return 'Саймон'
  s=SpeechFilteredSTT(STT(),lambda a:False)
  self.assertIsNone(s.last_classification);s.transcribe(Audio(bytes(320)));self.assertIs(s.last_classification,False)
  s.classify=lambda a:True;s.transcribe(Audio(bytes(320)));self.assertIs(s.last_classification,True)
  s.classify=lambda a:(_ for _ in ()).throw(ValueError())
  with self.assertRaises(ValueError):s.transcribe(Audio(bytes(320)))
  self.assertIsNone(s.last_classification)
 def test_admitted_dialogue_can_recognize_quiet_speech_without_global_gate_change(self):
  calls=[]
  class STT:
   local_only=True
   def transcribe(self,a):calls.append('stt');return 'проверка громкости'
  s=SpeechFilteredSTT(STT(),lambda a:False);a=Audio(bytes(320))
  self.assertEqual(s.transcribe(a),'');self.assertEqual(calls,[])
  self.assertEqual(s.transcribe_in_dialogue(a),'проверка громкости');self.assertEqual(calls,['stt']);self.assertTrue(s.dialogue_gate_bypassed)
  self.assertEqual(s.transcribe(a),'');self.assertFalse(s.dialogue_gate_bypassed)

 def test_quiet_dialogue_gain_is_bounded_and_never_changes_loud_or_silent_audio(self):
  quiet=Audio(struct.pack('<'+'h'*640,*([30,-30]*320)))
  values=struct.unpack('<'+'h'*640,normalize_dialogue_audio(quiet).pcm)
  self.assertEqual(max(values),600);self.assertEqual(min(values),-600)
  for a in (Audio(bytes(1280)),Audio(struct.pack('<hh',20000,-20000))):
   self.assertIs(normalize_dialogue_audio(a),a)
  impulse=Audio(struct.pack('<'+'h'*640,*([2000]+[20,-20]*319+[0])))
  self.assertLessEqual(max(abs(x[0]) for x in struct.iter_unpack('<h',normalize_dialogue_audio(impulse).pcm)),24000)

 def test_normalization_is_opt_in_and_only_inside_confirmed_dialogue(self):
  seen=[]
  class STT:
   local_only=True
   def transcribe(self,a):seen.append(a);return 'бюджет'
  a=Audio(struct.pack('<hh',30,-30)*320)
  s=SpeechFilteredSTT(STT(),lambda a:True,normalize_dialogue=True)
  s.transcribe(a);self.assertIs(seen[-1],a)
  s.transcribe_in_dialogue(a);self.assertNotEqual(seen[-1].pcm,a.pcm)
  s=SpeechFilteredSTT(STT(),lambda a:True);s.transcribe_in_dialogue(a);self.assertIs(seen[-1],a)

class IdleNormalizationTests(unittest.TestCase):
 def test_optin_normalizes_asr_only_preserving_raw_classifier_decision(self):
  from steve.speech_gate import SpeechFilteredSTT
  from steve.core import Audio
  raw=Audio(b'\x20\x00\xe0\xff'*800);seen=[];gated=[]
  class STT:
   local_only=True
   def transcribe(self,a):seen.append(a);return 'саймон'
  gate=SpeechFilteredSTT(STT(),lambda a:gated.append(a) or True,normalize_idle=True)
  self.assertEqual(gate.transcribe(raw),'саймон');self.assertIs(gated[0],raw)
  import struct
  peak=max(abs(v[0]) for v in struct.iter_unpack('<h',seen[0].pcm))
  self.assertGreater(peak,320);self.assertLessEqual(peak,24000);self.assertNotEqual(seen[0].pcm,raw.pcm)
  seen.clear();gate.classify=lambda a:False
  self.assertEqual(gate.transcribe(raw),'');self.assertEqual(seen,[])
 def test_default_preserves_idle_audio_and_flag_requires_boolean(self):
  from steve.speech_gate import SpeechFilteredSTT
  from steve.core import Audio
  class STT:
   local_only=True
   def transcribe(self,a):self.audio=a;return 'стоп'
  stt=STT();raw=Audio(bytes(320));gate=SpeechFilteredSTT(stt,lambda a:True)
  self.assertEqual(gate.transcribe(raw),'стоп');self.assertIs(stt.audio,raw)
  with self.assertRaises(ValueError):SpeechFilteredSTT(stt,lambda a:True,normalize_idle='true')
