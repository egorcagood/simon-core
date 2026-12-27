from pathlib import Path
import subprocess,tempfile,unittest

class CaptureStatsTests(unittest.TestCase):
 def test_channels_signed_extremes_blocking_and_reset(self):
  root=Path(__file__).resolve().parents[1]
  source=r'''
#include "capture_stats.h"
int main(void){
 struct steve_capture_stats s={0};
 for(int i=0;i<48000;i++)steve_capture_stats_add(&s,(i%2)?-1000:1000,-32768,i%2);
 if(s.samples!=48000 || s.blocked!=24000 || steve_capture_rms(s.energy[0],s.samples)!=1000 || steve_capture_rms(s.energy[1],s.samples)!=32768 || s.peak[1]!=32768)return 1;
 steve_capture_stats_reset(&s);
 if(s.samples || s.energy[0] || s.energy[1] || s.peak[0] || s.blocked || steve_capture_rms(0,0))return 2;
 return 0;
}
'''
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'check.c').write_text(source)
   c=subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(root/'device'),str(p/'check.c'),'-lm','-o',str(p/'check')],capture_output=True)
   self.assertEqual(c.returncode,0,c.stderr.decode())
   self.assertEqual(subprocess.run([str(p/'check')]).returncode,0)
