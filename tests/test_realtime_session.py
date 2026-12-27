import threading,unittest
from types import SimpleNamespace
from steve.stream import SpeechSession
from steve.core import Audio
from steve.config import Settings

class Voice:
 def __init__(self):self.calls=[];self.warms=0;self.invalidated=0
 def prewarm(self,guard):
  if guard():self.warms+=1
 def invalidate(self):self.invalidated+=1
 def reply_with_history(self,text,history,guard):
  self.calls.append((text,history));return 'Восемь.',Audio(bytes(1600))

class RealtimeSessionTests(unittest.TestCase):
 def session(self,texts):
  texts=iter(texts);voice=Voice();played=[];legacy=[]
  stt=SimpleNamespace(local_only=True,transcribe=lambda a:next(texts))
  def factory():legacy.append('llm');return SimpleNamespace(reply=lambda t:'Локальный ответ')
  tts=SimpleNamespace(synthesize=lambda t:legacy.append('tts') or Audio(bytes(320)))
  s=SpeechSession(stt,factory,tts,lambda a:played.append(a),voice_reply=voice,followup_seconds=8,post_reply_followup=True,require_name=True,local_settings=Settings(home_city='Москва'))
  s.prompt_question=s.acknowledge_prompt;s.set_muted(False)
  return s,voice,played,legacy
 def test_whole_audio_bypasses_old_llm_tts_and_keeps_context_until_stop(self):
  s,v,played,legacy=self.session(['Саймон','Сколько будет три плюс пять?','А плюс два?','стоп','как дела'])
  self.assertEqual(s.process(Audio(bytes(320))),'listening');self.assertEqual(v.warms,1)
  self.assertEqual(s.process(Audio(bytes(320))),'ok');self.assertEqual(len(played),1)
  self.assertEqual(s.process(Audio(bytes(320))),'ok');self.assertEqual(v.calls[1][1][1],{'role':'assistant','content':'Восемь.'})
  self.assertEqual(legacy,[]);self.assertIn('voice',s.last_latency_ms)
  self.assertEqual(s.process(Audio(bytes(320))),'stopped');self.assertEqual(s._dialogue,[])
  self.assertEqual(s.process(Audio(bytes(320))),'no_wake');self.assertGreater(v.invalidated,0)
 def test_budget_local_fact_and_controls_do_not_use_voice_model(self):
  s,v,played,legacy=self.session(['Саймон, бюджет','Саймон, который час?','Саймон громче'])
  s.control=lambda x:None
  self.assertEqual(s.process(Audio(bytes(320))),'ok');self.assertEqual(v.calls,[]);self.assertEqual(legacy,['llm','tts'])
  legacy.clear();self.assertEqual(s.process(Audio(bytes(320))),'ok');self.assertEqual(v.calls,[]);self.assertEqual(legacy,['tts'])
  legacy.clear();self.assertEqual(s.process(Audio(bytes(320))),'control');self.assertEqual(v.calls,[]);self.assertEqual(legacy,[])
 def test_stop_invalidates_inflight_whole_audio_before_play_or_history(self):
  s,v,played,legacy=self.session(['Саймон вопрос']);entered=threading.Event();release=threading.Event();result=[]
  def reply(*args):entered.set();release.wait(2);return 'Старый ответ',Audio(bytes(320))
  v.reply_with_history=reply
  t=threading.Thread(target=lambda:result.append(s.process(Audio(bytes(320)))));t.start()
  try:self.assertTrue(entered.wait(1));self.assertTrue(s.stop());s.acknowledge_prompt()
  finally:release.set();t.join(2)
  self.assertEqual(result,['cancelled']);self.assertEqual(played,[]);self.assertEqual(s._dialogue,[])
 def test_hardware_mute_and_disconnect_invalidate_without_next_audio(self):
  s,v,played,legacy=self.session(['Саймон вопрос']);before=v.invalidated;s.set_muted(True)
  self.assertGreater(v.invalidated,before);self.assertEqual(s.process(Audio(bytes(320))),'muted_or_disconnected')
  before=v.invalidated;s.disconnect();self.assertGreater(v.invalidated,before);self.assertEqual(played,[])
 def test_idle_expiry_invalidates_prewarm_without_losing_in_window_context(self):
  from unittest.mock import patch
  s,v,played,legacy=self.session(['Саймон'])
  with patch('steve.stream.time.monotonic',return_value=10):
   self.assertEqual(s.process(Audio(bytes(320))),'listening');before=v.invalidated
  with patch('steve.stream.time.monotonic',return_value=19):s.expire_context()
  self.assertGreater(v.invalidated,before)
 def test_configuration_default_off_and_pin_required_when_enabled(self):
  self.assertFalse(Settings().realtime_reply)
  with self.assertRaises(ValueError):Settings(realtime_reply='yes')
  with self.assertRaises(ValueError):Settings(realtime_reply=True)
  s=Settings(realtime_reply=True,realtime_vendor_dir='/pinned/package',realtime_vendor_sha256='a'*64)
  self.assertTrue(s.realtime_reply)
