"""Host-only contract tests for an unconnected playback-interruption candidate."""
import contextlib
import importlib
import importlib.util
import io
import threading
import unittest

from steve.core import Audio


class LocalSTT:
 local_only=True
 def __init__(self,text='стоп'):
  self.text=text;self.calls=[]
 def transcribe(self,audio):
  self.calls.append(audio);return self.text


class PlaybackInterruptTests(unittest.TestCase):
 def setUp(self):
  self.assertIsNotNone(importlib.util.find_spec('steve.interruption'),
                       'The dormant interruption gate is required')
  self.Gate=importlib.import_module('steve.interruption').PlaybackInterruptGate
  self.audio=Audio(bytes(320))

 def gate(self,text='стоп',cancel=None,stt=None,lock=None):
  calls=[]
  if cancel is None:cancel=lambda token,generation:calls.append((token,generation)) or True
  gate=self.Gate(stt or LocalSTT(text),cancel,lock=lock)
  gate.set_muted(False)
  return gate,calls

 def audible(self,gate,token=1,generation=7):
  self.assertIs(gate.begin_output(token,generation),True)
  self.assertIs(gate.acknowledge_start(token),True)

 def blocked_recognition(self,gate,token=1):
  started=threading.Event();release=threading.Event();results=[]
  class STT:
   local_only=True
   def transcribe(self,audio):
    started.set()
    if not release.wait(2):raise RuntimeError('test_release_timeout')
    return 'стоп'
  gate.stt=STT()
  thread=threading.Thread(target=lambda:results.append(gate.process(token,self.audio)))
  thread.start();self.assertTrue(started.wait(1))
  self.addCleanup(lambda:(release.set(),thread.join(2)))
  return release,thread,results

 def test_only_local_recognizer_and_explicit_muted_state_are_allowed(self):
  for stt in (object(),type('Remote',(),{'local_only':False})()):
   with self.assertRaisesRegex(ValueError,'local_STT_required'):self.Gate(stt,lambda *a:True)
  gate=self.Gate(LocalSTT(),lambda *a:True)
  self.assertIs(gate.begin_output(1,0),False)
  gate.set_muted(False);self.assertIs(gate.begin_output(1,0),True)
  with self.assertRaises(ValueError):gate.set_muted(None)
  for keyword in ('','два слова','x'*33):
   with self.assertRaises(ValueError):self.Gate(LocalSTT(),lambda *a:True,keyword=keyword)

 def test_output_identity_is_bounded_monotonic_and_requires_start_ack(self):
  gate,calls=self.gate()
  for token,generation in ((0,0),(-1,0),(2**31,0),(True,0),(1,-1),(1,False)):
   self.assertIs(gate.begin_output(token,generation),False)
  self.assertIs(gate.begin_output(1,0),True)
  self.assertEqual(gate.process(1,self.audio),'ignored')
  self.assertEqual(gate.stt.calls,[])
  self.assertIs(gate.acknowledge_start(2),False)
  self.assertIs(gate.begin_output(2,0),False)
  self.assertIs(gate.finish_output(1),True)
  self.assertIs(gate.begin_output(1,0),False)
  self.assertIs(gate.begin_output(2,0),True)
  self.assertIs(gate.acknowledge_start(1),False)
  self.assertEqual(calls,[])

 def test_silence_noise_and_noncommands_leave_playback_running(self):
  for text in ('','[шум]','не стоп','что значит стоп','скажи стоп','Саймон расскажи шутку'):
   gate,calls=self.gate(text);self.audible(gate)
   self.assertEqual(gate.process(1,self.audio),'not_stop')
   self.assertEqual(calls,[])
   self.assertIs(gate.begin_output(2,8),False)
   self.assertIs(gate.finish_output(1),True)

 def test_stop_is_local_and_accepts_only_a_leading_keyword(self):
  for text in ('стоп','ну стоп','Саймон, стоп пожалуйста'):
   gate,calls=self.gate(text);self.audible(gate)
   self.assertEqual(gate.process(1,self.audio),'cancel_pending')
   self.assertEqual(calls,[(1,7)])
  for text in ('эй Саймон стоп','«Саймон стоп»','[Саймон] стоп','Саймонов стоп'):
   gate,calls=self.gate(text);self.audible(gate)
   self.assertEqual(gate.process(1,self.audio),'not_stop');self.assertEqual(calls,[])

 def test_cancel_ack_barrier_blocks_new_output_and_duplicate_clips(self):
  gate,calls=self.gate();self.audible(gate)
  self.assertEqual(gate.process(1,self.audio),'cancel_pending')
  self.assertIs(gate.begin_output(2,8),False)
  self.assertIs(gate.finish_output(1),False)
  self.assertEqual(gate.process(1,self.audio),'ignored')
  self.assertIs(gate.acknowledge_cancel(2),False)
  self.assertIs(gate.acknowledge_cancel(1),True)
  self.assertIs(gate.begin_output(2,8),True)
  self.assertIs(gate.acknowledge_cancel(1),False)
  self.assertIs(gate.acknowledge_start(2),True)
  self.assertEqual(calls,[(1,7)])

 def test_false_cancel_callback_keeps_ack_barrier_across_mute_cycle(self):
  gate,_=self.gate(cancel=lambda *a:False);self.audible(gate)
  self.assertEqual(gate.process(1,self.audio),'cancel_error')
  gate.set_muted(True);gate.set_muted(False)
  self.assertIs(gate.begin_output(2,8),False)
  self.assertIs(gate.acknowledge_cancel(1),True)
  self.assertIs(gate.begin_output(2,8),True)
  self.assertIs(gate.acknowledge_cancel(1),False)

 def test_nontrue_cancel_result_requires_native_ack_before_new_output(self):
  for result in (False,None,1,'true'):
   with self.subTest(result=result):
    gate,_=self.gate(cancel=lambda *a:result);self.audible(gate)
    status=gate.process(1,self.audio)
    self.assertIs(gate.begin_output(2,8),False)
    self.assertEqual(status,'cancel_error')
    self.assertIs(gate.finish_output(1),False)
    self.assertIs(gate.acknowledge_cancel(1),True)
    self.assertIs(gate.begin_output(2,8),True)

 def test_finish_during_stt_discards_result_and_cannot_stop_next_output(self):
  lock=threading.RLock();gate,calls=self.gate(lock=lock);self.audible(gate)
  release,thread,results=self.blocked_recognition(gate)
  self.assertTrue(lock.acquire(timeout=.2),'STT must run outside the output lock')
  lock.release()
  self.assertIs(gate.finish_output(1),True)
  self.audible(gate,2,8)
  self.assertIs(gate.finish_output(1),False)
  release.set();thread.join(1);self.assertFalse(thread.is_alive())
  self.assertEqual(results,['ignored']);self.assertEqual(calls,[])
  self.assertEqual(gate.process(1,self.audio),'ignored')

 def test_mute_unmute_during_stt_never_revives_old_output(self):
  gate,calls=self.gate();self.audible(gate)
  release,thread,results=self.blocked_recognition(gate)
  gate.set_muted(True);gate.set_muted(False)
  self.assertIs(gate.acknowledge_start(1),False)
  self.audible(gate,2,8)
  release.set();thread.join(1);self.assertFalse(thread.is_alive())
  self.assertEqual(results,['ignored']);self.assertEqual(calls,[])

 def test_duplicate_clips_are_dropped_without_queueing_another_stt(self):
  gate,calls=self.gate();self.audible(gate)
  release,thread,results=self.blocked_recognition(gate)
  for _ in range(100):self.assertEqual(gate.process(1,self.audio),'ignored')
  release.set();thread.join(1);self.assertFalse(thread.is_alive())
  self.assertEqual(results,['cancel_pending']);self.assertEqual(calls,[(1,7)])

 def test_dialogue_stt_is_preferred_and_busy_or_failed_stt_is_sanitized(self):
  class STT(LocalSTT):
   def transcribe(self,audio):raise AssertionError('dialogue_path_required')
   def transcribe_in_dialogue(self,audio):return 'стоп'
  gate,calls=self.gate(stt=STT());self.audible(gate)
  self.assertEqual(gate.process(1,self.audio),'cancel_pending');self.assertEqual(calls,[(1,7)])
  class FailedSTT(LocalSTT):
   def transcribe(self,audio):raise RuntimeError('private transcript/key')
  gate,calls=self.gate(stt=FailedSTT());self.audible(gate)
  out=io.StringIO()
  with contextlib.redirect_stdout(out),contextlib.redirect_stderr(out):
   self.assertEqual(gate.process(1,self.audio),'stt_error')
  self.assertEqual(out.getvalue(),'');self.assertEqual(calls,[])
  self.assertIs(gate.finish_output(1),True)

 def test_dialogue_recognizer_does_not_require_unused_plain_transcribe(self):
  class STT:
   local_only=True
   def transcribe_in_dialogue(self,audio):return 'стоп'
  gate,calls=self.gate(stt=STT());self.audible(gate)
  self.assertEqual(gate.process(1,self.audio),'cancel_pending')
  self.assertEqual(calls,[(1,7)])

 def test_callback_exception_is_sanitized_and_retains_uncertain_cancel_barrier(self):
  def cancel(*args):raise RuntimeError('private transcript/key')
  gate,_=self.gate(cancel=cancel);self.audible(gate)
  out=io.StringIO()
  with contextlib.redirect_stdout(out),contextlib.redirect_stderr(out):
   self.assertEqual(gate.process(1,self.audio),'cancel_error')
  self.assertEqual(out.getvalue(),'')
  self.assertIs(gate.begin_output(2,8),False)
  self.assertIs(gate.acknowledge_cancel(1),True)
  self.assertIs(gate.begin_output(2,8),True)

 def test_mute_does_not_drop_an_existing_cancel_ack_barrier(self):
  gate,_=self.gate();self.audible(gate)
  self.assertEqual(gate.process(1,self.audio),'cancel_pending')
  gate.set_muted(True);gate.set_muted(False)
  self.assertIs(gate.begin_output(2,8),False)
  self.assertIs(gate.acknowledge_cancel(1),True)
  self.assertIs(gate.begin_output(2,8),True)

 def test_cancel_callback_uses_shared_reentrant_output_lock(self):
  lock=threading.RLock();seen=[];holder={}
  def cancel(token,generation):
   owned=[]
   def probe():
    acquired=lock.acquire(blocking=False);owned.append(acquired)
    if acquired:lock.release()
   probe_thread=threading.Thread(target=probe);probe_thread.start();probe_thread.join(1)
   seen.extend(owned)
   self.assertIs(holder['gate'].begin_output(2,8),False)
   return True
  gate,_=self.gate(cancel=cancel,lock=lock);holder['gate']=gate;self.audible(gate)
  self.assertEqual(gate.process(1,self.audio),'cancel_pending')
  self.assertEqual(seen,[False])
