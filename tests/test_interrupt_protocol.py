import io,unittest
from steve.stream import FrameReader,encode_frame,WireError

class InterruptProtocolTests(unittest.TestCase):
 def test_negotiation_is_explicit_and_legacy_frames_are_unchanged(self):
  from steve.interrupt import InterruptState
  s=InterruptState(False)
  self.assertEqual(s.output(4,b'\1'),(4,b'\1'))
  with self.assertRaises(ValueError):s.negotiate()
  s=InterruptState(True);self.assertFalse(s.negotiated)
  s.negotiate();self.assertTrue(s.negotiated)
  with self.assertRaises(ValueError):s.negotiate()
 def test_cancel_latches_before_old_provider_can_emit_and_ack_is_scoped(self):
  from steve.interrupt import InterruptState
  s=InterruptState(True);s.negotiate();first=s.begin();s.bind(first)
  self.assertEqual(s.output(5,bytes(2)),(24,first.to_bytes(4,'big')+b'\5'+bytes(2)))
  self.assertTrue(s.cancel(first));self.assertIsNone(s.output(5,bytes(2)))
  self.assertIsNone(s.output(7,b''));self.assertIsNone(s.output(4,b'\0'))
  with self.assertRaises(ValueError):s.begin()
  with self.assertRaises(ValueError):s.complete_cancel(first+1,lambda k,p:True)
  seen=[];s.complete_cancel(first,lambda k,p:seen.append((k,p)) or True)
  self.assertEqual(seen,[(23,first.to_bytes(4,'big'))]);self.assertFalse(s.pending)
  second=s.begin();self.assertGreater(second,first)
  self.assertIsNone(s.output(5,bytes(2))) # old thread binding stays cancelled
  s.bind(second);self.assertIsNotNone(s.output(5,bytes(2)))
  self.assertFalse(s.cancel(first));self.assertIsNotNone(s.output(5,bytes(2)))
 def test_failed_ack_cannot_open_barrier_and_future_cancel_is_rejected(self):
  from steve.interrupt import InterruptState
  s=InterruptState(True);s.negotiate();t=s.begin();s.cancel(t)
  with self.assertRaises(ValueError):s.complete_cancel(t,lambda k,p:False)
  self.assertTrue(s.pending)
  with self.assertRaises(ValueError):s.cancel(t+1)
 def test_new_protocol_frames_round_trip_and_are_bounded(self):
  for k,p in [(20,b'\2'),(21,b'\0\0\0\1'),(22,b'\0\0\0\1'),(23,b'\0\0\0\1'),(24,b'\0\0\0\1\5'+bytes(480000))]:
   self.assertEqual(FrameReader(io.BytesIO(encode_frame(k,p))).read(),(k,p))
  for k,p in [(20,b'\1'),(21,bytes(4)),(22,b'\x80\0\0\0'),(24,b'\0\0\0\1\1'+bytes(2)),(24,b'\0\0\0\1\5'+bytes(480002))]:
   with self.assertRaises(WireError):encode_frame(k,p)
 def test_new_input_waits_for_ack_publication_to_finish(self):
  from steve.interrupt import InterruptState
  import threading
  s=InterruptState(True);s.negotiate();token=s.begin();s.cancel(token)
  sent=threading.Event();release=threading.Event();read=threading.Event();observed=[]
  def send(k,p):sent.set();release.wait(2);return True
  ack=threading.Thread(target=lambda:s.complete_cancel(token,send));ack.start();self.assertTrue(sent.wait(1))
  reader=threading.Thread(target=lambda:(observed.append(s.pending),read.set()));reader.start()
  try:self.assertFalse(read.wait(.05),'new input saw a half-published ACK')
  finally:release.set();ack.join(2);reader.join(2)
  self.assertEqual(observed,[False])
