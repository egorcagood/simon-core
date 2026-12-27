import json,unittest
from unittest.mock import patch
from steve.core import Audio
from steve.stream import SpeechSession,encode_frame,FrameReader
import io

class DialogueContinuationTests(unittest.TestCase):
 def session(self,texts,seconds=1):
  it=iter(texts);calls=[];requests=[]
  class STT:
   local_only=True
   def transcribe(self,a):return next(it)
  class TTS:
   def synthesize(self,t):calls.append('tts');return Audio(bytes(seconds*32000))
  class LLM:
   def reply(self,t):requests.append(t);return 'Всё хорошо'
  s=SpeechSession(STT(),lambda:LLM(),TTS(),lambda a:calls.append('play'),prefix_only=True,followup_seconds=8,post_reply_followup=True,prompt_question=lambda:calls.append('cue'),close_dialogue=lambda:calls.append('close'))
  s.set_muted(False);return s,calls,requests
 def test_next_question_requires_actual_cue_ack_then_contains_previous_reply(self):
  s,c,r=self.session(['Саймон как дела','рано','а почему'])
  with patch('steve.stream.time.monotonic',return_value=10):
   self.assertEqual(s.process(Audio(bytes(320))),'ok');self.assertEqual(c,['tts','play','cue'])
   self.assertEqual(s.process(Audio(bytes(320))),'no_wake');self.assertEqual(len(r),1)
  with patch('steve.stream.time.monotonic',return_value=12):s.acknowledge_prompt()
  with patch('steve.stream.time.monotonic',return_value=13):self.assertEqual(s.process(Audio(bytes(320))),'ok')
  context=json.loads(r[1]);self.assertEqual(context['current_question'],'а почему');self.assertEqual(context['recent_dialogue'],[{'user':'Саймон как дела','assistant':'Всё хорошо'}])
 def test_long_output_ack_deadline_includes_physical_playback(self):
  s,c,r=self.session(['Саймон привет','как дела'],seconds=10)
  with patch('steve.stream.time.monotonic',return_value=10):self.assertEqual(s.process(Audio(bytes(320))),'ok')
  with patch('steve.stream.time.monotonic',return_value=21):s.acknowledge_prompt()
  with patch('steve.stream.time.monotonic',return_value=22):self.assertEqual(s.process(Audio(bytes(320))),'ok')
 def test_stop_is_free_closes_window_and_erases_context(self):
  s,c,r=self.session(['Саймон привет','стоп','ещё','Саймон новый вопрос'])
  with patch('steve.stream.time.monotonic',return_value=10):
   s.process(Audio(bytes(320)));s.acknowledge_prompt();self.assertEqual(s.process(Audio(bytes(320))),'stopped')
   self.assertEqual(c,['tts','play','cue','close']);self.assertEqual(len(r),1)
   self.assertEqual(s.process(Audio(bytes(320))),'no_wake');self.assertEqual(s.process(Audio(bytes(320))),'ok')
  self.assertEqual(r[-1],'Саймон новый вопрос')
 def test_timeout_mute_disconnect_never_reuse_context(self):
  for reason in ['timeout','mute','disconnect']:
   s,c,r=self.session(['Саймон привет','Саймон новый вопрос'])
   with patch('steve.stream.time.monotonic',return_value=10):s.process(Audio(bytes(320)));s.acknowledge_prompt()
   if reason=='mute':s.set_muted(True);s.set_muted(False)
   if reason=='disconnect':s.disconnect()
   with patch('steve.stream.time.monotonic',return_value=20):s.process(Audio(bytes(320)))
   if reason=='disconnect':self.assertEqual(len(r),1)
   else:self.assertEqual(r[-1],'Саймон новый вопрос')
 def test_silence_never_renews_window_and_context_input_stays_bounded(self):
  s,c,r=self.session(['Саймон привет','','Саймон '+('а'*3990)])
  with patch('steve.stream.time.monotonic',return_value=10):s.process(Audio(bytes(320)));s.acknowledge_prompt()
  with patch('steve.stream.time.monotonic',return_value=17):self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
  with patch('steve.stream.time.monotonic',return_value=19):self.assertEqual(s.process(Audio(bytes(320))),'ok')
  self.assertEqual(c,['tts','play','cue','close','tts','play','cue'])
  self.assertLessEqual(len(r[-1]),4000)
 def test_failed_play_cannot_arm_followup(self):
  s,c,r=self.session(['Саймон привет','как дела'])
  s.play=lambda a:(_ for _ in ()).throw(OSError())
  with patch('steve.stream.time.monotonic',return_value=10):
   self.assertEqual(s.process(Audio(bytes(320))),'error');s.acknowledge_prompt();self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
  self.assertEqual(c,['tts'])
 def test_close_window_control_is_fixed_schema(self):
  self.assertEqual(FrameReader(io.BytesIO(encode_frame(4,b'\4'))).read(),(4,b'\4'))

 def test_budget_error_clears_retained_pairs_and_heartbeat_expires_idle_context(self):
  from steve.budget import BudgetDenied
  s,c,r=self.session(['Саймон привет','ещё'])
  with patch('steve.stream.time.monotonic',return_value=10):s.process(Audio(bytes(320)));s.acknowledge_prompt()
  with patch('steve.stream.time.monotonic',return_value=19):s.expire_context()
  self.assertEqual(s._dialogue,[])
  s,c,r=self.session(['Саймон привет','ещё'])
  with patch('steve.stream.time.monotonic',return_value=10):
   s.process(Audio(bytes(320)));s.acknowledge_prompt()
   s.llm_factory=lambda:(_ for _ in ()).throw(BudgetDenied('limit'))
   self.assertEqual(s.process(Audio(bytes(320))),'budget_denied');self.assertEqual(s._dialogue,[])

 def test_heartbeat_during_in_window_utterance_keeps_context_until_PCM(self):
  s,c,r=self.session(['Саймон привет','почему'])
  with patch('steve.stream.time.monotonic',return_value=10):s.process(Audio(bytes(320)));s.acknowledge_prompt()
  with patch('steve.stream.time.monotonic',return_value=17):s.mark_utterance_start()
  with patch('steve.stream.time.monotonic',return_value=20):s.expire_context()
  with patch('steve.stream.time.monotonic',return_value=22):self.assertEqual(s.process(Audio(bytes(320))),'ok')
  self.assertEqual(json.loads(r[-1])['recent_dialogue'][0]['assistant'],'Всё хорошо')

 def test_stop_outside_window_blocks_unnamed_controls_until_fresh_name(self):
  s,c,r=self.session(['стоп','громче','обычный вопрос','Саймон','громче'])
  s.control=lambda step:c.append(step)
  with patch('steve.stream.time.monotonic',return_value=10):
   self.assertEqual(s.process(Audio(bytes(320))),'stopped')
   s.acknowledge_prompt() # stale ACK cannot reopen stopped conversation
   self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
   self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
   self.assertEqual(r,[]);self.assertEqual(c,['close'])
   self.assertEqual(s.process(Audio(bytes(320))),'listening');s.acknowledge_prompt()
   self.assertEqual(s.process(Audio(bytes(320))),'control');self.assertEqual(c[-1],10)

 def test_stop_clears_pending_reply_cue_and_survives_mute_cycle(self):
  s,c,r=self.session(['Саймон привет','стоп','громче','Саймон новый вопрос'])
  s.control=lambda step:c.append(step)
  with patch('steve.stream.time.monotonic',return_value=10):
   self.assertEqual(s.process(Audio(bytes(320))),'ok')
   # Stop is accepted even before ACK of the previous answer cue.
   self.assertEqual(s.process(Audio(bytes(320))),'stopped')
   s.set_muted(True);s.set_muted(False);s.acknowledge_prompt()
   self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
   self.assertEqual(s.process(Audio(bytes(320))),'ok')
  self.assertEqual(r[-1],'Саймон новый вопрос')

 def test_fresh_connection_can_require_name_without_disabling_physical_controls(self):
  class STT:
   local_only=True
   text='тише'
   def transcribe(self,a):return self.text
  stt=STT();steps=[]
  s=SpeechSession(stt,lambda:self.fail('paid'),None,lambda a:None,
                  prefix_only=True,control=steps.append,require_name=True)
  s.set_muted(False)
  self.assertEqual(s.process(Audio(bytes(320))),'no_wake');self.assertEqual(steps,[])
  stt.text='Саймон тише';self.assertEqual(s.process(Audio(bytes(320))),'control')
  stt.text='громче';self.assertEqual(s.process(Audio(bytes(320))),'control')
  self.assertEqual(steps,[-10,10])

 def test_cancelled_name_during_mute_cycle_cannot_release_stop_gate(self):
  s,c,r=self.session(['стоп']);s.control=lambda step:c.append(step)
  self.assertEqual(s.process(Audio(bytes(320))),'stopped')
  class RacingSTT:
   local_only=True
   text='Саймон громче'
   race=True
   def transcribe(self,a):return self.text
   @property
   def last_classification(self):
    if self.race:
     self.race=False;s.set_muted(True);s.set_muted(False)
    return True
  stt=RacingSTT();s.stt=stt
  self.assertEqual(s.process(Audio(bytes(320))),'cancelled')
  stt.text='громче'
  self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
  self.assertEqual(c,['close']);self.assertEqual(r,[])

 def test_polite_stop_variants_never_reach_model_or_reopen_followup(self):
  for command in ('ну стоп','да стоп','стоп стоп','ну всё стоп пожалуйста'):
   s,c,r=self.session(['Саймон',command,'громче','Саймон'])
   s.control=lambda step:c.append(step)
   with patch('steve.stream.time.monotonic',return_value=10):
    self.assertEqual(s.process(Audio(bytes(320))),'listening');s.acknowledge_prompt()
    self.assertEqual(s.process(Audio(bytes(320))),'stopped')
    self.assertTrue(s.last_wake_diagnostic['stop_intent'])
    self.assertTrue(s.last_wake_diagnostic['stop_word_present'])
    self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
    self.assertEqual(s.process(Audio(bytes(320))),'listening')
   self.assertEqual(r,[]);self.assertNotIn('tts',c)
