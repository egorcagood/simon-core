from pathlib import Path
import subprocess,tempfile,unittest

class NativeVolumeTests(unittest.TestCase):
 def test_steps_buttons_mute_and_peak_limit(self):
  source=r'''
#include <math.h>
#include "volume_control.h"
int main(void){
 struct steve_volume v={.percent=50};
 if(steve_volume_limit(&v)!=1638)return 1;
 if(steve_volume_remote(&v,1,0,0)!=1 || v.percent!=70)return 2;
 if(steve_volume_remote(&v,2,0,1)!=0 || v.percent!=70)return 3;
 if(steve_volume_remote(&v,2,1,0)!=0 || v.percent!=70)return 4;
 if(steve_volume_remote(&v,100,0,0)!=-1)return 5;
 /* Remote voice changes are larger; physical keys retain the fine step. */
 for(int percent=0;percent<=100;percent++){
  v.percent=percent;
  int raised=percent+20>100?100:percent+20;
  if(steve_volume_remote(&v,1,0,0)!=(raised!=percent) || v.percent!=raised)return 18;
  v.percent=percent;
  int lowered=percent-20<0?0:percent-20;
  if(steve_volume_remote(&v,2,0,0)!=(lowered!=percent) || v.percent!=lowered)return 19;
  for(int opcode=1;opcode<=2;opcode++){
   v.percent=percent;
   if(steve_volume_remote(&v,opcode,1,0)!=0 || v.percent!=percent)return 20;
   if(steve_volume_remote(&v,opcode,0,1)!=0 || v.percent!=percent)return 21;
   if(steve_volume_remote(&v,opcode,0,-1)!=0 || v.percent!=percent)return 22;
  }
 }
 v.percent=-1;if(steve_volume_remote(&v,1,0,0)!=-1 || v.percent!=-1)return 23;
 v.percent=101;if(steve_volume_remote(&v,2,0,0)!=-1 || v.percent!=101)return 24;
 v.percent=50;
 for(int i=0;i<30;i++)steve_volume_step(&v,10);
 if(v.percent!=100 || steve_volume_limit(&v)!=3276)return 6;
 for(int i=0;i<30;i++)steve_volume_step(&v,-10);
 if(v.percent!=0 || steve_volume_gain(&v,10000)!=0)return 7;
 if(steve_volume_key(&v,1,115,1)!=1 || v.percent!=10)return 8;
 if(steve_volume_key(&v,1,115,1)!=0 || steve_volume_key(&v,1,115,2)!=0 || v.percent!=10)return 9;
 steve_volume_key(&v,1,115,0);
 if(steve_volume_key(&v,1,115,1)!=1 || v.percent!=20)return 10;
 if(steve_volume_key(&v,0,3,0)!=-1)return 11;
 if(steve_volume_key(&v,1,115,99)!=-1)return 12;
 for(int percent=0;percent<=100;percent+=10){
  v.percent=percent;
  for(int peak=1;peak<=32768;peak+=89){
   double gain=steve_volume_gain(&v,peak);
   if(gain<0 || gain>1 || gain*peak>3276.0001 || gain*peak>steve_volume_limit(&v)+.0001)return 13;
  }
 }
 v.percent=50;if(steve_volume_gain(&v,1000)!=.5)return 16;
 v.percent=100;if(steve_volume_gain(&v,1000)!=1)return 17;
 if(steve_volume_ramp(.9,.1,1,320)>.9 || steve_volume_ramp(.9,.1,320,320)!=.1)return 14;
 if(steve_volume_ramp(NAN,.1,1,320)!=0)return 15;
 return 0;
}
'''
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'test.c').write_text(source)
   c=subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(Path(__file__).resolve().parents[1]/'device'),str(p/'test.c'),'-lm','-o',str(p/'test')],capture_output=True)
   self.assertEqual(c.returncode,0,c.stderr.decode())
   self.assertEqual(subprocess.run([str(p/'test')]).returncode,0)
