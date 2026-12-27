import json,unittest,tempfile
from unittest.mock import patch
import test_vosk_stt as fixtures
from steve.core import Audio
from steve.vosk_stt import VoskSTT
from steve.speech_gate import SpeechFilteredSTT

class ShortStopTests(unittest.TestCase):
 def test_dialogue_short_unknown_uses_opt_in_gate_but_general_speech_is_preserved(self):
  class STT:
   local_only=True
   def transcribe(self,a):return self.text
   def short_stop(self,a):self.called+=1;return self.accept
  stt=STT();stt.text='что';stt.accept=True;stt.called=0
  s=SpeechFilteredSTT(stt,lambda a:True,short_stop=True);a=Audio(bytes(64000))
  self.assertEqual(s.transcribe_in_dialogue(a),'стоп');self.assertEqual(stt.called,1)
  self.assertEqual(s.transcribe(a),'что');self.assertEqual(stt.called,1)
  stt.text='что такое турбулентность';self.assertEqual(s.transcribe_in_dialogue(a),stt.text);self.assertEqual(stt.called,1)
  stt.text='стоп';self.assertEqual(s.transcribe_in_dialogue(a),'стоп');self.assertEqual(stt.called,1)
  stt.text='что';stt.accept=False;self.assertEqual(s.transcribe_in_dialogue(a),'что')
  s=SpeechFilteredSTT(stt,lambda a:True);stt.accept=True;self.assertEqual(s.transcribe_in_dialogue(a),'что')
 def test_failed_gate_never_eats_general_transcript(self):
  class STT:
   local_only=True
   def transcribe(self,a):return 'сто'
   def short_stop(self,a):raise ValueError('native gate failed')
  s=SpeechFilteredSTT(STT(),lambda a:True,short_stop=True)
  self.assertEqual(s.transcribe_in_dialogue(Audio(bytes(64000))),'сто')
 def test_native_gate_requires_exact_confident_bounded_stop_and_always_frees(self):
  fixture=fixtures.VoskTests()
  for text,conf,start,end,expected in [('стоп',.95,.2,.55,True),('стоп',.5,.2,.55,False),('что',1.,.2,.55,False),('сто',1.,.2,.55,False),('топ',1.,.2,.55,False),('[unk] стоп',1.,.2,.55,False),('стоп',1.,.2,.21,False)]:
   with self.subTest(text=text,conf=conf),tempfile.TemporaryDirectory() as d:
    assets=fixture.assets(d);lib,calls=fixture.fake()
    lib.vosk_recognizer_new_grm=fixtures.Fn(lambda *args:3)
    lib.vosk_recognizer_set_words=fixtures.Fn(lambda *args:None)
    doc=json.dumps({'text':text,'result':[{'word':text,'conf':conf,'start':start,'end':end}]}).encode()
    lib.vosk_recognizer_final_result=fixtures.Fn(lambda handle:doc)
    with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib):stt=VoskSTT(*assets,short_stop=True)
    self.assertIs(stt.short_stop(Audio(bytes(64000))),expected);self.assertEqual(calls,['recognizer_free']);stt.close()
 def test_disabled_or_oversized_gate_does_not_create_recognizer(self):
  fixture=fixtures.VoskTests()
  with tempfile.TemporaryDirectory() as d:
   assets=fixture.assets(d);lib,calls=fixture.fake()
   with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib):stt=VoskSTT(*assets)
   self.assertFalse(stt.short_stop(Audio(bytes(64000))));stt.close()
  with tempfile.TemporaryDirectory() as d:
   assets=fixture.assets(d);lib,calls=fixture.fake();created=[]
   lib.vosk_recognizer_new_grm=fixtures.Fn(lambda *args:created.append(1) or 3);lib.vosk_recognizer_set_words=fixtures.Fn(lambda *args:None)
   with patch('steve.vosk_stt.ctypes.CDLL',return_value=lib):stt=VoskSTT(*assets,short_stop=True)
   self.assertFalse(stt.short_stop(Audio(bytes(96000))));self.assertEqual(created,[]);stt.close()

 def test_numeric_diagnostic_distinguishes_eligibility_from_rejection(self):
  class STT:
   local_only=True
   text='что'
   accepted=False
   def transcribe(self,a):return self.text
   def short_stop(self,a):return self.accepted
  stt=STT();s=SpeechFilteredSTT(stt,lambda a:True,short_stop=True);a=Audio(bytes(64000))
  s.transcribe_in_dialogue(a);self.assertEqual(s.last_short_stop_code,1)
  stt.accepted=True;s.transcribe_in_dialogue(a);self.assertEqual(s.last_short_stop_code,2)
  stt.text='стоп';s.transcribe_in_dialogue(a);self.assertEqual(s.last_short_stop_code,3)
  stt.text='это что';s.transcribe_in_dialogue(a);self.assertEqual(s.last_short_stop_code,5)
  s.transcribe_in_dialogue(Audio(bytes(96000)));self.assertEqual(s.last_short_stop_code,4)
  s.transcribe(a);self.assertEqual(s.last_short_stop_code,0)
