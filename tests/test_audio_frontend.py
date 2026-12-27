from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class NativeFrontendTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'),'native C compiler required')
    def test_filter_vad_bounds_and_mute_erasure(self):
        root=Path(__file__).resolve().parents[1]
        source=r'''
#include "audio_frontend.h"
#include "stream_state.h"
#include <stdlib.h>
int main(void) {
 struct steve_peer_state state={0};
 steve_peer_observe(&state,3); /* transport heartbeat precedes stock shutdown */
 if(steve_peer_timeout(&state)<=20)return 19; /* 20s grace must still fit */
 steve_peer_observe(&state,4); /* first application-ready follows mute/capture */
 if(steve_peer_timeout(&state)!=15)return 20;
 steve_peer_observe(&state,3);
 if(steve_peer_timeout(&state)!=15)return 21; /* pings never regress phase */
 if(steve_audio_incomplete(1,105,105))return 9; /* completed frame must send mute */
 if(!steve_audio_incomplete(1,104,105))return 10; /* partial frame must close */
 struct steve_filter f={0};int16_t out=0;int count=0;double max=0;
 for(int i=0;i<4800;i++) {
  int16_t input=(i%4==1)?10000:((i%4==3)?-10000:0);
  if(steve_filter_feed(&f,input,&out)) {count++;if(i>200 && abs(out)>max)max=abs(out);}
 }
 if(count!=1600 || max>50)return 11; /* 12kHz must not alias to 4kHz */
 struct steve_vad *v=calloc(1,sizeof(*v));if(!v)return 12;
 int16_t silence[320]={0},voice[320];for(int i=0;i<320;i++)voice[i]=1000;
 for(int i=0;i<60;i++)if(steve_vad_feed(v,silence,0))return 13;
 for(int i=0;i<10;i++)if(steve_vad_feed(v,voice,0))return 14;
 int ready=0;for(int i=0;i<50 && !ready;i++)ready=steve_vad_feed(v,silence,0);
 if(ready<10*320 || ready>85*320)return 15;
 steve_vad_feed(v,silence,1);
 if(v->used || v->pre_used)return 16;
 for(size_t i=0;i<sizeof(v->clip)/sizeof(v->clip[0]);i++)if(v->clip[i])return 17;
 for(int i=0;i<30;i++)steve_vad_feed(v,silence,0);
 ready=0;for(int i=0;i<800 && !ready;i++)ready=steve_vad_feed(v,voice,0);
 if(!ready || ready>240000)return 18;
 free(v);v=calloc(1,sizeof(*v));if(!v)return 22;
 int16_t room[320],quiet_voice[320];
 for(int i=0;i<320;i++){room[i]=(i%2)?-10:10;quiet_voice[i]=(i%2)?-40:40;}
 for(int i=0;i<50;i++)if(steve_vad_feed(v,room,0))return 23;
 for(int i=0;i<15;i++)if(steve_vad_feed(v,quiet_voice,0))return 24;
 ready=0;for(int i=0;i<60 && !ready;i++)ready=steve_vad_feed(v,room,0);
 if(ready<16000)return 25; /* quiet speech above measured room floor survives */
 steve_vad_reset(v);
 for(int i=0;i<500;i++)if(steve_vad_feed(v,room,0))return 26; /* room noise alone never exports */
 free(v);v=calloc(1,sizeof(*v));if(!v)return 27;
 for(int i=0;i<5000;i++)if(steve_vad_feed(v,quiet_voice,0))return 28; /* steady RMS40 room floor must calibrate */
 free(v);return 0;
}
'''
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'check.c').write_text(source)
            compiled=subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(root/'device'),str(p/'check.c'),'-lm','-o',str(p/'check')],capture_output=True)
            self.assertEqual(compiled.returncode,0,compiled.stderr.decode())
            result=subprocess.run([str(p/'check')],capture_output=True)
            self.assertEqual(result.returncode,0,'native filter/VAD privacy/bounds failed')

    @unittest.skipUnless(shutil.which('cc'),'native C compiler required')
    def test_short_word_after_guard_survives_without_second_cooldown(self):
        root=Path(__file__).resolve().parents[1]
        source=r'''
#include "audio_frontend.h"
#include <stdlib.h>
int main(void){
 struct steve_filter filter={0};int16_t filtered=0;(void)steve_filter_feed(&filter,0,&filtered);
 struct steve_vad *v=calloc(1,sizeof(*v));if(!v)return 1;
 int16_t quiet[320]={0},word[320];for(int i=0;i<320;i++)word[i]=1000;
 for(int i=0;i<50;i++)steve_vad_feed(v,quiet,0);
 /* Existing player owns the acoustic guard. Nothing during it may escape. */
 for(int i=0;i<40;i++){
  if(steve_vad_feed(v,word,1) || v->used || v->pre_used || v->ready)return 2;
 }
 /* A 200ms command beginning as the guard ends must keep its first frame. */
 for(int i=0;i<10;i++)if(steve_vad_feed(v,word,0))return 3;
 if(v->voiced!=10 || v->used!=3200 || v->clip[0]!=1000)return 4;
 int ready=0;for(int i=0;i<45 && !ready;i++)ready=steve_vad_feed(v,quiet,0);
 if(!ready || v->voiced!=10)return 5;
 /* Explicit post-utterance debounce remains available; mute erases samples. */
 steve_vad_reset(v);if(v->cooldown!=25)return 6;
 if(steve_vad_feed(v,word,1) || v->used || v->pre_used)return 7;
 free(v);return 0;
}
'''
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'check.c').write_text(source)
            c=subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(root/'device'),str(p/'check.c'),'-lm','-o',str(p/'check')],capture_output=True)
            self.assertEqual(c.returncode,0,c.stderr.decode())
            c=subprocess.run([str(p/'check')],capture_output=True)
            self.assertEqual(c.returncode,0,'short post-guard command was discarded')
