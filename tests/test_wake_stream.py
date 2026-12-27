import unittest,threading,json
from steve.providers import ProviderError
class WakeStreamTests(unittest.TestCase):
 def test_stable_name_before_utterance_endpoint_and_no_duplicate(self):
  from steve.wake_stream import StreamingWakeGate
  class Decoder:
   def __init__(self):self.frames=0;self.closed=False
   def feed(self,frame):self.frames+=1;return 'саймон' if self.frames>=20 else ''
   def close(self):self.closed=True
  d=Decoder();gate=StreamingWakeGate(d);detected=[]
  for i in range(40):
   if gate.feed(bytes(640)):detected.append((i+1)*20)
  self.assertEqual(detected,[500]);self.assertTrue(d.closed)
 def test_unknown_transient_and_other_phrase_do_not_wake(self):
  from steve.wake_stream import StreamingWakeGate
  for text in ('сами','сам','саймон привет','[unk]','саймона','что значит саймон'):
   class Decoder:
    def feed(self,frame):return text
    def close(self):pass
   gate=StreamingWakeGate(Decoder())
   self.assertFalse(any(gate.feed(bytes(640)) for _ in range(150)))
 def test_cancel_format_and_three_second_bound_close_decoder(self):
  from steve.wake_stream import StreamingWakeGate
  for reason in ('mute','invalid','bound','error'):
   closed=[]
   class Decoder:
    def feed(self,frame):
     if reason=='error':raise ValueError('private')
     return ''
    def close(self):closed.append(True)
   gate=StreamingWakeGate(Decoder(),active=lambda:reason!='mute')
   for _ in range(150):self.assertFalse(gate.feed(b'x' if reason=='invalid' else bytes(640)))
   self.assertEqual(closed,[True])
 def test_native_context_releases_owned_lock_and_sanitizes_invalid_document(self):
  from steve.wake_stream import native_wake_decoder
  from types import SimpleNamespace
  class Function:
   def __init__(self,call):self.call=call
   def __call__(self,*args):return self.call(*args)
  freed=[]
  lib=SimpleNamespace(vosk_recognizer_new_grm=Function(lambda *a:7),vosk_recognizer_set_words=Function(lambda *a:None),vosk_recognizer_free=Function(freed.append),vosk_recognizer_accept_waveform=Function(lambda *a:0),vosk_recognizer_partial_result=Function(lambda *a:b'{"partial":"'+ 'саймон'.encode()+b'"}'),vosk_recognizer_result=Function(lambda *a:b'{}'))
  owner=SimpleNamespace(_lock=threading.Lock(),_model=1,_lib=lib,_release_heap=lambda:None)
  with native_wake_decoder(owner) as decoder:
   out=[decoder.feed(bytes(640)) for _ in range(5)];self.assertEqual(out[-1],'саймон');self.assertTrue(owner._lock.locked())
  self.assertFalse(owner._lock.locked());self.assertEqual(freed,[7])
  lib.vosk_recognizer_partial_result=Function(lambda *a:b'not json')
  with self.assertRaises(ProviderError):
   with native_wake_decoder(owner) as decoder:
    for _ in range(5):decoder.feed(bytes(640))
  self.assertFalse(owner._lock.locked());self.assertEqual(freed,[7,7])
 def test_cancel_during_decode_never_emits_a_wake(self):
  from steve.wake_stream import StreamingWakeGate
  active=[True];closed=[]
  class Decoder:
   def __init__(self):self.frames=0
   def feed(self,frame):
    self.frames+=1
    if self.frames==16:active[0]=False
    return 'саймон'
   def close(self):closed.append(True)
  gate=StreamingWakeGate(Decoder(),active=lambda:active[0])
  self.assertFalse(any(gate.feed(bytes(640)) for _ in range(16)));self.assertEqual(closed,[True])
 def test_transient_name_resets_stability(self):
  from steve.wake_stream import StreamingWakeGate
  class Decoder:
   def __init__(self):self.frames=0
   def feed(self,frame):
    self.frames+=1;return 'сами' if self.frames%5==0 else 'саймон'
   def close(self):pass
  gate=StreamingWakeGate(Decoder());self.assertFalse(any(gate.feed(bytes(640)) for _ in range(150)))
 def test_native_context_busy_or_closed_owner_preserves_lock_ownership(self):
  from steve.wake_stream import native_wake_decoder
  from types import SimpleNamespace
  lock=threading.Lock();owner=SimpleNamespace(_lock=lock,_model=None,_release_heap=lambda:None)
  lock.acquire()
  with self.assertRaises(ProviderError):
   with native_wake_decoder(owner):self.fail('busy owner admitted')
  self.assertTrue(lock.locked());lock.release()
  with self.assertRaises(ProviderError):
   with native_wake_decoder(owner):self.fail('closed model admitted')
  self.assertFalse(lock.locked())
