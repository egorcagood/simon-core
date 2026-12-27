import struct,tracemalloc,unittest
from steve import stream

class PCMLevelTests(unittest.TestCase):
 def test_full_fifteen_seconds_uses_bounded_auxiliary_memory(self):
  pcm=struct.pack('<h',1234)*240000
  tracemalloc.start()
  try:
   levels=stream.pcm_levels(pcm);_,peak=tracemalloc.get_traced_memory()
  finally:tracemalloc.stop()
  self.assertEqual(levels,{'input_ms':15000,'input_dc':1234,'input_rms':1234,'input_ac_rms':0,'input_peak':1234})
  self.assertLess(peak,256000)
 def test_signed_peak_and_dc_are_distinct(self):
  levels=stream.pcm_levels(struct.pack('<hhhh',-32768,32767,0,0))
  self.assertEqual(levels['input_peak'],32768);self.assertEqual(levels['input_dc'],0)
  self.assertGreater(levels['input_ac_rms'],23000)
