"""Native reply-wide level policy; no device, audio files or providers."""
from pathlib import Path
import subprocess,tempfile,unittest
class ReplyLevelTests(unittest.TestCase):
 def test_reference_persists_until_release_and_gain_is_bounded(self):
  source=r'''
#include <math.h>
#include "volume_control.h"
#include "reply_level.h"
int main(void){
 struct steve_reply_level s={0};struct steve_volume v={.percent=50};
 if(steve_reply_level_observe(&s,16000)!=16000)return 1;
 double first=steve_reply_level_gain(&s,&v);
 if(fabs(first-3276./16000.)>.000001)return 2;
 if(steve_reply_level_observe(&s,8000)!=16000 || steve_reply_level_gain(&s,&v)!=first)return 3;
 if(steve_reply_level_observe(&s,30000)!=30000 || steve_reply_level_gain(&s,&v)>=first)return 4;
 for(unsigned type=3;type<=13;type++){
  if(type==4 || type==6 || type==7)continue;
  steve_reply_level_boundary(&s,type,0,0);if(s.peak!=30000)return 5;
 }
 steve_reply_level_boundary(&s,4,1,0);if(s.peak!=30000)return 6;
 steve_reply_level_boundary(&s,4,4,0);if(s.peak!=30000)return 14;
 steve_reply_level_boundary(&s,4,0,0);if(s.peak)return 7;
 for(int peak=1;peak<=32768;peak+=43){
  for(int percent=0;percent<=100;percent+=10){
   s.peak=0;v.percent=percent;steve_reply_level_observe(&s,peak);
   double gain=steve_reply_level_gain(&s,&v);
   if(gain<0 || gain>1 || gain*peak>6552.*percent/100.+.0001)return 8;
  }
 }
 for(int kind=0;kind<4;kind++){
  s.peak=16000;
  if(kind==0)steve_reply_level_boundary(&s,4,2,0);
  if(kind==1)steve_reply_level_boundary(&s,7,0,0);
  if(kind==2)steve_reply_level_boundary(&s,6,1,0);
  if(kind==3)steve_reply_level_boundary(&s,5,0,1);
  if(s.peak)return 9;
 }
 s.peak=0;v.percent=50;if(steve_reply_level_gain(&s,&v)!=0)return 10;
 if(steve_reply_level_observe(&s,0)!=-1 || steve_reply_level_observe(&s,32769)!=-1 || s.peak)return 11;
 s.peak=16000;v.percent=-1;if(steve_reply_level_gain(&s,&v)!=0)return 12;
 v.percent=101;if(steve_reply_level_gain(&s,&v)!=0)return 13;
 return 0;
}
'''
  with tempfile.TemporaryDirectory() as directory:
   p=Path(directory);(p/'test.c').write_text(source)
   c=subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(Path(__file__).resolve().parents[1]/'device'),str(p/'test.c'),'-lm','-o',str(p/'test')],capture_output=True)
   self.assertEqual(c.returncode,0,c.stderr.decode());self.assertEqual(subprocess.run([str(p/'test')]).returncode,0)
