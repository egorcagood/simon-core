from pathlib import Path
import subprocess,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1]
class NativeInterruptTests(unittest.TestCase):
 def test_matching_cancel_and_ack_barrier_do_not_reopen_stale_output(self):
  with tempfile.TemporaryDirectory() as d:
   exe=Path(d)/'fixture'
   build=subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(ROOT/'device'),str(ROOT/'tests/native/interrupt_state.c'),'-o',str(exe)],capture_output=True,text=True)
   self.assertEqual(build.returncode,0,build.stderr)
   p=subprocess.run([str(exe)],capture_output=True,text=True);self.assertEqual(p.returncode,0,p.stderr)
