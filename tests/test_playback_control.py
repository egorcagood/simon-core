from pathlib import Path
import subprocess
import tempfile
import unittest


class PlaybackControlTests(unittest.TestCase):
    def run_native(self, body):
        root = Path(__file__).resolve().parents[1]
        source = r'''
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "playback_control.h"
int main(void) {
 struct steve_play_control s;
 steve_play_control_init(&s,17);
''' + body + r'''
 return 0;
}
'''
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            (directory / 'check.c').write_text(source)
            result = subprocess.run(
                ['clang', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                 '-fsanitize=undefined', '-fno-sanitize-recover=all',
                 '-I', str(root / 'device'), str(directory / 'check.c'),
                 '-o', str(directory / 'check')], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            result = subprocess.run([str(directory / 'check')], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())

    def test_every_fragmentation_of_each_supported_frame(self):
        # Missing incremental header/payload state or wrong token byte order fails.
        self.run_native(r'''
 const unsigned char frames[][9]={
  {3,0,0,0,0}, {4,0,0,0,1,4},
  {11,0,0,0,4,0,0,0,17}, {14,0,0,0,4,0,0,0,17}
 };
 const unsigned lengths[]={5,6,9,9};
 for(unsigned f=0;f<4;f++)for(unsigned mask=0;mask<(1U<<(lengths[f]-1));mask++) {
  steve_play_control_init(&s,17);
  unsigned start=0;
  for(unsigned i=0;i<lengths[f];i++)if(i==lengths[f]-1 || (mask&(1U<<i))) {
   if(steve_play_control_feed(&s,frames[f]+start,i+1-start))return 1;
   start=i+1;
  }
  if(s.cancel_requested!=(f==2) || s.deferred_prompt!=(f==3) ||
     s.heartbeat_count!=(f==0) || s.deferred_status!=(f==1?4:-1))return 2;
 }
''')

    def test_prompt_and_idle_are_deferred_then_matching_cancel_clears_both(self):
        self.run_native(r'''
 const unsigned char queued[]={14,0,0,0,4,0,0,0,17,4,0,0,0,1,0};
 const unsigned char cancel[]={11,0,0,0,4,0,0,0,17};
 if(steve_play_control_feed(&s,queued,sizeof(queued)))return 1;
 if(s.cancel_requested || !s.deferred_prompt || s.deferred_status!=0)return 2;
 if(steve_play_control_feed(&s,cancel,sizeof(cancel)))return 3;
 if(!s.cancel_requested || s.deferred_prompt || s.deferred_status!=-1)return 4;
 steve_play_control_init(&s,17);
 unsigned char joined[sizeof(queued)+sizeof(cancel)];
 memcpy(joined,queued,sizeof(queued));memcpy(joined+sizeof(queued),cancel,sizeof(cancel));
 for(unsigned split=0;split<=sizeof(joined);split++) {
  steve_play_control_init(&s,17);
  if(steve_play_control_feed(&s,joined,split) ||
     steve_play_control_feed(&s,joined+split,sizeof(joined)-split))return 5;
  if(!s.cancel_requested || s.deferred_prompt || s.deferred_status!=-1)return 6;
 }
''')

    def test_stale_tokens_never_cancel_or_prompt_current_playback(self):
        self.run_native(r'''
 const unsigned char stale[]={11,0,0,0,4,0,0,0,16,14,0,0,0,4,0,0,0,16};
 if(steve_play_control_feed(&s,stale,sizeof(stale)))return 1;
 if(s.cancel_requested || s.deferred_prompt || s.deferred_status!=-1)return 2;
 steve_play_control_init(&s,18);
 const unsigned char old[]={11,0,0,0,4,0,0,0,17};
 if(steve_play_control_feed(&s,old,sizeof(old)) || s.cancel_requested)return 3;
 const unsigned char maximum[]={14,0,0,0,4,127,255,255,255};
 steve_play_control_init(&s,2147483647U);
 if(steve_play_control_feed(&s,maximum,sizeof(maximum)) || !s.deferred_prompt)return 4;
''')

    def test_cancel_latches_despite_later_cue_idle_and_other_status(self):
        self.run_native(r'''
 const unsigned char queued[]={11,0,0,0,4,0,0,0,17,
  14,0,0,0,4,0,0,0,17,4,0,0,0,1,0,4,0,0,0,1,1,3,0,0,0,0};
 if(steve_play_control_feed(&s,queued,sizeof(queued)))return 1;
 if(!s.cancel_requested || s.deferred_prompt || s.deferred_status!=-1 || s.heartbeat_count!=1)return 2;
 steve_play_control_init(&s,17);
 for(unsigned char i=0;i<=4;i++) {
  unsigned char status[]={4,0,0,0,1,i};
  if(steve_play_control_feed(&s,status,sizeof(status)) || s.deferred_status!=i || s.cancel_requested)return 3;
 }
''')

    def test_invalid_kinds_lengths_status_and_tokens_fail_persistently(self):
        self.run_native(r'''
 const unsigned char invalid[][9]={
  {5,0,0,0,2}, {10,0,0,0,2}, {7,0,0,0,0}, {12,0,0,0,0},
  {3,0,0,0,1}, {4,0,0,0,0}, {4,0,0,0,2}, {4,0,0,0,1,5},
  {11,0,0,0,0}, {11,0,0,0,3}, {11,0,0,0,5},
  {14,0,0,0,3}, {14,0,0,0,5}, {11,255,255,255,255},
  {11,0,0,0,4,0,0,0,0}, {14,0,0,0,4,0,0,0,0},
  {11,0,0,0,4,128,0,0,0}, {14,0,0,0,4,255,255,255,255}
 };
 const unsigned char heartbeat[]={3,0,0,0,0};
 for(unsigned i=0;i<sizeof(invalid)/sizeof(invalid[0]);i++) {
  steve_play_control_init(&s,17);
  if(steve_play_control_feed(&s,invalid[i],sizeof(invalid[i]))!=-1)return 1;
  if(steve_play_control_feed(&s,heartbeat,sizeof(heartbeat))!=-1 ||
     steve_play_control_feed(&s,NULL,0)!=-1 || s.heartbeat_count || s.cancel_requested)return 2;
 }
 steve_play_control_init(&s,0);
 if(steve_play_control_feed(&s,heartbeat,sizeof(heartbeat))!=-1)return 3;
 steve_play_control_init(&s,2147483648U);
 if(steve_play_control_feed(&s,NULL,0)!=-1)return 4;
''')

    def test_partial_cancel_never_stops_until_final_payload_byte(self):
        self.run_native(r'''
 const unsigned char cancel[]={11,0,0,0,4,0,0,0,17};
 for(unsigned count=0;count<sizeof(cancel);count++) {
  steve_play_control_init(&s,17);
  if(steve_play_control_feed(&s,cancel,count) || s.cancel_requested)return 1;
  if(steve_play_control_feed(&s,cancel+count,sizeof(cancel)-count) || !s.cancel_requested)return 2;
 }
''')

    def test_state_is_fixed_small_and_heartbeat_counter_saturates(self):
        self.run_native(r'''
 if(sizeof(s)>128)return 1;
 const unsigned char heartbeat[]={3,0,0,0,0};
 s.heartbeat_count=UINT_MAX-1;
 for(unsigned i=0;i<10000;i++)
  if(steve_play_control_feed(&s,heartbeat,sizeof(heartbeat)))return 2;
 if(s.heartbeat_count!=UINT_MAX || s.cancel_requested || s.deferred_prompt || s.deferred_status!=-1)return 3;
 if(steve_play_control_feed(&s,NULL,0))return 4;
''')
