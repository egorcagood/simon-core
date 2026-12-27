import io,unittest
from unittest.mock import patch
from steve.core import Audio
from steve.stream import SpeechSession,FrameReader,encode_frame

class FollowupTests(unittest.TestCase):
 def session(self,texts):
  calls=[];it=iter(texts)
  class STT:
   local_only=True
   def transcribe(self,a):return next(it)
  class TTS:
   def synthesize(self,t):calls.append('tts');return Audio(bytes(320))
  class LLM:
   def reply(self,t):calls.append('llm');return 'Ответ'
  def build():calls.append('key');return LLM()
  s=SpeechSession(STT(),build,TTS(),lambda a:calls.append('play'),prefix_only=True,followup_seconds=8,prompt_question=lambda:calls.append('cue'))
  old_cue=s.prompt_question
  def cue():old_cue();s.acknowledge_prompt()
  s.prompt_question=cue;s.set_muted(False);return s,calls
 def test_name_only_is_free_and_next_question_is_accepted_once(self):
  s,calls=self.session(['Саймон','что делаешь','ещё вопрос'])
  with patch('steve.stream.time.monotonic',return_value=10):
   self.assertEqual(s.process(Audio(bytes(320))),'listening');self.assertEqual(calls,['cue'])
   self.assertEqual(s.process(Audio(bytes(320))),'ok');self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
  self.assertEqual(calls,['cue','key','llm','tts','play'])
 def test_timeout_and_mute_cycle_and_disconnect_close_window(self):
  for reason in ['timeout','mute','disconnect']:
   s,calls=self.session(['Саймон','что делаешь'])
   with patch('steve.stream.time.monotonic',return_value=10):self.assertEqual(s.process(Audio(bytes(320))),'listening')
   if reason=='mute':s.set_muted(True);s.set_muted(False)
   if reason=='disconnect':s.disconnect()
   with patch('steve.stream.time.monotonic',return_value=19):self.assertIn(s.process(Audio(bytes(320))),('no_wake','muted_or_disconnected'))
   self.assertEqual(calls,['cue'])
 def test_silence_does_not_consume_window_but_pending_volume_stays_free(self):
  s,calls=self.session(['Саймон','','тише']);s.control=lambda step:calls.append(step)
  with patch('steve.stream.time.monotonic',return_value=10):
   self.assertEqual(s.process(Audio(bytes(320))),'listening');self.assertEqual(s.process(Audio(bytes(320))),'no_wake');self.assertEqual(s.process(Audio(bytes(320))),'control')
  self.assertEqual(calls,['cue',-10])
 def test_uninvited_question_never_constructs_client_and_combined_phrase_works(self):
  s,calls=self.session(['что делаешь','Саймон что делаешь'])
  self.assertEqual(s.process(Audio(bytes(320))),'no_wake');self.assertEqual(calls,[])
  self.assertEqual(s.process(Audio(bytes(320))),'ok');self.assertEqual(calls,['key','llm','tts','play'])
 def test_local_listening_cue_frame_has_no_audio_or_volume_payload(self):
  self.assertEqual(FrameReader(io.BytesIO(encode_frame(7,b''))).read(),(7,b''))
 def test_failed_cue_or_mute_during_cue_does_not_leave_a_wait_window(self):
  for failure in ['error','mute']:
   s,calls=self.session(['Саймон','что делаешь'])
   def cue():
    if failure=='error':raise OSError('closed')
    s.set_muted(True);s.set_muted(False)
   s.prompt_question=cue
   with patch('steve.stream.time.monotonic',return_value=10):
    self.assertIn(s.process(Audio(bytes(320))),('error','cancelled'))
    self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
   self.assertEqual(calls,[])
 def test_question_arriving_before_deadline_can_finish_STT_after_deadline(self):
  s,calls=self.session(['Саймон','что делаешь'])
  with patch('steve.stream.time.monotonic',return_value=10):s.process(Audio(bytes(320)))
  old=s.stt.transcribe
  def slow(a):
   with patch('steve.stream.time.monotonic',return_value=22):return old(a)
  s.stt.transcribe=slow
  with patch('steve.stream.time.monotonic',return_value=17):self.assertEqual(s.process(Audio(bytes(320))),'ok')

 def test_question_started_inside_window_may_arrive_after_capture_finishes(self):
  s,calls=self.session(['Саймон','что делаешь'])
  with patch('steve.stream.time.monotonic',return_value=10):s.process(Audio(bytes(320)))
  with patch('steve.stream.time.monotonic',return_value=16):s.mark_utterance_start()
  with patch('steve.stream.time.monotonic',return_value=19):self.assertEqual(s.process(Audio(bytes(96000))),'ok')
  self.assertEqual(calls,['cue','key','llm','tts','play'])
 def test_unsolicited_ack_late_onset_and_stale_onset_never_open_or_extend_window(self):
  s,calls=self.session(['без имени'])
  s.acknowledge_prompt();self.assertEqual(s.process(Audio(bytes(320))),'no_wake');self.assertEqual(calls,[])
  for onset,arrival in [(19,20),(16,40)]:
   s,calls=self.session(['Саймон','без имени'])
   with patch('steve.stream.time.monotonic',return_value=10):s.process(Audio(bytes(320)))
   with patch('steve.stream.time.monotonic',return_value=onset):s.mark_utterance_start()
   with patch('steve.stream.time.monotonic',return_value=arrival):self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
   self.assertEqual(calls,['cue'])
 def test_non_speech_markers_do_not_spend_or_consume_window(self):
  for marker in ['[шум]','[BLANK_AUDIO]','(тишина)']:
   s,calls=self.session(['Саймон',marker,'что делаешь'])
   with patch('steve.stream.time.monotonic',return_value=10):
    self.assertEqual(s.process(Audio(bytes(320))),'listening');self.assertEqual(s.process(Audio(bytes(320))),'no_wake');self.assertEqual(calls,['cue']);self.assertEqual(s.process(Audio(bytes(320))),'ok')
 def test_no_question_admitted_before_cue_ack_and_late_ack_expires(self):
  s,calls=self.session(['Саймон','до сигнала','после сигнала']);s.prompt_question=lambda:calls.append('cue')
  with patch('steve.stream.time.monotonic',return_value=10):
   self.assertEqual(s.process(Audio(bytes(320))),'listening');self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
  with patch('steve.stream.time.monotonic',return_value=16):
   s.acknowledge_prompt();self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
  self.assertEqual(calls,['cue'])
 def test_control_metadata_frames_have_no_payload(self):
  from steve.stream import WireError
  for kind in (8,9):
   self.assertEqual(FrameReader(io.BytesIO(encode_frame(kind,b''))).read(),(kind,b''))
   with self.assertRaises(WireError):encode_frame(kind,b'\1')
 def test_only_actual_admitted_question_uses_dialogue_STT_path(self):
  from steve.speech_gate import SpeechFilteredSTT
  s,calls=self.session(['Саймон','проверка громкости','проверка громкости'])
  wrapped=SpeechFilteredSTT(s.stt,lambda a:True);s.stt=wrapped
  with patch('steve.stream.time.monotonic',return_value=10):self.assertEqual(s.process(Audio(bytes(320))),'listening')
  wrapped.classify=lambda a:False
  with patch('steve.stream.time.monotonic',return_value=12):self.assertEqual(s.process(Audio(bytes(320))),'sound_check')
  with patch('steve.stream.time.monotonic',return_value=30):self.assertEqual(s.process(Audio(bytes(320))),'no_wake')
