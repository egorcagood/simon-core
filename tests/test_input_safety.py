import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

class InputSafetyTests(unittest.TestCase):
 @unittest.skipUnless(shutil.which('cc'),'native C compiler needed for shared safety header')
 def test_drains_mute_beyond_first_batch(self):
  root=Path(__file__).resolve().parents[1]
  source=r'''
#include "input_safety.h"
#include <fcntl.h>
#include <stdio.h>
int main(void) {
 int fd[2];if(pipe(fd))return 10;
 if(fcntl(fd[0],F_SETFL,O_NONBLOCK))return 11;
 struct steve_input_event ev[64]={0};
 ev[40].type=5;ev[40].code=14;ev[40].value=1;
 ev[41].type=5;ev[41].code=14;ev[41].value=0;
 if(write(fd[1],ev,sizeof(ev))!=(ssize_t)sizeof(ev))return 12;
 int unsafe=steve_drain_input(fd[0]);
 close(fd[0]);close(fd[1]);
 return unsafe?0:20;
}
'''
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'check.c').write_text(source)
   subprocess.run(['cc','-std=c11','-Wall','-Werror','-I',str(root/'device'),str(p/'check.c'),'-o',str(p/'check')],check=True,capture_output=True)
   result=subprocess.run([str(p/'check')],capture_output=True)
   self.assertEqual(result.returncode,0,'missed mute event after first 16 packets')
