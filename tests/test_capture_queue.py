from pathlib import Path
import shutil,subprocess,tempfile,unittest

class CaptureQueueTests(unittest.TestCase):
 @unittest.skipUnless(shutil.which('cc'),'C compiler required')
 def test_overflow_age_epoch_mute_and_sample_erasure(self):
  code=r'''
#include "capture_queue.h"
#include <stdlib.h>
int main(void){
 struct steve_capture_queue *q=calloc(1,sizeof(*q));struct steve_capture_chunk in={0},out={0};
 in.epoch=1;in.sequence=1;in.at_ns=1000000000;in.raw[0]=123;
 if(steve_capture_push(q,&in))return 1;
 if(steve_capture_pop(q,&out,1001000000)!=1||out.raw[0]!=123)return 2;
 for(size_t i=0;i<sizeof(q->chunks);i++)if(((unsigned char*)q->chunks)[i])return 3;
 for(int i=0;i<4;i++){in.sequence++;if(steve_capture_push(q,&in))return 4;}
 if(steve_capture_push(q,&in)!=-1)return 5;
 steve_capture_clear(q);if(q->count)return 6;
 if(steve_capture_push(q,&in)||steve_capture_pop(q,&out,1200000000)!=-1)return 7;
 for(size_t i=0;i<sizeof(out);i++)if(((unsigned char*)&out)[i])return 8;
 if(steve_capture_push(q,&in)||steve_capture_pop(q,&out,999999999)!=-1)return 9;
 steve_capture_clear(q);in.muted=1;
 if(steve_capture_push(q,&in)||steve_capture_pop(q,&out,1001000000)!=1||out.raw[0])return 10;
 free(q);return 0;
}
'''
  root=Path(__file__).resolve().parents[1]
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'test.c').write_text(code)
   r=subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(root/'device'),str(p/'test.c'),'-o',str(p/'test')],capture_output=True)
   self.assertEqual(r.returncode,0,r.stderr.decode());self.assertEqual(subprocess.run([str(p/'test')]).returncode,0)
